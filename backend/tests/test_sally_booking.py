import json
from datetime import date, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from test_partners import TestPartners
from app import ai_provider
from app.config import get_settings
from app.database import SessionLocal
from app.models import Booking, Hotel, Inventory, RoomType


class SallyBookingTest(TestPartners):
    def setUp(self):
        super().setUp()
        owner=self.submit("user_property_owner")
        self.client.post(f"/api/admin/partners/{owner['id']}/decision",headers=self.headers("user_admin"),
            json={"status":"approved","reason":"test"})
        self.start=date.today()+timedelta(days=1)
        self.end=self.start+timedelta(days=2)
        with SessionLocal.begin() as db:
            h=Hotel(partner_id=owner["id"],name="Courtyard",property_type="Hotel",city="Jaipur",
                address="Test road",description="Test property",cancellation_policy="Flexible",status="approved",pay_at_property=True)
            db.add(h);db.flush();self.hid=h.id
            other=Hotel(partner_id=owner["id"],name="Other",property_type="Hotel",city="Jaipur",
                address="Test road",description="Test",cancellation_policy="Flexible",status="approved",pay_at_property=True)
            db.add(other);db.flush()
            r=RoomType(hotel_id=h.id,name="King",capacity=2,total_rooms=1,base_rate=1000)
            r2=RoomType(hotel_id=other.id,name="Other room",capacity=2,total_rooms=1,base_rate=1000)
            db.add_all([r,r2]);db.flush();self.rid=r.id;self.other_rid=r2.id
            db.add_all([Inventory(room_type_id=r.id,stay_date=self.start+timedelta(days=i),total=1,reserved=0,nightly_rate=1200+i*300) for i in range(2)])
        self.h=self.headers("user_traveler")
        self.other=self.headers("user_other")
        self.cid=self.client.post("/api/sally/conversations",headers=self.h).json()["id"]
        self.path=f"/api/sally/conversations/{self.cid}"
        self.criteria={"check_in":str(self.start),"check_out":str(self.end),"guests":2,"rooms":1,"city":"Jaipur"}

    def turn(self,name,args,headers=None,path=None):
        headers=headers or self.h
        path=path or self.path
        responses=[{"tool_calls":[{"id":"call_1","type":"function","function":{"name":name,"arguments":json.dumps(args)}}]},
                   {"content":"Here are the verified details."}]
        with patch.object(get_settings(),"ai_api_key","fake"),patch.object(ai_provider,"chat",side_effect=responses) as model:
            response=self.client.post(path+"/messages",headers=headers,json={"content":"Help with reservation","criteria":self.criteria})
            self.assertEqual(response.status_code,200,response.text)
            sent=str(model.call_args_list[-1])
        return response.json()["message"],sent

    def test_checkout_quote_persists_without_holding_inventory(self):
        message,sent=self.turn("prepare_checkout",{"hotel_id":self.hid})
        attachment=message["attachment"]
        self.assertEqual(attachment["kind"],"checkout_quote")
        q=attachment["quote"]
        self.assertEqual(q["subtotal"],"2700.00")
        self.assertEqual(q["room_type_id"],self.rid)
        self.assertEqual(q["payment_methods"],["pay_at_property"])
        self.assertTrue(q["not_reserved"])
        path=urlparse(q["checkout_path"])
        self.assertEqual(path.path,f"/reserve/{self.hid}")
        self.assertEqual(parse_qs(path.query)["room_type_id"],[str(self.rid)])
        self.assertEqual(parse_qs(path.query)["check_in"],[str(self.start)])
        self.assertEqual(self.client.get(self.path,headers=self.h).json()["messages"][-1]["attachment"],attachment)
        self.assertEqual(self.client.get(self.path,headers=self.other).status_code,404)
        with SessionLocal() as db:
            self.assertEqual(db.query(Booking).count(),0)
            self.assertEqual(db.get(Inventory,(self.rid,self.start)).reserved,0)
        # A newer rate is authoritative, not the stale amount in a quote card.
        with SessionLocal.begin() as db:
            db.get(Inventory,(self.rid,self.start)).nightly_rate=1300
        payload={"room_type_id":self.rid,"check_in":str(self.start),"check_out":str(self.end),
            "guests":2,"rooms":1,"expected_subtotal":q["subtotal"],"request_id":str(uuid4()),
            "guest_name":"Travel Guest","guest_email":"private@example.test","guest_phone":"1234567890"}
        self.assertEqual(self.client.post("/api/reservations",headers=self.h,json=payload).status_code,409)
        payload["expected_subtotal"]="2800.00"
        reserved=self.client.post("/api/reservations",headers=self.h,json=payload)
        self.assertEqual(reserved.status_code,201,reserved.text)
        reference=reserved.json()["reference"]
        status,model_context=self.turn("get_booking_status",{"reference":reference})
        self.assertEqual(status["attachment"]["bookings"][0]["status"],"confirmed")
        self.assertNotIn("private@example.test",model_context)
        self.assertNotIn("1234567890",model_context)
        other_id=self.client.post("/api/sally/conversations",headers=self.other).json()["id"]
        other_path=f"/api/sally/conversations/{other_id}"
        foreign,sent=self.turn("get_booking_status",{"reference":reference},self.other,other_path)
        self.assertIsNone(foreign["attachment"])
        self.assertIn("Booking not found",sent)
        history,_=self.turn("get_booking_history",{},self.other,other_path)
        self.assertIsNone(history["attachment"])

    def test_invalid_selection_and_unavailable_property(self):
        bad,_=self.turn("prepare_checkout",{"hotel_id":self.hid,"room_type_id":self.other_rid})
        self.assertIsNone(bad["attachment"])
        with SessionLocal.begin() as db:
            db.get(Inventory,(self.rid,self.start)).reserved=1
        unavailable,_=self.turn("prepare_checkout",{"hotel_id":self.hid})
        self.assertIsNone(unavailable["attachment"])
        with SessionLocal.begin() as db:
            h=db.get(Hotel,self.hid);h.status="suspended"
        suspended,_=self.turn("prepare_checkout",{"hotel_id":self.hid})
        self.assertIsNone(suspended["attachment"])

    def test_room_options_and_unbookable_property(self):
        msg,_=self.turn("get_room_options",{"hotel_id":self.hid})
        self.assertEqual(msg["attachment"]["kind"],"room_options")
        with SessionLocal.begin() as db:
            db.get(Hotel,self.hid).pay_at_property=False
        msg,_=self.turn("prepare_checkout",{"hotel_id":self.hid})
        self.assertIsNone(msg["attachment"])
