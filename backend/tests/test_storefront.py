from datetime import date, timedelta
from uuid import uuid4
from test_partners import TestPartners
from app.database import SessionLocal
from app.models import Hotel, RoomType, Inventory

class StorefrontTest(TestPartners):
    def test_pay_at_property(self):
        partner=self.submit("user_owner")
        self.client.post(f"/api/admin/partners/{partner['id']}/decision",headers=self.headers("user_admin"),json={"status":"approved","reason":"test"})
        start=date.today()+timedelta(days=1)
        with SessionLocal.begin() as db:
            h=Hotel(partner_id=partner["id"],name="Actual stay",city="Goa",property_type="Hotel",address="Test",description="Test",cancellation_policy="Test",status="approved")
            db.add(h);db.flush();hid=h.id
            r=RoomType(hotel_id=hid,name="King",capacity=2,total_rooms=1,base_rate=1000);db.add(r);db.flush();rid=r.id
            db.add(Inventory(room_type_id=rid,stay_date=start,total=1,reserved=0,nightly_rate=1100))
        customer=self.headers("user_customer")
        payload={"room_type_id":rid,"check_in":str(start),"check_out":str(start+timedelta(days=1)),"rooms":1,"guests":2,"expected_subtotal":"1100","request_id":str(uuid4()),"guest_name":"Test Guest","guest_email":"test@example.com","guest_phone":"1234567890"}
        self.assertEqual(self.client.post("/api/reservations",headers=customer,json=payload).status_code,409)
        self.assertEqual(self.client.put(f"/api/partner/hotels/{hid}/payment-policy",headers=self.headers("user_owner"),json={"enabled":True}).status_code,200)
        q={"check_in":payload["check_in"],"check_out":payload["check_out"],"guests":2,"rooms":1}
        self.assertEqual(self.client.get("/api/stays",params=q).json()[0]["stay_prices"][str(rid)],"1100.00")
        r=self.client.post("/api/reservations",headers=customer,json=payload);self.assertEqual(r.status_code,201,r.text)
        b=r.json();self.assertEqual(b["status"],"confirmed");self.assertEqual(b["payment_method"],"pay_at_property")
        self.assertEqual(self.client.post("/api/reservations",headers=customer,json=payload).json()["id"],b["id"])
        self.assertEqual(self.client.get("/api/stays",params=q).json(),[])
        self.assertEqual(self.client.post(f"/api/bookings/{b['id']}/cancel",headers=customer).json()["status"],"cancelled")
        self.assertEqual(len(self.client.get("/api/stays",params=q).json()),1)
