import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.auth import current_user, require_admin, require_partner, require_owned_hotel
from app.models import User, Partner, Hotel
from sqlalchemy import select

from app.bookings import router as booking_router, expire_all

@asynccontextmanager
async def lifespan(app):
    async def cleanup():
        while True:
            try:
                await asyncio.to_thread(expire_all)
            except Exception:
                logging.getLogger(__name__).exception("Booking expiry cleanup failed")
            await asyncio.sleep(30)
    task = asyncio.create_task(cleanup())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

app = FastAPI(title="CheckInn Core API", version="0.1.0", lifespan=lifespan)
app.include_router(booking_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "checkinn-core"}


@app.get("/health/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"status": "ready", "database": "connected"}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    partner = db.scalar(select(Partner).where(Partner.user_id == user.id))
    return {"id": user.id, "clerk_id": user.clerk_id, "is_admin": user.is_admin,
            "partner_status": partner.status if partner else None,
            "roles": ["customer"] + (["partner"] if partner and partner.status == "approved" else []) + (["admin"] if user.is_admin else [])}


@app.get("/api/admin/access")
def admin_access(user: User = Depends(require_admin)):
    return {"authorized": True, "user_id": user.id}


@app.get("/api/partner/access")
def partner_access(partner: Partner = Depends(require_partner)):
    return {"authorized": True, "partner_id": partner.id}


@app.get("/api/partner/hotels/{hotel_id}/access")
def hotel_access(hotel: Hotel = Depends(require_owned_hotel)):
    return {"authorized": True, "hotel_id": hotel.id}


from app.partners import router as partner_router
app.include_router(partner_router)

from app.hotels import router as hotel_router
app.include_router(hotel_router)

from app.trending import router as trending_router
app.include_router(trending_router)

from app.storefront import router as storefront_router
app.include_router(storefront_router)

from app.payments import router as payment_router
app.include_router(payment_router)

from app.sally import router as sally_router
app.include_router(sally_router)
