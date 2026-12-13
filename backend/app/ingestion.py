"""Idempotent reconciliation of SQL source data into local vector indexes."""
import hashlib
import json
from datetime import date
from sqlalchemy import select, update
from app.models import ChatMessage, Conversation, TravelMemory, User, Review, Booking, RoomType, Hotel, Partner, HotelAmenity, IngestionRecord
from app.config import get_settings
from app.database import SessionLocal
from app import ai_provider

KINDS = ("memory", "hotel", "review")

def documents(db, kind):
    if kind == "memory":
        for m,c in db.execute(select(ChatMessage,Conversation).join(Conversation).join(TravelMemory, TravelMemory.user_id==Conversation.user_id)
            .join(User, User.id==Conversation.user_id).where(ChatMessage.role=="user",TravelMemory.enabled.is_(True),User.is_active.is_(True))):
            yield m.id,m.content,{"user_id":c.user_id,"conversation_id":c.id}
        return
    eligible = [Hotel.status=="approved",Partner.status=="approved"]
    if not get_settings().allow_demo_bookings: eligible.append(Hotel.is_demo.is_(False))
    if kind == "hotel":
        for h in db.scalars(select(Hotel).join(Partner).where(*eligible)):
            amenities=list(db.scalars(select(HotelAmenity.name).where(HotelAmenity.hotel_id==h.id).order_by(HotelAmenity.name)))
            yield h.id,json.dumps([h.name,h.city,h.property_type,h.description,h.cancellation_policy,amenities],ensure_ascii=False),{"hotel_id":h.id}
    elif kind == "review":
        for r,h in db.execute(select(Review,Hotel).join(Booking,Booking.id==Review.booking_id).join(RoomType,RoomType.id==Booking.room_type_id)
            .join(Hotel,Hotel.id==RoomType.hotel_id).join(Partner,Partner.id==Hotel.partner_id)
            .where(*eligible,Booking.status=="confirmed",Booking.check_out<=date.today())):
            yield r.id,f"Rating: {r.rating}/5. {r.comment or ''}",{"hotel_id":h.id}

def fingerprint(content,payload):
    return hashlib.sha256(json.dumps([content,payload],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def reconcile(kind):
    name=ai_provider.collection(kind)
    # Snapshot SQL; never hold locks during model inference or network calls.
    with SessionLocal() as db:
        desired={i:(text,payload,fingerprint(text,payload)) for i,text,payload in documents(db,kind)}
        existing={r.source_id:r.fingerprint for r in db.scalars(select(IngestionRecord).where(IngestionRecord.collection==name))}
    if not desired and not existing: return {"upserted":0,"deleted":0}
    created=ai_provider.ensure_collection(kind)
    if created:
        with SessionLocal.begin() as db:
            db.execute(update(IngestionRecord).where(IngestionRecord.collection==name).values(fingerprint=""))
        existing={i:"" for i in existing}
    changed=[i for i,(_,_,f) in desired.items() if existing.get(i)!=f]
    stale=set(existing)-set(desired)
    for start in range(0,len(changed),32):
        batch=changed[start:start+32]
        vectors=ai_provider.embeddings([desired[i][0] for i in batch])
        points=[{"id":i,"vector":v,"payload":desired[i][1]} for i,v in zip(batch,vectors)]
        ai_provider.vector_request("/points?wait=true",{"points":points},"PUT",kind=kind)
        with SessionLocal.begin() as db:
            for i in batch:
                row=db.get(IngestionRecord,(name,i))
                if row: row.fingerprint=desired[i][2]
                else: db.add(IngestionRecord(collection=name,source_id=i,fingerprint=desired[i][2]))
    # Keep deletion records until Qdrant acknowledges them.
    if created:
        with SessionLocal() as db:
            stale={r.source_id for r in db.scalars(select(IngestionRecord).where(IngestionRecord.collection==name))}-set(desired)
    stale=sorted(stale)
    for start in range(0,len(stale),100):
        batch=stale[start:start+100]
        ai_provider.vector_request("/points/delete?wait=true",{"points":batch},kind=kind)
        with SessionLocal.begin() as db:
            for i in batch:
                row=db.get(IngestionRecord,(name,i))
                if row: db.delete(row)
    return {"upserted":len(changed),"deleted":len(stale)}
