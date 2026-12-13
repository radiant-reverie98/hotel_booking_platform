from datetime import date, timedelta
from unittest.mock import patch
from test_partners import TestPartners
from app import ai_provider
from app.config import get_settings
from app.database import SessionLocal
from app.models import Hotel, RoomType, Inventory, HotelAmenity, Booking, Review
from app.sally import hotel_search, Criteria

class SallyTest(TestPartners):
    def test_real_search_and_persistent_private_chat(self):
        owner=self.submit("user_owner")
        self.client.post(f"/api/admin/partners/{owner['id']}/decision",headers=self.headers("user_admin"),
            json={"status":"approved","reason":"test"})
        day=date.today()+timedelta(days=2)
        with SessionLocal.begin() as db:
            h=Hotel(partner_id=owner["id"],name="Garden Inn",property_type="Hotel",city="Jaipur",address="Test",
                description="Garden",cancellation_policy="Flexible",status="approved")
            db.add(h);db.flush()
            db.add(HotelAmenity(hotel_id=h.id,name="Pool"))
            r=RoomType(hotel_id=h.id,name="Standard",capacity=2,total_rooms=2,base_rate=1000)
            db.add(r);db.flush()
            db.add_all([Inventory(room_type_id=r.id,stay_date=day+timedelta(days=i),total=2,reserved=0,nightly_rate=1500+i*500) for i in range(2)])
            b=Booking(user_id=1,room_type_id=r.id,check_in=date.today()-timedelta(days=3),check_out=date.today()-timedelta(days=1),
                guests=2,rooms=1,total_amount=2000,status="confirmed")
            db.add(b);db.flush();db.add(Review(booking_id=b.id,rating=4,comment="Clean pool"))
            hotel_id=h.id
        criteria={"city":"Jaipur","check_in":str(day),"check_out":str(day+timedelta(days=2)),"required_amenities":["Pool"]}
        with SessionLocal() as db:
            results=hotel_search(db,Criteria(**criteria))
            self.assertEqual(results[0]["stay_total"],"3500.00")
            self.assertEqual(results[0]["rating"],4)
            self.assertEqual(results[0]["review_count"],1)
            self.assertEqual(hotel_search(db,Criteria(**{**criteria,"required_amenities":["Spa"]})),[])
        headers=self.headers("user_traveler"); other=self.headers("user_other")
        url="/api/sally/conversations"
        cid=self.client.post(url,headers=headers).json()["id"]
        path=f"{url}/{cid}"
        self.assertEqual(self.client.get(path,headers=other).status_code,404)
        self.assertEqual(self.client.delete(path,headers=other).status_code,404)
        import json
        responses=[{"tool_calls":[{"id":"call_1","type":"function","function":{"name":"search_hotels","arguments":json.dumps(criteria)}}]},
            {"content":"Garden Inn has a pool."}]
        with patch.object(get_settings(),"ai_api_key","fake"),patch.object(ai_provider,"chat",side_effect=responses) as model,patch.object(ai_provider,"retrieve") as retrieve:
            result=self.client.post(path+"/messages",headers=headers,json={"content":"Find a pool hotel","criteria":criteria})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["workspace"]["hotels"][0]["id"],hotel_id)
            self.assertEqual(result.json()["memory_status"],"disabled")
            self.assertIn("Clean pool",str(model.call_args_list[1]))
            retrieve.assert_not_called()
        self.assertEqual(len(self.client.get(path,headers=headers).json()["messages"]),2)
        self.assertEqual(self.client.get(url,headers=other).json(),[])
        with patch.object(ai_provider,"forget"):
            self.assertEqual(self.client.delete(path,headers=headers).status_code,200)
        self.assertEqual(self.client.get(path,headers=headers).status_code,404)

    def test_memory_opt_in_and_provider_failure(self):
        h=self.headers("user_memory")
        self.assertFalse(self.client.get("/api/sally/memory",headers=h).json()["enabled"])
        self.assertEqual(self.client.put("/api/sally/memory",headers=h,json={"enabled":True,"preferences":"Quiet rooms"}).status_code,200)
        cid=self.client.post("/api/sally/conversations",headers=h).json()["id"]
        url=f"/api/sally/conversations/{cid}"
        with patch.object(get_settings(),"ai_api_key","fake"),patch.object(ai_provider,"retrieve",return_value=["I like pools"]),patch.object(ai_provider,"chat",return_value={"content":"What dates?"}) as model:
            r=self.client.post(url+"/messages",headers=h,json={"content":"Plan a stay"})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["memory_status"],"retrieved")
            self.assertIn("I like pools",str(model.call_args))
            self.assertIn("Quiet rooms",str(model.call_args))
        with patch.object(get_settings(),"ai_api_key","fake"),patch.object(ai_provider,"retrieve",side_effect=RuntimeError),patch.object(ai_provider,"chat",side_effect=RuntimeError):
            self.assertEqual(self.client.post(url+"/messages",headers=h,json={"content":"Try again"}).status_code,502)
        self.assertEqual(len(self.client.get(url,headers=h).json()["messages"]),3)
        with patch.object(ai_provider,"forget") as forget:
            result=self.client.put("/api/sally/memory",headers=h,json={"enabled":False,"preferences":"Quiet rooms"})
            self.assertEqual(result.json()["preferences"],"")
            forget.assert_called_once()
