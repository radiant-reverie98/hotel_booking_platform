"""Server-only OpenAI-compatible calls and scoped semantic chat retrieval."""
import hashlib
import json
import logging
from functools import lru_cache
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from sqlalchemy import select
from app.config import get_settings
from app.models import ChatMessage, Conversation

def request(base, path, key="", payload=None, method=None, qdrant=False):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["api-key" if qdrant else "Authorization"] = key if qdrant else "Bearer " + key
    req = Request(base.rstrip("/") + path, data=json.dumps(payload).encode() if payload is not None else None,
                  headers=headers, method=method)
    with urlopen(req, timeout=20 if not qdrant else 4) as response:
        return json.load(response)

def chat(messages, tools):
    from groq import Groq, APIError
    s = get_settings()
    base=s.ai_base_url.rstrip("/")
    # Groq SDK appends its API prefix; accept the old configured REST base too.
    if base=="https://api.groq.com/openai/v1": base="https://api.groq.com"
    client = Groq(api_key=s.ai_api_key, base_url=base, timeout=45, max_retries=1)
    args = {"model":s.ai_model,"messages":messages,"max_completion_tokens":4096}
    if tools:
        args.update(tools=tools,tool_choice="auto",parallel_tool_calls=False)
    try:
        completion=client.chat.completions.create(**args)
    except APIError as exc:
        # Do not log headers, prompts, provider response bodies, or credentials.
        logging.getLogger(__name__).warning("Groq completion failed: type=%s status=%s",
            type(exc).__name__,getattr(exc,"status_code",None))
        raise
    message=completion.choices[0].message
    return {"role":"assistant","content":message.content,
            "tool_calls":[{"id":call.id,"type":"function","function":{"name":call.function.name,
            "arguments":call.function.arguments}} for call in (message.tool_calls or [])]}

@lru_cache(maxsize=1)
def embedding_model():
    from fastembed import TextEmbedding
    s = get_settings()
    return TextEmbedding(model_name=s.ai_embedding_model, cache_dir=s.embedding_cache_dir)

def embeddings(texts, query=False):
    model=embedding_model()
    method=model.query_embed if query else model.passage_embed
    return [v.tolist() for v in method(texts)]

def collection(kind="memory"):
    s=get_settings()
    return "checkinn_"+kind+"_"+hashlib.sha256(("fastembed:"+s.ai_embedding_model).encode()).hexdigest()[:16]

def vector_request(path, payload=None, method=None, kind="memory"):
    s=get_settings()
    return request(s.qdrant_url, "/collections/"+collection(kind)+path, s.qdrant_api_key, payload, method, qdrant=True)

def ensure_collection(kind):
    try:
        vector_request("",kind=kind)
        return False
    except HTTPError as exc:
        if exc.code!=404: raise
    dimension=len(embeddings(["dimension check"])[0])
    try:
        vector_request("",{"vectors":{"size":dimension,"distance":"Cosine"}},"PUT",kind=kind)
        return True
    except HTTPError as exc:
        if exc.code!=409: raise
        return False

def retrieve(db, user_id, conversation_id, query, message_id):
    # The worker owns document ingestion; only the query is embedded here.
    vectors=embeddings([query],query=True)
    hits = vector_request("/points/query", {"query":vectors[0], "limit":5, "score_threshold":0.35,
        "filter":{"must":[{"key":"user_id","match":{"value":user_id}}],
                  "must_not":[{"key":"conversation_id","match":{"value":conversation_id}}]}, "with_payload":False})["result"]["points"]
    ids = [p["id"] for p in hits]
    if not ids: return []
    # SQL is the authority even if the vector index is stale.
    matches = db.scalars(select(ChatMessage).join(Conversation).where(
        ChatMessage.id.in_(ids), Conversation.user_id==user_id,
        Conversation.id!=conversation_id, ChatMessage.role=="user")).all()
    by_id = {m.id:m.content for m in matches}
    return [by_id[i] for i in ids if i in by_id]

def forget(user_id, conversation_id=None):
    must = [{"key":"user_id","match":{"value":user_id}}]
    if conversation_id is not None:
        must.append({"key":"conversation_id","match":{"value":conversation_id}})
    try:
        vector_request("/points/delete?wait=true", {"filter":{"must":must}})
    except HTTPError as exc:
        if exc.code != 404: raise
