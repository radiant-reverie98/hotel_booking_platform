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
