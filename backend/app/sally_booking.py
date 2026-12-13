"""Read-only booking specialist. No model tool can reserve, cancel, or pay."""
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from urllib.parse import urlencode

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.bookings import Stay, quote, booking_detail, data, now
from app.config import get_settings
from app.database import SessionLocal
from app.models import Booking, RoomType, HotelPhoto, Hotel
from app.storefront import catalog


class BookingSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hotel_id: int = Field(gt=0)
    room_type_id: int | None = Field(default=None, gt=0)
    check_in: date
    check_out: date
    rooms: int = Field(default=1, ge=1, le=10)
    guests: int = Field(default=2, ge=1, le=50)
    nightly_budget: int | None = Field(default=None, gt=0, le=10000000)

    @model_validator(mode="after")
    def valid_dates(self):
        if not 1 <= (self.check_out-self.check_in).days <= 30 or not date.today() <= self.check_in <= date.today()+timedelta(days=365):
            raise ValueError("Choose a current or future stay of 1–30 nights")
        return self


class BookingReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(pattern=r"^CI-[0-9]{1,12}$")


class BookingHistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=5, ge=1, le=10)


BOOKING_TOOLS = [
    ("get_room_options", "Find currently available room categories for a specific published hotel and dated stay. Use the ID from prior results and confirmed travel details.", BookingSelection),
    ("check_availability", "Revalidate room availability for a specific hotel, dates, guests and room count.", BookingSelection),
    ("calculate_booking_quote", "Calculate an authoritative room subtotal for the requested hotel and dates. If no room is specified, use the lowest-priced matching available room. Does not reserve stock.", BookingSelection),
    ("prepare_checkout", "When the traveler wants to proceed with a selected hotel, build a review-and-reserve checkout card using live availability and price. If no room is specified, choose the lowest-priced matching bookable room. Does not create a booking, hold or payment. The traveler must click and confirm.", BookingSelection),
    ("get_booking_status", "Check the signed-in traveler's own reservation using the CheckInn reference, e.g. CI-000001. Never request a different customer's information.", BookingReference),
    ("get_booking_history", "Retrieve the signed-in traveler's own recent reservations and payment statuses, with no private contact details.", BookingHistoryQuery),
]
BOOKING_NAMES = {name for name, _, _ in BOOKING_TOOLS}


def payment_methods(hotel, currency):
    settings = get_settings()
    methods = []
    if hotel.pay_at_property:
        methods.append("pay_at_property")
    if (hotel.is_demo and settings.allow_demo_bookings and currency == "INR"
            and settings.razorpay_key_id.startswith("rzp_test_") and settings.razorpay_key_secret):
        methods.append("razorpay_test")
    return methods


