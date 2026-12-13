from datetime import date,timedelta
from unittest.mock import patch
from uuid import uuid4
import json
from test_partners import TestPartners
from app.config import get_settings
from app.database import SessionLocal
from app.models import Hotel,RoomType,Inventory,Booking,Payment
from app.payments import signature
from app.bookings import now,expire_all

class PaymentTest(TestPartners):
    def test_test_checkout_and_late_capture(self):
        cfg=get_settings()
        with patch.object(cfg,"allow_demo_bookings",True),patch.object(cfg,"razorpay_key_id","rzp_test_example"),patch.object(cfg,"razorpay_key_secret","test_secret"),patch.object(cfg,"razorpay_webhook_secret","webhook_secret"):
            partner=self.submit("user_owner")
            self.client.post(f"/api/admin/partners/{partner['id']}/decision",headers=self.headers("user_admin"),json={"status":"approved","reason":"test"})
            start=date.today()+timedelta(days=1)
            with SessionLocal.begin() as db:
                h=Hotel(partner_id=partner["id"],name="Demo stay",city="Goa",property_type="Hotel",address="Test",description="Test",cancellation_policy="Test",status="approved",is_demo=True,pay_at_property=True)
                db.add(h);db.flush()
                r=RoomType(hotel_id=h.id,name="King",capacity=2,total_rooms=2,base_rate=1000);db.add(r);db.flush();rid=r.id
                db.add(Inventory(room_type_id=rid,stay_date=start,total=2,reserved=0,nightly_rate=1100))
            customer=self.headers("user_customer")
            other=self.headers("user_other")
            payload={"room_type_id":rid,"check_in":str(start),"check_out":str(start+timedelta(days=1)),"rooms":1,"guests":2,"expected_subtotal":"1100","request_id":str(uuid4()),"guest_name":"Test Guest","guest_email":"test@example.com","guest_phone":"1234567890","payment_method":"razorpay_test"}
            b=self.client.post("/api/reservations",headers=customer,json=payload).json()
            self.assertEqual(b["status"],"pending")
            url=f"/api/payments/{b['id']}"
            self.assertEqual(self.client.post(url+"/order",headers=other).status_code,404)
            with patch("app.payments.provider",return_value={"id":"order_ABC","amount":110000,"currency":"INR"}) as provider:
                order=self.client.post(url+"/order",headers=customer).json()
                self.assertEqual(order["amount"],110000)
                self.assertEqual(self.client.post(url+"/order",headers=customer).json()["order_id"],"order_ABC")
                self.assertEqual(provider.call_count,1)
            v={"razorpay_order_id":"order_ABC","razorpay_payment_id":"pay_ABC","razorpay_signature":"0"*64}
            self.assertEqual(self.client.post(url+"/verify",headers=customer,json=v).status_code,400)
            v["razorpay_signature"]=signature("test_secret",b"order_ABC|pay_ABC")
            entity={"id":"pay_ABC","order_id":"order_ABC","amount":110000,"currency":"INR","status":"captured","amount_refunded":0}
            with patch("app.payments.provider",return_value={**entity,"amount":1}):
                self.assertEqual(self.client.post(url+"/verify",headers=customer,json=v).status_code,409)
            with patch("app.payments.provider",return_value=entity):
                result=self.client.post(url+"/verify",headers=customer,json=v).json()
                self.assertEqual(result["status"],"confirmed")
                self.assertEqual(result["payment_status"],"captured")
                self.assertEqual(self.client.post(url+"/verify",headers=customer,json=v).json()["status"],"confirmed")
            b=self.client.post("/api/reservations",headers=customer,json={**payload,"request_id":str(uuid4())}).json()
            with patch("app.payments.provider",return_value={"id":"order_LATE","amount":110000,"currency":"INR"}):
                self.assertEqual(self.client.post(f"/api/payments/{b['id']}/order",headers=customer).status_code,200)
            with SessionLocal.begin() as db:
                db.get(Booking,b["id"]).expires_at=now()-timedelta(seconds=1)
            expire_all()
            event=json.dumps({"event":"payment.captured","payload":{"payment":{"entity":{**entity,"id":"pay_LATE","order_id":"order_LATE"}}}}).encode()
            hook="/api/payments/razorpay/webhook"
            self.assertEqual(self.client.post(hook,content=event,headers={"X-Razorpay-Signature":"invalid"}).status_code,400)
            for _ in range(2):
                self.assertEqual(self.client.post(hook,content=event,headers={"X-Razorpay-Signature":signature("webhook_secret",event)}).status_code,200)
            with SessionLocal() as db:
                self.assertEqual(db.get(Booking,b["id"]).status,"expired")
                self.assertEqual(db.query(Payment).filter_by(booking_id=b["id"]).one().status,"refund_required")
                self.assertEqual(db.get(Inventory,(rid,start)).reserved,1)
