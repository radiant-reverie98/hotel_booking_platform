"""Customer storefront and partner-authorized pay-at-property checkout."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from app.bookings import DB, Customer, Owner, Hold, data, expire_all, expire_room, price, room_lock, now
from app.config import get_settings
from app.hotels import hotel_data
from app.models import Hotel, Partner, RoomType, Inventory, Booking

router = APIRouter()


def catalog():
    q = select(Hotel).join(Partner).where(Hotel.status=="approved", Partner.status=="approved")
    if not get_settings().allow_demo_bookings:
        q=q.where(Hotel.is_demo.is_(False))
    return q


@router.get("/api/stays")
def stays(db: DB, city: str = "", check_in: date | None = None, check_out: date | None = None,
          guests: int = Query(2,ge=1,le=50), rooms: int = Query(1,ge=1,le=10),
          limit: int = Query(100,ge=1,le=100), offset: int = Query(0,ge=0), hotel_id: int | None = None):
    q=catalog()
    if hotel_id is not None: q=q.where(Hotel.id==hotel_id)
    if city.strip():
        term="%"+city.strip()+"%"
        q=q.where(or_(Hotel.city.ilike(term),Hotel.name.ilike(term)))
    if (check_in is None)!=(check_out is None):
        raise HTTPException(422,"Select both travel dates")
    rates={}
    if check_in and check_out:
        nights=(check_out-check_in).days
        if not 1<=nights<=30 or check_in<date.today() or check_in>date.today()+timedelta(days=365):
            raise HTTPException(422,"Select a stay of 1–30 nights")
        expire_all()
        rows=db.execute(select(RoomType.hotel_id,RoomType.id,func.sum(Inventory.nightly_rate))
            .join(Inventory).where(Inventory.stay_date>=check_in,Inventory.stay_date<check_out,
                Inventory.total-Inventory.reserved>=rooms,RoomType.capacity*rooms>=guests)
            .group_by(RoomType.hotel_id,RoomType.id).having(func.count(Inventory.stay_date)==nights))
        for hid,rid,total in rows:
            rates.setdefault(hid,{})[rid]=str(total*rooms)
        q=q.where(Hotel.id.in_(rates.keys()))
    result=[]
    for hotel in db.scalars(q.order_by(Hotel.id.desc()).offset(offset).limit(limit)):
        item=public_data(db,hotel)
        item["stay_prices"]=rates.get(hotel.id,{})
        result.append(item)
    return result


def public_data(db,hotel):
    result = {k:v for k,v in hotel_data(db,hotel).items() if k not in {"review_reason","partner_id"}}
    settings = get_settings()
    result["test_payment_available"] = bool(hotel.is_demo and settings.allow_demo_bookings and settings.razorpay_key_id.startswith("rzp_test_") and settings.razorpay_key_secret)
    return result


@router.get("/api/stays/{hotel_id}")
def detail(hotel_id:int,db:DB):
    hotel=db.scalar(catalog().where(Hotel.id==hotel_id))
    if not hotel: raise HTTPException(404,"Property not available")
    return public_data(db,hotel)


class Terms(BaseModel):
    enabled: bool


@router.put("/api/partner/hotels/{hotel_id}/payment-policy")
def policy(hotel_id:int,terms:Terms,db:DB,partner:Owner):
    hotel=db.scalar(select(Hotel).where(Hotel.id==hotel_id,Hotel.partner_id==partner.id).with_for_update())
    if not hotel: raise HTTPException(404,"Property not found")
    hotel.pay_at_property=terms.enabled
    db.commit()
    return {"pay_at_property":hotel.pay_at_property}


class Reservation(Hold):
    request_id: UUID
    payment_method: Literal["pay_at_property","razorpay_test"] = "pay_at_property"
    guest_name: str=Field(min_length=2,max_length=150)
    guest_email: str=Field(min_length=3,max_length=254)
    guest_phone: str=Field(min_length=7,max_length=32)
    @field_validator("guest_name","guest_email","guest_phone")
    @classmethod
    def clean(cls,v):
        if not v.strip(): raise ValueError("Required")
        return v.strip()
    @field_validator("guest_email")
    @classmethod
    def email(cls,v):
        if v.count("@")!=1 or not all(v.split("@")) or any(c.isspace() for c in v):
            raise ValueError("Enter a valid email address")
        return v


@router.post("/api/reservations",status_code=201)
def reserve(stay:Reservation,db:DB,user:Customer):
    room=room_lock(db,stay.room_type_id)
    key=str(stay.request_id)
    existing=db.scalar(select(Booking).where(Booking.request_id==key).with_for_update())
    if existing:
        if existing.user_id!=user.id or existing.room_type_id!=room.id or existing.check_in!=stay.check_in or existing.check_out!=stay.check_out or existing.rooms!=stay.rooms or existing.guests!=stay.guests or existing.payment_method!=stay.payment_method:
            raise HTTPException(409,"Reservation request already used")
        return data(db,existing)
    hotel=db.scalar(catalog().where(Hotel.id==room.hotel_id))
    if not hotel:
        raise HTTPException(404,"Property unavailable")
    test = stay.payment_method == "razorpay_test"
    settings = get_settings()
    if test:
        if not (hotel.is_demo and settings.allow_demo_bookings and settings.razorpay_key_id.startswith("rzp_test_") and settings.razorpay_key_secret and room.currency=="INR"):
            raise HTTPException(409,"Razorpay test checkout is unavailable for this property")
    elif not hotel.pay_at_property:
        raise HTTPException(409,"This property is not accepting pay-at-property bookings")
    expire_room(db,room.id)
    rows,result=price(db,stay,room)
    if Decimal(result["subtotal"])!=stay.expected_subtotal:
        raise HTTPException(409,"The price has changed. Review the updated rate.")
    for row in rows: row.reserved+=stay.rooms
    booking=Booking(user_id=user.id,room_type_id=room.id,check_in=stay.check_in,check_out=stay.check_out,
        rooms=stay.rooms,guests=stay.guests,total_amount=stay.expected_subtotal,currency=room.currency,
        status="pending" if test else "confirmed", expires_at=now()+timedelta(minutes=15) if test else None, payment_method=stay.payment_method,guest_name=stay.guest_name,
        guest_email=stay.guest_email,guest_phone=stay.guest_phone,request_id=key)
    db.add(booking)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Reservation request already used; check your trips")
    return data(db,booking)