def room_options(selection):
    # Use separate short-lived transactions. Do not hold inventory locks while
    # waiting for a model response. The existing quote logic expires stale holds.
    with SessionLocal() as db:
        h = db.scalar(catalog().where(Hotel.id==selection.hotel_id))
        if not h:
            raise HTTPException(404, "Property is not available")
        q = select(RoomType).where(RoomType.hotel_id==h.id)
        if selection.room_type_id is not None:
            q = q.where(RoomType.id==selection.room_type_id)
        rooms = db.scalars(q.order_by(RoomType.id)).all()
        if selection.room_type_id is not None and not rooms:
            raise HTTPException(404, "That room is not part of this property")
        photo = db.scalar(select(HotelPhoto.url).where(HotelPhoto.hotel_id==h.id).order_by(HotelPhoto.id).limit(1))
        hotel = {"hotel_id":h.id,"hotel":h.name,"city":h.city,"photo":photo,"is_demo":h.is_demo}
        candidates = [(r.id,r.name,r.capacity,r.currency,payment_methods(h,r.currency)) for r in rooms]
    options=[]
    for rid,name,capacity,currency,methods in candidates:
        if capacity*selection.rooms < selection.guests:
            continue
        stay=Stay(room_type_id=rid,check_in=selection.check_in,check_out=selection.check_out,
                  rooms=selection.rooms,guests=selection.guests)
        try:
            with SessionLocal() as quote_db:
                result=quote(stay,quote_db)
        except HTTPException as exc:
            if exc.status_code in (404,409,422):
                continue
            raise
        average=Decimal(result["subtotal"])/result["nights"]
        if selection.nightly_budget is not None and (currency!="INR" or average>selection.nightly_budget):
            continue
        checkout_path=None
        if methods:
            params={"room_type_id":rid,"check_in":str(selection.check_in),"check_out":str(selection.check_out),
                    "guests":selection.guests,"rooms":selection.rooms,"quoted_subtotal":result["subtotal"]}
            checkout_path=f"/reserve/{selection.hotel_id}?"+urlencode(params)
        options.append({**hotel,"room_type_id":rid,"room":name,"capacity":capacity,
            "check_in":str(selection.check_in),"check_out":str(selection.check_out),
            "rooms":selection.rooms,"guests":selection.guests,"nights":result["nights"],
            "available_rooms":result["available_rooms"],"subtotal":result["subtotal"],
            "currency":result["currency"],"average_nightly":str(average.quantize(Decimal("0.01"))),
            "payment_methods":methods,"checkout_path":checkout_path,
            "quoted_at":datetime.now(UTC).isoformat(),"not_reserved":True})
    # Sort by currency so amounts in different currencies are never compared as if equivalent.
    options.sort(key=lambda x:(x["currency"],Decimal(x["subtotal"]),x["room_type_id"]))
    return options


def safe_booking(db,b):
    # Never pass guest contact details into model context.
    keys=("reference","hotel","room","check_in","check_out","rooms","guests","subtotal","currency",
          "status","payment_method","payment_status","expires_at")
    result={k:b[k] for k in keys}
    result["check_in"]=str(result["check_in"]);result["check_out"]=str(result["check_out"])
    result["is_demo"]=bool(db.scalar(select(Hotel.is_demo).join(RoomType,RoomType.hotel_id==Hotel.id)
        .join(Booking,Booking.room_type_id==RoomType.id).where(Booking.id==b["id"])))
    result["detail_path"]="/checkout/"+str(b["id"])
    return result


def run_booking_tool(name, args, criteria, user):
    if name in ("get_booking_status","get_booking_history"):
        with SessionLocal() as db:
            if name=="get_booking_status":
                reference=BookingReference.model_validate(args).reference
                result=booking_detail(int(reference.split("-")[1]),db,user)
                booking=safe_booking(db,result)
                return {"booking":booking},{"kind":"booking_status","bookings":[booking]}
            limit=BookingHistoryQuery.model_validate(args).limit
            rows=db.scalars(select(Booking).where(Booking.user_id==user.id).order_by(Booking.id.desc()).limit(limit)).all()
            results=[]
            for row in rows:
                # Pending expired holds are not presented as actionable bookings.
                result=safe_booking(db,data(db,row))
                if row.status=="pending" and row.expires_at and row.expires_at<=now():
                    result["status"]="expired"
                results.append(result)
            return {"bookings":results},{"kind":"booking_history","bookings":results} if results else None
    defaults={k:criteria.get(k) for k in ("check_in","check_out","rooms","guests","nightly_budget") if criteria.get(k) is not None}
    selection=BookingSelection.model_validate({**defaults,**args})
    options=room_options(selection)
    if not options:
        return {"error":"No matching room is currently available for this stay and budget. Try different dates, room count or budget."},None
    if name in ("get_room_options","check_availability"):
        return {"rooms":options[:8],"note":"Live quote only; no stock held."},{"kind":"room_options","options":options[:8]}
    if name=="prepare_checkout":
        options=[o for o in options if o["checkout_path"]]
        if not options:
            return {"error":"Rooms are available but this property has no supported checkout method."},None
    # Only compare like currencies; prefer INR for the Indian catalog.
    chosen=next((o for o in options if o["currency"]=="INR"),options[0])
    return {"quote":chosen,"note":"Room subtotal only. Nothing has been reserved or charged. Price and stock revalidated at checkout."},{"kind":"checkout_quote","quote":chosen}
