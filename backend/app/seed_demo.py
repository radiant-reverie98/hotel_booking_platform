"""Development-only fictional hotel inventory. Run: python -m app.seed_demo --yes"""
import argparse
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from app.database import SessionLocal
from app.models import User, Partner, Hotel, HotelAmenity, HotelPhoto, RoomType, Inventory

# Illustrative stock photos, not photographs of the fictional properties.
PHOTOS = [
    "1566073771259-6a8506099945", "1542314831-068cd1dbfeeb",
    "1571896349842-33c89424de2d", "1564501049412-61c2a3083791",
    "1455587734955-081b22074882", "1520250497591-112f2f40a3f4",
]
ROOM_PHOTOS = ["1611892440504-42a792e24d32", "1566665797739-1674de7a421a"]
DESTINATIONS = [
    ("Jodhpur", "Rajasthan", "Blue Courtyard", "Desert Pearl", "Mehrangarh Retreat"),
    ("Jaipur", "Rajasthan", "Pink Courtyard", "Amber Garden", "Royal Aravalli"),
    ("Udaipur", "Rajasthan", "Lake Breeze", "Lotus Terrace", "Silver Lake Retreat"),
    ("Goa", "Goa", "Palm Cove", "Ocean Veranda", "Coral Bay Retreat"),
    ("Mumbai", "Maharashtra", "Harbour Nest", "Marine Terrace", "Skyline Retreat"),
    ("New Delhi", "Delhi", "Capital Courtyard", "Garden Avenue", "Imperial Retreat"),
    ("Manali", "Himachal Pradesh", "Pine Haven", "Mountain Terrace", "Snow Valley Retreat"),
    ("Bengaluru", "Karnataka", "Garden Nest", "Urban Grove", "Orchid Retreat"),
]


def seed(db, owner_id=None, days=180):
    if owner_id is not None:
        partner = db.get(Partner, owner_id)
        if not partner or partner.status != "approved":
            raise ValueError("Choose an approved partner ID.")
    else:
        user = db.scalar(select(User).where(User.clerk_id == "demo_checkinn_inventory"))
        if user is None:
            user = User(clerk_id="demo_checkinn_inventory", email="inventory@example.invalid",
                        full_name="Demo Inventory", is_active=False, is_admin=False)
            db.add(user)
            db.flush()
        partner = db.scalar(select(Partner).where(Partner.user_id == user.id))
        if partner is None:
            partner = Partner(user_id=user.id, legal_name="CheckInn Demo Properties",
                              business_type="Hotel", contact_name="Demo Manager",
                              contact_email="inventory@example.invalid", contact_phone="0000000000",
                              designation="Manager", registered_address="Fictional demo address",
                              city="Jodhpur", state="Rajasthan", postal_code="342001",
                              country="India", status="approved")
            db.add(partner)
            db.flush()
    counts = dict(hotels=0, rooms=0, inventory=0, photos=0)
    today = date.today()
    for index, (city, state, *names) in enumerate(DESTINATIONS):
        for tier, name in enumerate(names):
            name = f"{name} — Demo"
            hotel = db.scalar(select(Hotel).where(Hotel.partner_id == partner.id, Hotel.name == name))
            if hotel is None:
                hotel = Hotel(is_demo=True, pay_at_property=True, partner_id=partner.id, name=name, property_type=["Hotel", "Boutique Hotel", "Resort"][tier],
                              city=city, address=f"Illustrative location, {city}, {state}, India",
                              description=f"Fictional sample stay in {city}, with comfortable rooms and a relaxing atmosphere. Stock photos are illustrative.",
                              cancellation_policy="Demo policy: free cancellation until 48 hours before arrival.",
                              status="approved")
                db.add(hotel)
                db.flush()
                counts["hotels"] += 1
                amenities = ["Wi-Fi", "Air Conditioning", "Parking", "Room Service", "Breakfast"]
                if tier >= 1:
                    amenities += ["Restaurant", "Swimming Pool"]
                if tier == 2:
                    amenities += ["Spa", "Gym"]
                db.add_all(HotelAmenity(hotel_id=hotel.id, name=a) for a in amenities)
                for photo in [PHOTOS[(index * 3 + tier) % len(PHOTOS)], *ROOM_PHOTOS]:
                    db.add(HotelPhoto(hotel_id=hotel.id, url=f"https://images.unsplash.com/photo-{photo}?auto=format&fit=crop&w=1200&q=80"))
                    counts["photos"] += 1
            for r, (room_name, capacity, total) in enumerate([("Standard", 2, 12), ("Deluxe", 2, 8), ("Family Suite", 4, 5)]):
                room = db.scalar(select(RoomType).where(RoomType.hotel_id == hotel.id, RoomType.name == room_name))
                if room is None:
                    room = RoomType(hotel_id=hotel.id, name=room_name, capacity=capacity, total_rooms=total,
                                    base_rate=Decimal(1800 + index * 170 + tier * 1600 + r * 1100), currency="INR")
                    db.add(room)
                    db.flush()
                    counts["rooms"] += 1
                existing = set(db.scalars(select(Inventory.stay_date).where(Inventory.room_type_id == room.id,
                                                                          Inventory.stay_date >= today,
                                                                          Inventory.stay_date < today + timedelta(days=days))))
                for offset in range(days):
                    day = today + timedelta(days=offset)
                    if day not in existing:
                        rate = room.base_rate * (Decimal("1.20") if day.weekday() >= 5 else Decimal("1"))
                        db.add(Inventory(room_type_id=room.id, stay_date=day, total=max(0, room.total_rooms - offset % 4),
                                         reserved=0, nightly_rate=rate))
                        counts["inventory"] += 1
    return partner.id, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="Confirm this is a development database")
    parser.add_argument("--partner-id", type=int, help="Optional existing approved partner ID")
    parser.add_argument("--days", type=int, default=180, choices=range(1, 366), metavar="1-365")
    args = parser.parse_args()
    if not args.yes:
        parser.error("Use --yes only for a development database.")
    with SessionLocal.begin() as db:
        partner, counts = seed(db, args.partner_id, args.days)
    print(f"Demo partner ID: {partner}. Inserted: {counts}")


if __name__ == "__main__":
    main()
