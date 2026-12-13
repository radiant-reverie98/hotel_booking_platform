from datetime import date, timedelta
from test_partners import TestPartners
from app.database import SessionLocal
from app.models import Hotel, RoomType, Inventory, Booking
from app.bookings import now, expire_all

class BookingTest(TestPartners):
    def test_hold_cancel_expire_and_ownership(self):
        partner=self.submit("user_owner")
        admin=self.headers("user_admin")
        self.client.post(f"/api/admin/partners/{partner['id']}/decision",headers=admin,json={"status":"approved","reason":"test"})
        day=date.today()+timedelta(days=1)
        with SessionLocal.begin() as db:
            hotel=Hotel(partner_id=partner["id"],name="Test",property_type="Hotel",city="Goa",address="Test",description="Test",cancellation_policy="Test",status="approved")
            db.add(hotel);db.flush()
            room=RoomType(hotel_id=hotel.id,name="Standard",capacity=2,total_rooms=1,base_rate=1000)
            db.add(room);db.flush();rid=room.id
            db.add_all([Inventory(room_type_id=rid,stay_date=day+timedelta(days=i),total=1,reserved=0,nightly_rate=1000+500*i) for i in range(2)])
        payload={"room_type_id":rid,"check_in":day.isoformat(),"check_out":(day+timedelta(days=2)).isoformat(),"rooms":1,"guests":2}
        customer=self.headers("user_customer")
        other=self.headers("user_other")
        r=self.client.post("/api/bookings/quote",json=payload)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(float(r.json()["subtotal"]),2500)
        self.assertEqual(self.client.post("/api/bookings",headers=customer,json={**payload,"expected_subtotal":"1000"}).status_code,409)
        payload["expected_subtotal"]="2500"
        r=self.client.post("/api/bookings",headers=customer,json=payload)
        self.assertEqual(r.status_code,201,r.text);bid=r.json()["id"]
        self.assertEqual(self.client.post("/api/bookings",headers=customer,json=payload).json()["id"],bid)
        self.assertEqual(self.client.post("/api/bookings",headers=other,json=payload).status_code,409)
        self.assertEqual(self.client.post(f"/api/bookings/{bid}/cancel",headers=other).status_code,404)
        self.assertEqual(self.client.get("/api/partner/bookings",headers=self.headers("user_owner")).json()[0]["id"],bid)
        self.assertEqual(self.client.post(f"/api/bookings/{bid}/cancel",headers=customer).json()["status"],"cancelled")
        self.assertEqual(self.client.post(f"/api/bookings/{bid}/cancel",headers=customer).json()["status"],"cancelled")
        bid=self.client.post("/api/bookings",headers=other,json=payload).json()["id"]
        with SessionLocal.begin() as db:
            db.get(Booking,bid).expires_at=now()-timedelta(seconds=1)
        expire_all()
        with SessionLocal() as db:
            self.assertEqual(db.get(Booking,bid).status,"expired")
            self.assertEqual(db.get(Inventory,(rid,day)).reserved,0)
