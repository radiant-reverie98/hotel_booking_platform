"""Server-only OpenAI-compatible calls and scoped semantic chat retrieval."""
import hashlib
import json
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
    s = get_settings()
    return request(s.ai_base_url, "/chat/completions", s.ai_api_key,
        {"model": s.ai_model, "messages": messages, "tools": tools, "tool_choice": "auto", "max_tokens": 1800})["choices"][0]["message"]

def embeddings(texts):
    s = get_settings()
    result = request(s.ai_embedding_base_url or s.ai_base_url, "/embeddings",
        s.ai_embedding_api_key or s.ai_api_key, {"model": s.ai_embedding_model, "input": texts})
    return [x["embedding"] for x in sorted(result["data"], key=lambda x:x["index"])]

def collection():
    s = get_settings()
    return "checkinn_memory_" + hashlib.sha256((s.ai_embedding_base_url or s.ai_base_url).encode()+s.ai_embedding_model.encode()).hexdigest()[:16]

def vector_request(path, payload=None, method=None):
    s = get_settings()
    return request(s.qdrant_url, "/collections/"+collection()+path, s.qdrant_api_key, payload, method, qdrant=True)

def retrieve(db, user_id, conversation_id, query, message_id):
    # Re-index bounded recent history to backfill opt-in or recover from outages.
    rows = db.execute(select(ChatMessage, Conversation.id).join(Conversation)
        .where(Conversation.user_id==user_id, ChatMessage.role=="user")
        .order_by(ChatMessage.id.desc()).limit(40)).all()
    prior = [(m,c) for m,c in rows if m.id != message_id]
    vectors = embeddings([query]+[m.content for m,c in prior])
    try:
        vector_request("")
    except HTTPError as exc:
        if exc.code != 404: raise
        try:
            vector_request("", {"vectors":{"size":len(vectors[0]),"distance":"Cosine"}}, "PUT")
        except HTTPError as race:
            if race.code != 409: raise
    points = [{"id":message_id, "vector":vectors[0], "payload":{"user_id":user_id,"conversation_id":conversation_id}}]
    points += [{"id":m.id,"vector":v,"payload":{"user_id":user_id,"conversation_id":c}}
               for (m,c),v in zip(prior,vectors[1:])]
    vector_request("/points?wait=true", {"points":points}, "PUT")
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
