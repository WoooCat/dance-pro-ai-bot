import logging
import anyio
from typing import Any, Dict, List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.utils.logging import setup_logging
from app.infrastructure.config.settings import settings

from app.infrastructure.http.routers import (
    health as r_health,
    telegram as r_tg,
    payments as r_pay,
    sendpulse as r_sp,
    ops as r_ops,
)

# ---- БД / моделі ----
from app.infrastructure.db.session import engine  # AsyncEngine
from app.infrastructure.db.models import Base
from sqlalchemy.ext.asyncio import AsyncEngine

# ---- Планувальник та синк із Sheets ----
from app.application.use_cases.scheduler import start_scheduler
from app.infrastructure.sheets.sheets_sync import sync_schedule_once

# ---- DI: AI + state ----
from app.infrastructure.ai.stub_ai_service import StubAIService
from app.infrastructure.db.repositories.conversation_state_repo import InMemoryConversationStateRepo
from app.infrastructure.di.service_locator import set_ai_port, set_state_port


# ---------- Логування ----------
setup_logging()
log = logging.getLogger(__name__)

# ---------- FastAPI ----------
app = FastAPI(title="DancePro Assistant", version="1.0.0")

# ---------- CORS ----------
origins: List[str] = getattr(settings, "cors_origins", []) or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Маршрути ----------
app.include_router(r_health.router)
app.include_router(r_tg.router)
app.include_router(r_pay.router)
app.include_router(r_sp.router)
app.include_router(r_ops.router)


def _log_routes() -> None:
    for r in app.routes:
        methods = getattr(r, "methods", None) or []
        path = getattr(r, "path", "")
        if methods:
            log.info("route\t%s\t%s", ",".join(sorted(methods)), path)


# ---------- Startup ----------
@app.on_event("startup")
async def on_startup() -> None:
    """
    - Створити таблиці на AsyncEngine (run_sync)
    - DI: AI=Stub, ConversationState=InMemory
    - Початковий синк розкладу з Sheets
    - Старт планувальника + періодичний синк
    """
    # 1) БД: create_all для AsyncEngine
    try:
        assert isinstance(engine, AsyncEngine)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        log.info("db_tables_created")
    except Exception:
        log.exception("db_tables_create_failed")

    # 2) DI
    set_ai_port(StubAIService())
    set_state_port(InMemoryConversationStateRepo())
    log.info("DI set: AI=StubAIService, ConversationState=InMemory")

    # 3) Перший синк розкладу
    try:
        await sync_schedule_once()
        log.info("sheets_sync_initial_ok")
    except Exception:
        log.exception("sheets_sync_initial_failed")

    # 4) Планувальник + періодичний синк кожні 5 хв
    try:
        sched = start_scheduler()

        def _kick():
            anyio.from_thread.run(sync_schedule_once)

        sched.add_job(
            _kick,
            "interval",
            minutes=5,
            id="sheets_sync",
            replace_existing=True,
        )
        log.info("scheduler_started")
    except Exception:
        log.exception("scheduler_start_failed")

    _log_routes()
    log.info("startup_complete")


# ---------- Health ----------
@app.get("/healthz")
async def healthz() -> Dict[str, Any]:
    return {"ok": True, "service": "dancepro-assistant"}


# ---------- Local run ----------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
