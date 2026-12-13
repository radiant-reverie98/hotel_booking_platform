"""Owned hotel, room and dated inventory management."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from app.auth import require_partner, require_admin
from app.config import get_settings
from app.database import get_db
from app.models import Hotel, HotelAmenity, HotelPhoto, RoomType, Inventory, Partner, User, AuditLog

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
Owner = Annotated[Partner, Depends(require_partner)]
Admin = Annotated[User, Depends(require_admin)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

class RoomInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    capacity: int = Field(ge=1, le=50)
    total_rooms: int = Field(ge=1, le=100000)
    base_rate: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

class HotelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    property_type: Literal["Hotel","Resort","Homestay","Villa","Hostel"]
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    address: Long
    description: Long
    cancellation_policy: Long
    amenities: list[Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]] = Field(default_factory=list,max_length=50)
    photos: list[Annotated[str, StringConstraints(max_length=2048)]] = Field(default_factory=list,max_length=20)

    @field_validator("photos")
    @classmethod
    def urls(cls, values):
        for value in values:
            parsed = urlparse(value)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Use HTTPS photo URLs")
        return values

class CreateHotel(HotelInput):
    room: RoomInput

class StockInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int = Field(ge=0, le=100000)
    nightly_rate: Decimal = Field(gt=0,max_digits=12,decimal_places=2)

class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved","rejected","suspended"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)]

def own(db, partner, hotel_id, lock=False):
    q = select(Hotel).where(Hotel.id == hotel_id, Hotel.partner_id == partner.id)
    hotel = db.scalar(q.with_for_update() if lock else q)
    if not hotel:
        raise HTTPException(404,"Hotel not found")
    return hotel

def room_for(db, hotel, room_id):
    room = db.scalar(select(RoomType).where(RoomType.id==room_id,RoomType.hotel_id==hotel.id).with_for_update())
    if not room:
        raise HTTPException(404,"Room not found")
    return room

def room_data(room):
    return dict(id=room.id,name=room.name,capacity=room.capacity,total_rooms=room.total_rooms,base_rate=str(room.base_rate),currency=room.currency)

def hotel_data(db, hotel):
    rooms = db.scalars(select(RoomType).where(RoomType.hotel_id==hotel.id).order_by(RoomType.id)).all()
    log = db.scalar(select(AuditLog).where(AuditLog.target_type=="hotel",AuditLog.target_id==hotel.id).order_by(AuditLog.id.desc()).limit(1))
    return dict(id=hotel.id,partner_id=hotel.partner_id,name=hotel.name,is_demo=hotel.is_demo,pay_at_property=hotel.pay_at_property,property_type=hotel.property_type,city=hotel.city,address=hotel.address,description=hotel.description,cancellation_policy=hotel.cancellation_policy,status=hotel.status,amenities=list(db.scalars(select(HotelAmenity.name).where(HotelAmenity.hotel_id==hotel.id))),photos=list(db.scalars(select(HotelPhoto.url).where(HotelPhoto.hotel_id==hotel.id).order_by(HotelPhoto.id))),rooms=[room_data(r) for r in rooms],review_reason=log.reason if log and hotel.status!="pending" else None)

def metadata(db, hotel, payload):
    for k,v in payload.model_dump(exclude={"amenities","photos","room"}).items():
        setattr(hotel,k,v)
    db.flush()
    db.execute(delete(HotelAmenity).where(HotelAmenity.hotel_id==hotel.id))
    db.execute(delete(HotelPhoto).where(HotelPhoto.hotel_id==hotel.id))
    db.add_all([HotelAmenity(hotel_id=hotel.id,name=x) for x in dict.fromkeys(payload.amenities)])
    db.add_all([HotelPhoto(hotel_id=hotel.id,url=x) for x in dict.fromkeys(payload.photos)])

@router.get("/api/partner/hotels")
def list_owned(partner: Owner, db: DB):
    return [hotel_data(db,h) for h in db.scalars(select(Hotel).where(Hotel.partner_id==partner.id).order_by(Hotel.id.desc()))]

@router.post("/api/partner/hotels",status_code=201)
def create(payload: CreateHotel, partner: Owner, db: DB):
    hotel=Hotel(partner_id=partner.id,status="pending",**payload.model_dump(exclude={"amenities","photos","room"}))
    db.add(hotel); metadata(db,hotel,payload)
    db.add(RoomType(hotel_id=hotel.id,**payload.room.model_dump()))
    db.commit()
    return hotel_data(db,hotel)

@router.put("/api/partner/hotels/{hotel_id}")
def update(hotel_id:int,payload:HotelInput,partner:Owner,db:DB):
    hotel=own(db,partner,hotel_id,True)
    if hotel.status=="suspended": raise HTTPException(409,"Suspended hotels cannot be edited")
    metadata(db,hotel,payload); hotel.status="pending"; db.commit()
    return hotel_data(db,hotel)

@router.post("/api/partner/hotels/{hotel_id}/rooms",status_code=201)
def create_room(hotel_id:int,payload:RoomInput,partner:Owner,db:DB):
    hotel=own(db,partner,hotel_id,True)
    if hotel.status=="suspended": raise HTTPException(409,"Suspended hotel")
    if db.scalar(select(RoomType).where(RoomType.hotel_id==hotel.id,RoomType.name==payload.name)): raise HTTPException(409,"Room name already exists")
    room=RoomType(hotel_id=hotel.id,**payload.model_dump());db.add(room);db.commit()
    return room_data(room)

@router.put("/api/partner/hotels/{hotel_id}/rooms/{room_id}")
def update_room(hotel_id:int,room_id:int,payload:RoomInput,partner:Owner,db:DB):
    hotel=own(db,partner,hotel_id,True)
    if hotel.status=="suspended": raise HTTPException(409,"Suspended hotel")
    room=room_for(db,hotel,room_id)
    if db.scalar(select(RoomType).where(RoomType.hotel_id==hotel.id,RoomType.name==payload.name,RoomType.id!=room_id)): raise HTTPException(409,"Room name already exists")
    if db.scalar(select(Inventory).where(Inventory.room_type_id==room.id,Inventory.stay_date>=date.today(),Inventory.total>payload.total_rooms).limit(1)): raise HTTPException(409,"Reduce dated inventory before reducing total rooms")
    for k,v in payload.model_dump().items():setattr(room,k,v)
    db.commit();return room_data(room)

def stock_data(room, day, inv):
    return dict(date=day.isoformat(),total=inv.total if inv else 0,reserved=inv.reserved if inv else 0,available=inv.total-inv.reserved if inv else 0,nightly_rate=str(inv.nightly_rate if inv else room.base_rate),configured=bool(inv))

@router.get("/api/partner/hotels/{hotel_id}/rooms/{room_id}/inventory/{day}")
def get_stock(hotel_id:int,room_id:int,day:date,partner:Owner,db:DB):
    room=room_for(db,own(db,partner,hotel_id),room_id)
    return stock_data(room,day,db.get(Inventory,(room.id,day)))

@router.put("/api/partner/hotels/{hotel_id}/rooms/{room_id}/inventory/{day}")
def set_stock(hotel_id:int,room_id:int,day:date,payload:StockInput,partner:Owner,db:DB):
    hotel=own(db,partner,hotel_id,True)
    if hotel.status=="suspended": raise HTTPException(409,"Suspended hotel")
    room=room_for(db,hotel,room_id)
    if day<date.today() or payload.total>room.total_rooms: raise HTTPException(422,"Date must not be past and inventory cannot exceed room capacity")
    inv=db.get(Inventory,(room.id,day),with_for_update=True)
    if inv and payload.total<inv.reserved: raise HTTPException(409,"Cannot reduce inventory below reservations")
    if not inv:
        inv=Inventory(room_type_id=room.id,stay_date=day,reserved=0);db.add(inv)
    inv.total=payload.total;inv.nightly_rate=payload.nightly_rate;db.commit()
    return stock_data(room,day,inv)

@router.get("/api/admin/hotels")
def admin_list(admin:Admin,db:DB,offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=100)):
    return [hotel_data(db,h) for h in db.scalars(select(Hotel).order_by(Hotel.id.desc()).offset(offset).limit(limit))]

@router.post("/api/admin/hotels/{hotel_id}/decision")
def decide(hotel_id:int,payload:Decision,admin:Admin,db:DB):
    hotel=db.scalar(select(Hotel).where(Hotel.id==hotel_id).with_for_update())
    if not hotel: raise HTTPException(404,"Hotel not found")
    partner=db.get(Partner,hotel.partner_id)
    if partner.user_id==admin.id: raise HTTPException(403,"Cannot review your own hotel")
    if (hotel.status,payload.status) not in {("pending","approved"),("pending","rejected"),("approved","suspended")}: raise HTTPException(409,"Invalid review transition")
    if payload.status=="approved" and partner.status!="approved": raise HTTPException(409,"Partner is not approved")
    hotel.status=payload.status;db.add(AuditLog(actor_id=admin.id,target_type="hotel",target_id=hotel.id,action=payload.status,reason=payload.reason));db.commit()
    return hotel_data(db,hotel)

@router.get("/api/hotels")
def public_list(db:DB,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
    q=select(Hotel).join(Partner).where(Hotel.status=="approved",Partner.status=="approved")
    if not get_settings().allow_demo_bookings: q=q.where(Hotel.is_demo.is_(False))
    items=db.scalars(q.order_by(Hotel.id.desc()).offset(offset).limit(limit))
    return [{k:v for k,v in hotel_data(db,h).items() if k not in {"review_reason","partner_id"}} for h in items]
