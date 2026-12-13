"""Transactional room holds; no payment confirmation endpoint."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.auth import current_user, require_partner
from app.database import get_db, SessionLocal
from app.config import get_settings
from app.models import Booking, Hotel, Inventory, Partner, RoomType, User, Payment

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
Customer = Annotated[User, Depends(current_user)]
Owner = Annotated[Partner, Depends(require_partner)]


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Stay(BaseModel):
    room_type_id: int
    check_in: date
    check_out: date
    rooms: int = Field(ge=1, le=10)
    guests: int = Field(ge=1, le=50)


class Hold(Stay):
    expected_subtotal: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def room_lock(db, room_id):
    room = db.scalar(select(RoomType).where(RoomType.id == room_id).with_for_update())
    if not room:
        raise HTTPException(404, "Room not found")
    return room


def stock(db, room_id, start, end):
    return db.scalars(select(Inventory).where(Inventory.room_type_id == room_id,
        Inventory.stay_date >= start, Inventory.stay_date < end)
        .order_by(Inventory.stay_date).with_for_update()).all()


def release(db, booking, status):
    rows = stock(db, booking.room_type_id, booking.check_in, booking.check_out)
    if len(rows) != (booking.check_out - booking.check_in).days or any(r.reserved < booking.rooms for r in rows):
        raise RuntimeError("Reservation inventory inconsistent")
    for row in rows:
        row.reserved -= booking.rooms
    booking.status = status


def expire_room(db, room_id):
    expired = db.scalars(select(Booking).where(Booking.room_type_id == room_id,
        Booking.status == "pending", Booking.expires_at <= now()).with_for_update()).all()
    for booking in expired:
        release(db, booking, "expired")
    db.flush()


def expire_all():
    with SessionLocal() as db:
        ids = db.scalars(select(Booking.room_type_id).where(Booking.status == "pending",
            Booking.expires_at <= now()).distinct()).all()
    for room_id in ids:
        with SessionLocal.begin() as db:
            room_lock(db, room_id)
            expire_room(db, room_id)


def price(db, stay, room):
    hotel = db.get(Hotel, room.hotel_id)
    partner = db.get(Partner, hotel.partner_id)
    if hotel.status != "approved" or partner.status != "approved" or (hotel.is_demo and not get_settings().allow_demo_bookings):
        raise HTTPException(404, "Hotel is not available")
    nights = (stay.check_out - stay.check_in).days
    if not 1 <= nights <= 30 or stay.check_in < date.today() or stay.check_in > date.today()+timedelta(days=365):
        raise HTTPException(422, "Choose a future or current stay of 1–30 nights")
    if stay.guests > room.capacity * stay.rooms:
        raise HTTPException(422, "Room capacity is too low")
    rows = stock(db, room.id, stay.check_in, stay.check_out)
    if len(rows) != nights or any(r.total-r.reserved < stay.rooms for r in rows):
        raise HTTPException(409, "Rooms are unavailable for the entire stay")
    subtotal = sum((r.nightly_rate * stay.rooms for r in rows), Decimal("0"))
    if subtotal > Decimal("9999999999.99"):
        raise HTTPException(422, "Booking amount exceeds supported limit")
    return rows, {"subtotal":str(subtotal), "currency":room.currency, "nights":nights,
        "available_rooms":min(r.total-r.reserved for r in rows),
        "nightly_rates":[{"date":r.stay_date,"rate":str(r.nightly_rate)} for r in rows],
        "taxes":None, "payment_enabled":False}


def data(db, b):
    room = db.get(RoomType, b.room_type_id)
    hotel = db.get(Hotel, room.hotel_id)
    payment=db.scalar(select(Payment).where(Payment.booking_id==b.id).order_by(Payment.id.desc()).limit(1))
    return {"payment_status":payment.status if payment else None,"id":b.id,"reference":f"CI-{b.id:06d}","hotel":hotel.name,"room":room.name,
        "check_in":b.check_in,"check_out":b.check_out,"rooms":b.rooms,"guests":b.guests,
        "subtotal":str(b.total_amount),"currency":b.currency,"status":b.status,"payment_method":b.payment_method,"guest_name":b.guest_name,"guest_email":b.guest_email,"guest_phone":b.guest_phone,
        "expires_at":b.expires_at.isoformat()+"Z" if b.expires_at else None}


@router.post("/api/bookings/quote")
def quote(stay: Stay, db: DB):
    room = room_lock(db, stay.room_type_id)
    expire_room(db, room.id)
    db.commit()
    room = room_lock(db, stay.room_type_id)
    _, result = price(db, stay, room)
    return result


@router.post("/api/bookings", status_code=201)
def hold(stay: Hold, db: DB, user: Customer):
    room = room_lock(db, stay.room_type_id)
    expire_room(db, room.id)
    existing = db.scalar(select(Booking).where(Booking.user_id == user.id,
        Booking.room_type_id == room.id, Booking.status == "pending",
        Booking.check_in == stay.check_in, Booking.check_out == stay.check_out,
        Booking.rooms == stay.rooms, Booking.guests == stay.guests))
    if existing:
        db.commit()
        return data(db, existing)
    rows, result = price(db, stay, room)
    if Decimal(result["subtotal"]) != stay.expected_subtotal:
        raise HTTPException(409, "Price changed; request a fresh quote")
    for row in rows:
        row.reserved += stay.rooms
    booking = Booking(user_id=user.id, room_type_id=room.id, check_in=stay.check_in,
        check_out=stay.check_out, rooms=stay.rooms, guests=stay.guests,
        total_amount=Decimal(result["subtotal"]), currency=room.currency,
        status="pending", expires_at=now()+timedelta(minutes=10))
    db.add(booking)
    db.commit()
    return data(db, booking)


@router.get("/api/bookings")
def history(db: DB, user: Customer):
    expire_all()
    return [data(db,b) for b in db.scalars(select(Booking).where(Booking.user_id==user.id).order_by(Booking.id.desc()))]


@router.post("/api/bookings/{booking_id}/cancel")
def cancel(booking_id: int, db: DB, user: Customer):
    b = db.scalar(select(Booking).where(Booking.id==booking_id, Booking.user_id==user.id))
    if not b:
        raise HTTPException(404, "Booking not found")
    room_lock(db,b.room_type_id)
    expire_room(db,b.room_type_id)
    b = db.scalar(select(Booking).where(Booking.id==booking_id).with_for_update().execution_options(populate_existing=True))
    if b.status == "pending":
        release(db,b,"cancelled")
    elif b.status == "confirmed" and b.payment_method == "pay_at_property" and b.check_in > date.today():
        release(db,b,"cancelled")
    elif b.status not in ("cancelled","expired"):
        raise HTTPException(409,"Confirmed bookings require the payment cancellation workflow")
    db.commit()
    return data(db,b)


@router.get("/api/partner/bookings")
def partner_history(db: DB, partner: Owner):
    expire_all()
    bookings = db.scalars(select(Booking).join(RoomType).join(Hotel)
        .where(Hotel.partner_id==partner.id).order_by(Booking.id.desc())).all()
    return [data(db,b) for b in bookings]


@router.get("/api/bookings/{booking_id}")
def booking_detail(booking_id: int, db: DB, user: Customer):
    b = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if b is None:
        raise HTTPException(404, "Booking not found")
    room_lock(db, b.room_type_id)
    expire_room(db, b.room_type_id)
    db.commit()
    return data(db, b)
