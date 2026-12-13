"""Run one Celery beat scheduler and a dedicated ingestion worker."""
from celery import Celery
from celery.utils.log import get_task_logger
from redis import Redis
from app.config import get_settings
from app.ingestion import reconcile, KINDS

logger=get_task_logger(__name__)
settings=get_settings()
celery=Celery("checkinn_ingestion",broker=settings.redis_url)
celery.conf.update(task_ignore_result=True,task_acks_late=True,worker_prefetch_multiplier=1,
    task_soft_time_limit=540,task_time_limit=600,
    beat_schedule={"reconcile-vector-indexes":{"task":"checkinn.ingest","schedule":max(10,settings.ingestion_interval_seconds)}})

@celery.task(name="checkinn.ingest",bind=True,autoretry_for=(Exception,),retry_backoff=True,retry_backoff_max=300,max_retries=4)
def ingest(self):
    lock=Redis.from_url(settings.redis_url).lock("checkinn:ingestion:lock",timeout=900)
    if not lock.acquire(blocking=False): return
    try:
        for kind in KINDS:
            logger.info("Ingestion %s: %s",kind,reconcile(kind))
    finally:
        if lock.owned(): lock.release()


if settings.travel_refresh_enabled:
    celery.conf.beat_schedule["refresh-upcoming-itinerary"]={
        "task":"checkinn.refresh_itinerary",
        "schedule":max(1800,settings.travel_refresh_interval_seconds),
    }

@celery.task(name="checkinn.refresh_itinerary")
def refresh_itinerary():
    """Bounded optional refresh; never changes the proposed activity schedule."""
    if not settings.travel_refresh_enabled:return
    import json
    from datetime import datetime, UTC, date, timedelta
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import Conversation, User
    from app.travel_agent import TravelTurn
    lock=Redis.from_url(settings.redis_url).lock("checkinn:travel:refresh",timeout=900)
    if not lock.acquire(blocking=False):return
    try:
        candidates=[]
        with SessionLocal() as db:
            rows=db.execute(select(Conversation.id,Conversation.itinerary).join(User).where(
                Conversation.itinerary.is_not(None),User.is_active.is_(True))).yield_per(100)
            for cid,raw in rows:
                try:
                    plan=json.loads(raw)
                    if not date.today()<=date.fromisoformat(plan["end_date"]) or date.fromisoformat(plan["start_date"])>date.today()+timedelta(days=15):continue
                    checked=datetime.fromisoformat(plan["checked_at"])
                    if datetime.now(UTC)-checked<timedelta(seconds=max(1800,settings.travel_refresh_interval_seconds)):continue
                    if not candidates or checked<candidates[0][0]:candidates=[(checked,cid,raw,plan)]
                except (ValueError,KeyError,TypeError):continue
        if not candidates:return
        _,cid,raw,plan=candidates[0]
        turn=TravelTurn({},plan)
        turn.tool("revalidate_itinerary",{})
        with SessionLocal() as db:
            row=db.scalar(select(Conversation).where(Conversation.id==cid).with_for_update())
            if row and row.itinerary==raw:
                row.itinerary=json.dumps(turn.plan,ensure_ascii=False)
                db.commit()
                logger.info("Refreshed one upcoming itinerary; admission evidence requires re-reading")
    finally:
        if lock.owned():lock.release()
