"""Clerk session authentication and server-side authorization."""
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWTError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User, Partner, Hotel

bearer = HTTPBearer(auto_error=False)


def unauthorized():
    return HTTPException(401, "Invalid or missing session token", headers={"WWW-Authenticate": "Bearer"})


@lru_cache
def jwks_client(issuer: str):
    return PyJWKClient(issuer.rstrip("/") + "/.well-known/jwks.json", lifespan=300, timeout=5)


def verify_session(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not credentials or credentials.scheme.lower() != "bearer":
        raise unauthorized()
    settings = get_settings()
    issuer = settings.clerk_issuer.rstrip("/")
    if not issuer.startswith("https://") or not settings.clerk_authorized_parties:
        raise HTTPException(503, "Authentication is not configured")
    token = credentials.credentials
    try:
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise unauthorized()
        key = jwks_client(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=issuer,
                            options={"require": ["exp", "nbf", "iat", "iss", "sub", "sid", "azp"],
                                     "verify_aud": False}, leeway=5)
        if claims["azp"] not in settings.clerk_authorized_parties:
            raise unauthorized()
        if not isinstance(claims["sub"], str) or not claims["sub"].startswith("user_") or len(claims["sub"]) > 191:
            raise unauthorized()
        if not isinstance(claims["sid"], str) or not claims["sid"].startswith("sess_"):
            raise unauthorized()
        if claims.get("sts") not in (None, "active"):
            raise unauthorized()
        return claims
    except PyJWKClientConnectionError:
        raise HTTPException(503, "Authentication service unavailable") from None
    except (PyJWTError, TypeError, ValueError):
        raise unauthorized() from None


def current_user(claims: Annotated[dict, Depends(verify_session)], db: Annotated[Session, Depends(get_db)]):
    clerk_id = claims["sub"]
    user = db.scalar(select(User).where(User.clerk_id == clerk_id))
    if user is None:
        user = User(clerk_id=clerk_id, is_admin=False, is_active=True)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.scalar(select(User).where(User.clerk_id == clerk_id))
            if user is None:
                raise
    if not user.is_active:
        raise HTTPException(403, "Account suspended")
    return user


def require_admin(user: Annotated[User, Depends(current_user)]):
    if not user.is_admin:
        raise HTTPException(403, "Administrator access required")
    return user


def require_partner(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_db)]):
    partner = db.scalar(select(Partner).where(Partner.user_id == user.id))
    if partner is None or partner.status != "approved":
        raise HTTPException(403, "Approved partner access required")
    return partner


def require_owned_hotel(hotel_id: int, partner: Annotated[Partner, Depends(require_partner)], db: Annotated[Session, Depends(get_db)]):
    hotel = db.scalar(select(Hotel).where(Hotel.id == hotel_id, Hotel.partner_id == partner.id))
    if hotel is None:
        raise HTTPException(404, "Hotel not found")
    return hotel
