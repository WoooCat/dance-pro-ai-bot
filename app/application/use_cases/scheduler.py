
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import logging
import datetime

log = logging.getLogger(__name__)


def start_scheduler() -> AsyncIOScheduler:
    sched = AsyncIOScheduler()

    def heartbeat():
        log.info("scheduler_heartbeat", extra={"ts": datetime.datetime.utcnow().isoformat()})
    sched.add_job(heartbeat, "interval", seconds=30, id="heartbeat")
    sched.start()
    return sched
