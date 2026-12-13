from datetime import timedelta
from test_partners import TestPartners
from app.database import SessionLocal
from app.models import Hotel, HotelEngagement, RoomType
from app.trending import now


class TrendingTest(TestPartners):
    def test_real_properties_and_deduplication(self):
        partner = self.submit("user_owner")
        admin = self.headers("user_admin")
        self.client.post(f"/api/admin/partners/{partner['id']}/decision", headers=admin,
                         json={"status":"approved","reason":"test"})
        with SessionLocal.begin() as db:
            ids = []
            for name, demo in [("Real A",False),("Real B",False),("Demo",True)]:
                h = Hotel(partner_id=partner["id"], name=name, property_type="Hotel", city="Goa",
                          address="Test",description="Test",cancellation_policy="Test",status="approved",is_demo=demo)
                db.add(h); db.flush()
                db.add(RoomType(hotel_id=h.id,name="Standard",capacity=2,total_rooms=5,base_rate=1000))
                ids.append(h.id)
        url="/api/hotels/trending"
        initial=self.client.get(url).json()
        self.assertEqual(initial["mode"],"explore")
        self.assertEqual({h["id"] for h in initial["hotels"]},set(ids[:2]))
        customer=self.headers("user_customer")
        event=f"/api/hotels/{ids[0]}/engagement"
        self.assertEqual(self.client.post(event,json={"kind":"view"}).status_code,401)
        for _ in range(3):
            self.assertEqual(self.client.post(event,headers=customer,json={"kind":"view"}).status_code,200)
        self.assertEqual(self.client.post(f"/api/hotels/{ids[2]}/engagement",headers=customer,json={"kind":"view"}).status_code,404)
        result=self.client.get(url).json()
        self.assertEqual(result["mode"],"trending")
        self.assertEqual([h["id"] for h in result["hotels"]],[ids[0]])
        with SessionLocal.begin() as db:
            rows=db.query(HotelEngagement).all()
            self.assertEqual(len(rows),1)
            rows[0].occurred_at=now()-timedelta(days=8)
        self.assertEqual(self.client.get(url).json()["mode"],"explore")
