"""Partner onboarding and administrator review using the existing MySQL schema."""
import re
from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user, require_admin
from app.database import get_db
from app.models import AuditLog, Partner, PartnerApplication, User

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
Customer = Annotated[User, Depends(current_user)]
Admin = Annotated[User, Depends(require_admin)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] = ""
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)] = ""
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""
    designation: Literal["Owner", "Director", "Authorized representative", "Property manager"] = "Owner"
    business: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    type: Literal["Individual / sole proprietor", "Partnership", "Limited liability partnership", "Private limited company", "Other"] = "Individual / sole proprietor"
    country: Short = "India"
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    city: Short = ""
    state: Short = ""
    postal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=24)] = ""
    website: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    identity: Literal["", "Passport", "Government-issued photo ID", "Driving licence", "Other", "Not available yet"] = ""
    businessProof: Literal["", "Business registration document", "Property ownership or lease evidence", "Authorization letter", "Not available yet"] = ""
    tax: Literal["Not sure", "PAN available", "PAN and GSTIN available", "Not applicable / other"] = "Not sure"
    authority: bool = False
    consent: bool = False


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved", "rejected"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def lock_user(db, user_id):
    db.scalar(select(User).where(User.id == user_id).with_for_update())


def partner_for(db, user_id, lock=False):
    query = select(Partner).where(Partner.user_id == user_id)
    return db.scalar(query.with_for_update() if lock else query)


def result(db, user_id, partner=None):
    draft = db.get(PartnerApplication, user_id)
    partner = partner or partner_for(db, user_id)
    if not draft and not partner:
        return None
    data = Draft.model_validate_json(draft.payload).model_dump() if draft else Draft(
        name=partner.contact_name, email=partner.contact_email, phone=partner.contact_phone,
        business=partner.legal_name, designation=partner.designation, type=partner.business_type,
        address=partner.registered_address, city=partner.city, state=partner.state, postal=partner.postal_code,
        country=partner.country, website=partner.website or "").model_dump()
    decision = db.scalar(select(AuditLog).where(AuditLog.target_type == "partner",
        AuditLog.target_id == partner.id, AuditLog.action.in_(["approved", "rejected"])).order_by(AuditLog.id.desc()).limit(1)) if partner else None
    return {"id": partner.id if partner else None, "status": partner.status if partner else "draft",
            "details": data, "review_reason": decision.reason if decision else None,
            "updated_at": (partner.updated_at if partner else draft.updated_at).isoformat()}


@router.get("/api/partners/onboarding/me")
def own_application(user: Customer, db: DB):
    return result(db, user.id)


@router.put("/api/partners/onboarding/me")
def save_draft(payload: Draft, user: Customer, db: DB):
    lock_user(db, user.id)
    if partner_for(db, user.id, lock=True):
        raise HTTPException(409, "Application has already been submitted")
    draft = db.get(PartnerApplication, user.id, with_for_update=True)
    if not draft:
        draft = PartnerApplication(user_id=user.id, payload=payload.model_dump_json())
        db.add(draft)
    else:
        draft.payload = payload.model_dump_json()
    db.commit()
    return result(db, user.id)


@router.post("/api/partners/onboarding/me/submit")
def submit(user: Customer, db: DB):
    lock_user(db, user.id)
    existing = partner_for(db, user.id, lock=True)
    if existing:
        return result(db, user.id, existing)
    saved = db.get(PartnerApplication, user.id, with_for_update=True)
    if not saved:
        raise HTTPException(404, "Save an application first")
    data = Draft.model_validate_json(saved.payload)
    missing = [key for key in ("name", "email", "phone", "business", "country", "address", "city", "state", "postal", "identity", "businessProof", "authority", "consent") if not getattr(data, key)]
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", data.email):
        missing.append("valid email")
    if not re.fullmatch(r"\+?[0-9 ()-]{7,25}", data.phone) or not 7 <= len(re.sub(r"\D", "", data.phone)) <= 15:
        missing.append("valid phone")
    if data.website:
        try:
            url = urlparse(data.website)
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
                missing.append("valid website")
        except ValueError:
            missing.append("valid website")
    if missing:
        raise HTTPException(422, "Complete: " + ", ".join(dict.fromkeys(missing)))
    partner = Partner(user_id=user.id, legal_name=data.business, business_type=data.type,
        contact_name=data.name, contact_email=data.email, contact_phone=data.phone, designation=data.designation,
        registered_address=data.address, city=data.city, state=data.state, postal_code=data.postal,
        country=data.country, website=data.website or None, status="pending")
    db.add(partner)
    db.commit()
    return result(db, user.id, partner)


@router.get("/api/admin/partners")
def list_partners(admin: Admin, db: DB, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    partners = db.scalars(select(Partner).order_by(Partner.id.desc()).offset(offset).limit(limit)).all()
    return [result(db, p.user_id, p) for p in partners]


@router.post("/api/admin/partners/{partner_id}/decision")
def review(partner_id: int, decision: Decision, admin: Admin, db: DB):
    partner = db.scalar(select(Partner).where(Partner.id == partner_id).with_for_update())
    if not partner:
        raise HTTPException(404, "Partner application not found")
    if partner.user_id == admin.id:
        raise HTTPException(403, "You cannot review your own application")
    if partner.status != "pending":
        raise HTTPException(409, "Only pending applications can be reviewed")
    partner.status = decision.status
    db.add(AuditLog(actor_id=admin.id, target_type="partner", target_id=partner.id, action=decision.status, reason=decision.reason))
    db.commit()
    return result(db, partner.user_id, partner)


@router.get("/api/admin/partner-audit")
def audit(admin: Admin, db: DB):
    logs = db.scalars(select(AuditLog).where(AuditLog.target_type == "partner").order_by(AuditLog.id.desc()).limit(100)).all()
    return [{"id": log.id, "actor_id": log.actor_id, "target_id": log.target_id,
        "action": log.action, "reason": log.reason, "created_at": log.created_at.isoformat()} for log in logs]
