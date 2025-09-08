import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.infrastructure.config.settings import settings
# from app.routers import health as r_health, telegram as r_tg, payments as r_pay, sendpulse as r_sp
from app.infrastructure.http.routers import health as r_health, telegram as r_tg, payments as r_pay, sendpulse as r_sp, ops as r_ops
from app.application.use_cases.scheduler import start_scheduler
from app.utils.logging import setup_logging
from app.infrastructure.db.session import engine
import asyncio
import anyio
from app.infrastructure.db.models import Base
from app.infrastructure.sheets.sheets_sync import sync_schedule_once


setup_logging()
log = logging.getLogger(__name__)

app = FastAPI(title="DanceBot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.cors_origins == "*" else [o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(r_health.router)
app.include_router(r_tg.router)
app.include_router(r_pay.router)
app.include_router(r_sp.router)
app.include_router(r_ops.router)


@app.get("/")
async def root():
    return {"service": "dancebot", "env": settings.app_env}


@app.on_event("startup")
async def on_startup():
    # (опційно) авто-створення таблиць без Alembic
    if str(getattr(settings, "auto_create_db", "true")).lower() in ("1", "true", "yes"):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    sched = start_scheduler()

    # CHANGED: захоплюємо loop з контексту startup (він гарантовано "running")
    loop = asyncio.get_running_loop()  # CHANGED

    # 1) одноразовий синк при старті
    asyncio.create_task(sync_schedule_once())

    # 2) періодичний синк кожні 5 хв
    def _kick():
        # Виконуємо корутину у головному event loop із треда планувальника
        anyio.from_thread.run(sync_schedule_once)
    # def _kick():
    #     asyncio.create_task(sync_schedule_once())
    sched.add_job(_kick, "interval", minutes=5, id="sheets_sync", replace_existing=True)

    log.info("startup_complete")

# @app.on_event("startup")
# async def on_startup():
#     start_scheduler()
#     log.info("startup_complete")
