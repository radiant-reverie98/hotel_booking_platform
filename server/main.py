import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import jwt
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

load_dotenv(Path(__file__).with_name(".env"))
ISSUER = os.getenv("CLERK_ISSUER", "").rstrip("/")
ORIGINS = [x.strip() for x in os.getenv("CLERK_AUTHORIZED_PARTIES", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()]
DB_PATH = os.getenv("DATABASE_PATH", str(Path(__file__).with_name("checkinn.db")))
app = FastAPI(title="CheckInn Partner API")
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET", "PUT", "POST"], allow_headers=["Authorization", "Content-Type"])
bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def jwks_client():
    return jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json", timeout=5)


def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    if not credentials:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    if not ISSUER.startswith("https://") or not ORIGINS:
        raise HTTPException(503, "Authentication service is not configured.")
    try:
        token = credentials.credentials
        key = jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=ISSUER,
                            options={"require": ["exp", "nbf", "iat", "iss", "sub", "sid", "azp"], "verify_aud": False},
                            leeway=5)
        if claims["azp"] not in ORIGINS or not isinstance(claims["sid"], str) or not claims["sid"] or not isinstance(claims["sub"], str) or not claims["sub"]:
            raise jwt.InvalidTokenError("Invalid session")
        if claims.get("sts") == "pending":
            raise jwt.InvalidTokenError("Session pending")
        return claims["sub"]
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, "Authentication service temporarily unavailable.")
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired session.", headers={"WWW-Authenticate": "Bearer"})


Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class PartnerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_name: Text = ""
    contact_email: Text = ""
    contact_phone: Text = ""
    business_name: Text = ""
    property_name: Text = ""
    property_type: Literal["", "hotel", "resort", "guesthouse", "hostel", "homestay", "apartment"] = ""
    address: LongText = ""
    city: Text = ""
    state: Text = ""
    country: Text = ""
    room_count: int | None = Field(default=None, ge=1, le=100000)
    description: LongText = ""
    confirmed: bool = False


class PartnerApplication(PartnerDraft):
    id: str
    status: Literal["draft", "submitted"]
    updated_at: str
    submitted_at: str | None


def connect():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS partner_applications (
        id TEXT PRIMARY KEY, user_id TEXT UNIQUE NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('draft','submitted')),
        payload TEXT NOT NULL, updated_at TEXT NOT NULL, submitted_at TEXT
    )""")
    return db


def now():
    return datetime.now(timezone.utc).isoformat()


def serialize(row):
    if row is None:
        return None
    return PartnerApplication(**PartnerDraft.model_validate_json(row["payload"]).model_dump(),
                              id=row["id"], status=row["status"], updated_at=row["updated_at"],
                              submitted_at=row["submitted_at"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/partners/onboarding/me", response_model=PartnerApplication | None)
def get_application(user_id: Annotated[str, Depends(current_user)]):
    with closing(connect()) as db:
        return serialize(db.execute("SELECT * FROM partner_applications WHERE user_id=?", (user_id,)).fetchone())


@app.put("/api/partners/onboarding/me", response_model=PartnerApplication)
def save_draft(payload: PartnerDraft, user_id: Annotated[str, Depends(current_user)]):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM partner_applications WHERE user_id=?", (user_id,)).fetchone()
        if row and row["status"] != "draft":
            raise HTTPException(409, "Your application has already been submitted.")
        db.execute("""INSERT INTO partner_applications(id,user_id,status,payload,updated_at)
                    VALUES(?,?,'draft',?,?) ON CONFLICT(user_id) DO UPDATE SET
                    payload=excluded.payload, updated_at=excluded.updated_at""",
                   (str(uuid4()), user_id, payload.model_dump_json(), now()))
        return serialize(db.execute("SELECT * FROM partner_applications WHERE user_id=?", (user_id,)).fetchone())


@app.post("/api/partners/onboarding/me/submit", response_model=PartnerApplication)
def submit_application(user_id: Annotated[str, Depends(current_user)]):
    import re
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM partner_applications WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Save an application before submitting.")
        if row["status"] == "submitted":
            return serialize(row)
        draft = PartnerDraft.model_validate_json(row["payload"])
        required = ("contact_name", "contact_email", "contact_phone", "business_name", "property_name",
                    "property_type", "address", "city", "state", "country", "room_count")
        missing = [field for field in required if not getattr(draft, field)]
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", draft.contact_email):
            missing.append("valid contact email")
        if not re.fullmatch(r"\+?[0-9 ()-]{7,25}", draft.contact_phone) or not 7 <= len(re.sub(r"\D", "", draft.contact_phone)) <= 15:
            missing.append("valid contact phone")
        if not draft.confirmed:
            missing.append("confirmation")
        if missing:
            raise HTTPException(422, "Complete: " + ", ".join(dict.fromkeys(missing)))
        stamp = now()
        db.execute("UPDATE partner_applications SET status='submitted', submitted_at=?, updated_at=? WHERE user_id=?",
                   (stamp, stamp, user_id))
        return serialize(db.execute("SELECT * FROM partner_applications WHERE user_id=?", (user_id,)).fetchone())
