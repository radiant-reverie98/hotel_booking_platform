import unittest
from datetime import date,timedelta
from test_partners import TestPartners
from app.database import SessionLocal
from app.models import Inventory

class HotelsTest(TestPartners):
    def test_inventory_and_publication(self):
        pending=self.submit("user_owner")
        admin=self.headers("user_admin")
        owner=self.headers("user_owner")
        other=self.headers("user_other")
        self.client.post(f"/api/admin/partners/{pending['id']}/decision",headers=admin,json={"status":"approved","reason":"Test"})
        payload={"name":"Sample Hotel","property_type":"Hotel","city":"Jaipur","address":"Test road","description":"Sample","cancellation_policy":"Flexible","amenities":["Wi-Fi"],"photos":["https://example.com/photo.jpg"],"room":{"name":"Deluxe","capacity":2,"total_rooms":10,"base_rate":"1500.00"}}
        url="/api/partner/hotels"
        self.assertEqual(self.client.post(url,headers=other,json=payload).status_code,403)
        response=self.client.post(url,headers=owner,json=payload)
        self.assertEqual(response.status_code,201,response.text)
        hotel=response.json(); hid=hotel["id"]; rid=hotel["rooms"][0]["id"]
        self.assertEqual(self.client.get("/api/hotels").json(),[])
        self.assertEqual(self.client.post(f"/api/admin/hotels/{hid}/decision",headers=owner,json={"status":"approved","reason":"Test"}).status_code,403)
        p=self.submit("user_other")
        self.client.post(f"/api/admin/partners/{p['id']}/decision",headers=admin,json={"status":"approved","reason":"Test"})
        self.assertEqual(self.client.get(url,headers=other).json(),[])
        day=(date.today()+timedelta(days=1)).isoformat()
        stock=f"{url}/{hid}/rooms/{rid}/inventory/{day}"
        self.assertEqual(self.client.put(stock,headers=other,json={"total":5,"nightly_rate":"1600"}).status_code,404)
        self.assertEqual(self.client.put(stock,headers=owner,json={"total":11,"nightly_rate":"1600"}).status_code,422)
        self.assertEqual(self.client.put(stock,headers=owner,json={"total":8,"nightly_rate":"1600"}).json()["available"],8)
        with SessionLocal() as db:
            inv=db.get(Inventory,(rid,date.fromisoformat(day)));inv.reserved=3;db.commit()
        self.assertEqual(self.client.put(stock,headers=owner,json={"total":2,"nightly_rate":"1600"}).status_code,409)
        self.assertEqual(self.client.post(f"{url}/{hid}/rooms",headers=owner,json={"name":"Suite","capacity":4,"total_rooms":2,"base_rate":"3000"}).status_code,201)
        self.assertEqual(self.client.post(f"/api/admin/hotels/{hid}/decision",headers=admin,json={"status":"approved","reason":"Test"}).status_code,200)
        self.assertEqual(self.client.get("/api/hotels").json()[0]["id"],hid)
        payload.pop("room")
        self.assertEqual(self.client.put(f"{url}/{hid}",headers=owner,json=payload).json()["status"],"pending")
        self.assertEqual(self.client.get("/api/hotels").json(),[])

if __name__=="__main__":unittest.main()
