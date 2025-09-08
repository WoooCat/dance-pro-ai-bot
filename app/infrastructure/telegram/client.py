# app/infrastructure/telegram/client.py

from __future__ import annotations
import logging
from typing import Any, Dict, Optional, List
import httpx

from app.infrastructure.config.settings import settings


log = logging.getLogger(__name__)
BASE_URL = "https://api.telegram.org"


def _bot_url(method: str) -> str:
    if not settings.tg_bot_token:
        raise RuntimeError("TG_BOT_TOKEN is not set")
    return f"{BASE_URL}/bot{settings.tg_bot_token}/{method}"


class TelegramClient:
    """Клас-обгортка для Telegram Bot API."""

    def __init__(self, timeout: float = 10.0):
        self._timeout = timeout

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: Optional[dict] = None,
        parse_mode: Optional[str] = "Markdown",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"chat_id": chat_id, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.post(_bot_url("sendMessage"), json=payload)
            r.raise_for_status()
            return r.json()

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: str = "",
        show_alert: bool = False,
        cache_time: int = 0,
    ) -> Dict[str, Any]:
        payload = {
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": show_alert,
            "cache_time": cache_time,
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.post(_bot_url("answerCallbackQuery"), json=payload)
            r.raise_for_status()
            return r.json()

    async def set_webhook(
        self,
        url: Optional[str] = None,
        secret_token: Optional[str] = None,
        allowed_updates: Optional[List[str]] = None,
        drop_pending_updates: bool = False,
    ) -> Dict[str, Any]:
        """
        Налаштовує webhook. Якщо параметри не передані — бере з settings.
        fallback: якщо settings.tg_webhook_url відсутній, візьме
        f"{settings.public_base_url}/tg/webhook"
        """
        webhook_url = (
            url
            or getattr(settings, "tg_webhook_url", None)
            or (
                getattr(settings, "public_base_url", None)
                and f"{settings.public_base_url.rstrip('/')}/tg/webhook"
            )
        )
        if not webhook_url:
            return {"ok": False, "error": "tg_webhook_url or public_base_url is not set in settings"}

        payload: Dict[str, Any] = {"url": webhook_url}
        # секрет для перевірки заголовка
        secret = secret_token or getattr(settings, "tg_webhook_secret", None)
        if secret:
            payload["secret_token"] = secret

        payload["allowed_updates"] = allowed_updates or [
            "message",
            "callback_query",
            "chat_member",
            "my_chat_member",
        ]
        if drop_pending_updates:
            payload["drop_pending_updates"] = True

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                r = await client.post(_bot_url("setWebhook"), json=payload)
                # не піднімаємо виключення на 4xx/5xx — повертаємо тіло для дебагу
                try:
                    data = r.json()
                except Exception:
                    data = {"ok": False, "error": "non-json response from Telegram", "text": r.text}

                ok = bool(data.get("ok", False)) and r.status_code == 200
                log.info(
                    "tg.set_webhook",
                    extra={"ok": data.get("ok"), "status": r.status_code, "url": webhook_url},
                )
                if ok:
                    return data
                # зберемо більше контексту у помилці
                return {
                    "ok": False,
                    "status_code": r.status_code,
                    "error": data.get("description") or data.get("error") or "telegram error",
                    "response": data,
                }
            except httpx.HTTPError as e:
                return {"ok": False, "error": f"httpx error: {e!s}"}


# ---------- Backward-compatible wrappers ----------
# Залишаємо процедурні функції, щоб не ламати існуючі імпорти/виклики.

_default = TelegramClient()


async def send_message(
    chat_id: int,
    text: str,
    reply_markup: Optional[dict] = None,
    parse_mode: Optional[str] = "Markdown",
):
    return await _default.send_message(chat_id, text, reply_markup, parse_mode)


async def answer_callback_query(
    callback_query_id: str, text: str = "", show_alert: bool = False, cache_time: int = 0
):
    return await _default.answer_callback_query(callback_query_id, text, show_alert, cache_time)


async def set_webhook(
    url: Optional[str] = None,
    secret_token: Optional[str] = None,
    allowed_updates: Optional[List[str]] = None,
    drop_pending_updates: bool = False,
):
    """
    Процедурний враппер для роутера /tg/set_webhook
    """
    return await _default.set_webhook(
        url=url,
        secret_token=secret_token,
        allowed_updates=allowed_updates,
        drop_pending_updates=drop_pending_updates,
    )


# ---------- Keyboards helpers ----------
# ikb_my_lessons та ikb_move_targets — утиліти формування inline-клавіатур,
# які використовуються у handlers.py

def ikb_my_lessons(items: List[dict]) -> dict:
    """
    items: [{"id": int, "ext_id": str, "dt": str, "title": str}, ...]
    Повертає inline клавіатуру:
    - рядок із підписом слоту (disabled-like, без callback)
    - рядок з кнопками "Скасувати" / "Перенести"
    """
    rows: List[List[dict]] = []
    for it in items:
        label = f"{it.get('dt','—')} • {it.get('title', it.get('ext_id',''))}".strip()
        rows.append([{"text": label, "callback_data": "noop"}])  # label
        rows.append(
            [
                {"text": "❌ Скасувати", "callback_data": f"cancel:{it['id']}"},
                {"text": "↪️ Перенести", "callback_data": f"move:{it['id']}"},
            ]
        )
    if not rows:
        rows = [[{"text": "Немає активних записів", "callback_data": "noop"}]]
    rows.append([{"text": "⬅️ Назад", "callback_data": "back:my_lessons"}])
    return {"inline_keyboard": rows}


def ikb_move_targets(enrollment_id: int, options: List[dict]) -> dict:
    """
    options: [{"ext_id": str, "dt": str, "title": str}, ...]
    Кожна опція — кнопка з callback "move_to:<enrollment_id>:<ext_id>"
    """
    rows: List[List[dict]] = []
    for op in options:
        text = f"{op.get('dt','—')} • {op.get('title', op.get('ext_id',''))}".strip()
        rows.append(
            [
                {
                    "text": text,
                    "callback_data": f"move_to:{enrollment_id}:{op['ext_id']}",
                }
            ]
        )
    rows.append([{"text": "⬅️ Назад", "callback_data": "back:my_lessons"}])
    return {"inline_keyboard": rows}
