"""Rank published real hotels from recent, deduplicated customer activity."""
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import current_user
from app.database import get_db
from app.hotels import hotel_data
from app.models import Hotel, Partner, User, HotelEngagement, Booking, RoomType, Review

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def eligible():
    return select(Hotel).join(Partner).where(
        Hotel.status == "approved", Partner.status == "approved", Hotel.is_demo.is_(False),
        select(RoomType.id).where(RoomType.hotel_id == Hotel.id).exists())


class Event(BaseModel):
    kind: Literal["view", "compare"]


@router.post("/api/hotels/{hotel_id}/engagement")
def engagement(hotel_id: int, event: Event, db: DB, user: Annotated[User, Depends(current_user)]):
    hotel = db.scalar(eligible().where(Hotel.id == hotel_id))
    if hotel is None:
        raise HTTPException(404, "Hotel not found")
    partner = db.get(Partner, hotel.partner_id)
    if user.is_admin or user.id == partner.user_id:
        return {"recorded": False}
    key = (hotel_id, user.id, event.kind)
    row = db.get(HotelEngagement, key)
    if row is None:
        db.add(HotelEngagement(hotel_id=hotel_id, user_id=user.id, kind=event.kind, occurred_at=now()))
    else:
        row.occurred_at = now()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"recorded": True}


@router.get("/api/hotels/trending")
def trending(db: DB, limit: int = Query(6, ge=1, le=20)):
    cutoff = now() - timedelta(days=7)
    hotels = db.scalars(eligible().order_by(Hotel.id.desc())).all()
    ids = [h.id for h in hotels]
    if not ids:
        return {"mode": "explore", "hotels": []}
    metrics = {h.id: [0, 0, 0, 0] for h in hotels}
    for hid, kind, count in db.execute(select(HotelEngagement.hotel_id, HotelEngagement.kind, func.count())
            .join(User, User.id == HotelEngagement.user_id)
            .where(HotelEngagement.hotel_id.in_(ids), HotelEngagement.occurred_at >= cutoff,
                   User.is_active.is_(True), User.is_admin.is_(False))
            .group_by(HotelEngagement.hotel_id, HotelEngagement.kind)):
        if kind in ("view", "compare"):
            metrics[hid][1 if kind == "view" else 3] = count
    for hid, count in db.execute(select(RoomType.hotel_id, func.count(Booking.id)).join(Booking)
            .where(RoomType.hotel_id.in_(ids), Booking.status == "confirmed", Booking.updated_at >= cutoff)
            .group_by(RoomType.hotel_id)):
        metrics[hid][0] = count
    for hid, rating, count in db.execute(select(RoomType.hotel_id, func.avg(Review.rating), func.count(Review.id))
            .join(Booking, Booking.room_type_id == RoomType.id).join(Review, Review.booking_id == Booking.id)
            .where(RoomType.hotel_id.in_(ids), Booking.status == "confirmed", Review.created_at >= cutoff)
            .group_by(RoomType.hotel_id)):
        metrics[hid][2] = float(rating) / 5 * min(count / 5, 1)
    maxima = [max(v[i] for v in metrics.values()) for i in range(4)]
    weights = (40, 25, 20, 15)
    scores = {hid: sum(w * v[i] / maxima[i] for i,w in enumerate(weights) if maxima[i])
              for hid,v in metrics.items()}
    ranked = sorted((h for h in hotels if scores[h.id] > 0), key=lambda h: (-scores[h.id], -h.id))
    # Never label zero-engagement listings as trending.
    chosen = (ranked or hotels)[:limit]
    return {"mode": "trending" if ranked else "explore", "hotels": [
        {k:v for k,v in hotel_data(db,h).items() if k not in {"review_reason","partner_id"}}
        for h in chosen]}
