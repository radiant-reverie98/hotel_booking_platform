"""Razorpay sandbox checkout; all amounts and fulfillment verified on the server."""
import base64
import hashlib
import hmac
import json
import re
from urllib.request import Request as HTTPRequest, urlopen
from urllib.error import URLError
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from typing import Annotated
from sqlalchemy import select
from app.bookings import DB, Customer, data, room_lock, now, release
from app.config import get_settings
from app.models import Booking, Payment

router=APIRouter()
OrderId=Annotated[str,StringConstraints(pattern=r"^order_[A-Za-z0-9]+$",max_length=100)]
PaymentId=Annotated[str,StringConstraints(pattern=r"^pay_[A-Za-z0-9]+$",max_length=100)]

def settings():
    cfg=get_settings()
    if not cfg.allow_demo_bookings or not cfg.razorpay_key_id.startswith("rzp_test_") or not cfg.razorpay_key_secret:
        raise HTTPException(503,"Razorpay test checkout is not configured")
    return cfg

def provider(method,path,body=None):
    cfg=settings()
    auth=base64.b64encode((cfg.razorpay_key_id+":"+cfg.razorpay_key_secret).encode()).decode()
    req=HTTPRequest("https://api.razorpay.com/v1/"+path,
        data=json.dumps(body).encode() if body is not None else None,method=method,
        headers={"Authorization":"Basic "+auth,"Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=12) as response:
            return json.load(response)
    except (URLError,TimeoutError,ValueError):
        raise HTTPException(502,"Razorpay could not complete the request. Please try again.") from None

def locked(db,booking_id,user_id=None):
    q=select(Booking).where(Booking.id==booking_id)
    if user_id is not None: q=q.where(Booking.user_id==user_id)
    booking=db.scalar(q)
    if not booking or booking.payment_method!="razorpay_test":
        raise HTTPException(404,"Test booking not found")
    room_lock(db,booking.room_type_id)
    return db.scalar(q.with_for_update().execution_options(populate_existing=True))

def amount_minor(booking):
    return int(booking.total_amount*100)

def payment_for(db,b):
    return db.scalar(select(Payment).where(Payment.booking_id==b.id).with_for_update())

def signature(secret,message):
    return hmac.new(secret.encode(),message,hashlib.sha256).hexdigest()

@router.post("/api/payments/{booking_id}/order")
def create_order(booking_id:int,db:DB,user:Customer):
    cfg=settings()
    b=locked(db,booking_id,user.id)
    if b.status!="pending" or not b.expires_at or b.expires_at<=now():
        raise HTTPException(409,"This checkout is no longer active")
    p=payment_for(db,b)
    if p is None:
        amount=amount_minor(b)
        order=provider("POST","orders",{"amount":amount,"currency":b.currency,
            "receipt":f"CI-test-{b.id}","partial_payment":False})
        oid=order.get("id","")
        if not re.fullmatch(r"order_[A-Za-z0-9]+",oid) or order.get("amount")!=amount or order.get("currency")!=b.currency:
            raise HTTPException(502,"Payment order details did not match")
        p=Payment(booking_id=b.id,provider_order_id=oid,amount=b.total_amount,currency=b.currency,status="pending")
        db.add(p)
        db.commit()
    return {"key_id":cfg.razorpay_key_id,"order_id":p.provider_order_id,
            "amount":amount_minor(b),"currency":b.currency,"test_mode":True}

class Verification(BaseModel):
    razorpay_order_id:OrderId
    razorpay_payment_id:PaymentId
    razorpay_signature:Annotated[str,StringConstraints(pattern=r"^[0-9a-fA-F]{64}$")]

def apply_capture(db,b,p,entity):
    # Compare provider data to persisted order and full charge; never trust browser amounts.
    pid=entity.get("id","")
    if not re.fullmatch(r"pay_[A-Za-z0-9]+",pid) or entity.get("order_id")!=p.provider_order_id or entity.get("amount")!=amount_minor(b) or entity.get("currency")!=b.currency:
        raise HTTPException(409,"Payment did not match this booking")
    if entity.get("status")!="captured" or entity.get("amount_refunded",0)!=0:
        raise HTTPException(409,"Payment has not been captured")
    if p.provider_payment_id and p.provider_payment_id!=pid:
        raise HTTPException(409,"Different payment already recorded")
    if p.status in ("captured","refund_required"):
        return data(db,b)
    p.provider_payment_id=pid
    if b.status=="pending" and b.expires_at and b.expires_at>now():
        b.status="confirmed"
        b.expires_at=None
        p.status="captured"
    else:
        # No inventory is re-acquired after expiration/cancellation.
        if b.status=="pending":
            release(db,b,"expired")
        p.status="refund_required"
    db.commit()
    return data(db,b)

@router.post("/api/payments/{booking_id}/verify")
def verify(booking_id:int,v:Verification,db:DB,user:Customer):
    cfg=settings()
    b=locked(db,booking_id,user.id)
    p=payment_for(db,b)
    if not p or p.provider_order_id!=v.razorpay_order_id:
        raise HTTPException(409,"Order does not belong to this booking")
    expected=signature(cfg.razorpay_key_secret,(p.provider_order_id+"|"+v.razorpay_payment_id).encode())
    if not hmac.compare_digest(expected,v.razorpay_signature.lower()):
        raise HTTPException(400,"Invalid payment signature")
    entity=provider("GET","payments/"+v.razorpay_payment_id)
    if entity.get("id")!=v.razorpay_payment_id:
        raise HTTPException(409,"Payment identity mismatch")
    return apply_capture(db,b,p,entity)

@router.post("/api/payments/{booking_id}/reconcile")
def reconcile(booking_id:int,db:DB,user:Customer):
    settings()
    b=locked(db,booking_id,user.id)
    p=payment_for(db,b)
    if not p: return data(db,b)
    if p.status in ("captured","refund_required"): return data(db,b)
    response=provider("GET","orders/"+p.provider_order_id+"/payments")
    for payment in response.get("items",[]):
        if payment.get("status")=="captured" and payment.get("amount_refunded",0)==0:
            return apply_capture(db,b,p,payment)
    return data(db,b)

@router.post("/api/payments/razorpay/webhook")
async def webhook(request:Request,db:DB):
    cfg=settings()
    if not cfg.razorpay_webhook_secret:
        raise HTTPException(503,"Webhook not configured")
    raw=await request.body()
    supplied=request.headers.get("X-Razorpay-Signature","")
    if not hmac.compare_digest(signature(cfg.razorpay_webhook_secret,raw),supplied):
        raise HTTPException(400,"Invalid webhook signature")
    try:
        event=json.loads(raw)
        if event.get("event")!="payment.captured": return {"received":True}
        entity=event["payload"]["payment"]["entity"]
    except (ValueError,KeyError,TypeError):
        raise HTTPException(400,"Invalid event") from None
    p=db.scalar(select(Payment).where(Payment.provider_order_id==entity.get("order_id")))
    if not p:return {"received":True}
    b=locked(db,p.booking_id)
    p=payment_for(db,b)
    apply_capture(db,b,p,entity)
    return {"received":True}
