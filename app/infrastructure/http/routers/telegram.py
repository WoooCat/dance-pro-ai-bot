from fastapi import APIRouter, Request, Header
from fastapi.responses import JSONResponse
import logging

from app.infrastructure.config.settings import settings
from app.presentation.telegram.handlers import process_update
# Імпортуємо з аліасом, щоб виключити будь-які конфлікти назв
from app.infrastructure.telegram.client import set_webhook as tg_api_set_webhook

log = logging.getLogger(__name__)
router = APIRouter()


@router.post("/tg/webhook")
async def tg_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    if settings.tg_webhook_secret and x_telegram_bot_api_secret_token != settings.tg_webhook_secret:
        return JSONResponse({"ok": False, "error": "bad secret"}, status_code=401)
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "invalid json"}, status_code=400)

    await process_update(payload)
    return {"ok": True}


@router.post("/tg/set_webhook")
async def tg_set_webhook():
    """
    Встановлює webhook у Telegram.
    Використовує settings.tg_webhook_url або (fallback) public_base_url + '/tg/webhook'.
    """
    data = await tg_api_set_webhook(drop_pending_updates=True)
    return JSONResponse(content=data, status_code=200 if data.get("ok") else 400)
