# app/presentation/telegram/ai_text_handler.py
from __future__ import annotations
import logging

from app.infrastructure.config.settings import settings
from app.infrastructure.di.service_locator import get_ai_port, get_state_port, set_state_port
from app.infrastructure.ai.stub_ai_service import StubAIService
from app.infrastructure.db.repositories.conversation_state_repo import InMemoryConversationStateRepo

from app.domain.ai_entities import AIChatRequest, AIAction, AIIntent
from app.infrastructure.telegram.client import send_message

from app.infrastructure.scripts.xlsx_script_loader import XlsxScriptLoader
from app.presentation.telegram.script_runtime import ScriptRuntime

# контент/розклад
from app.presentation.content.ai_router import render_schedule
from app.data.studio_content import get_content

log = logging.getLogger(__name__)

# ScriptRuntime не чіпає DI в __init__, тому без гонок
_SCRIPT_RUNTIME = ScriptRuntime(
    XlsxScriptLoader(
        xlsx_path=settings.script_xlsx_path,
        sheet_candidates=settings.script_sheet_candidates,
        start_node="start",
        version="v1",
    )
)


async def handle_free_text(chat_id: int, text: str) -> None:
    # 1) Спроба пройти через сценарій
    try:
        handled = await _SCRIPT_RUNTIME.start_or_continue(chat_id, text)
        if handled:
            return
    except RuntimeError as e:
        # Якщо state_port ще не інітнувся — піднімемо InMemory і спробуємо ще раз
        if "ConversationStatePort is not set" in str(e) and get_state_port() is None:
            log.warning("state_port_missing_auto_set")
            set_state_port(InMemoryConversationStateRepo())
            try:
                handled = await _SCRIPT_RUNTIME.start_or_continue(chat_id, text)
                if handled:
                    return
            except Exception:
                log.exception("script_runtime_retry_failed", extra={"chat_id": chat_id})
        else:
            log.exception("script_runtime_failed", extra={"chat_id": chat_id})
    except Exception:
        log.exception("script_runtime_failed", extra={"chat_id": chat_id})

    # 2) Відхилення/вільний текст → AI (поки Stub)
    ai = get_ai_port() or StubAIService()
    decision = await ai.infer(AIChatRequest(chat_id=chat_id, text=text))
    log.info(
        "AI decision",
        extra={
            "chat_id": chat_id,
            "intent": decision.intent.name,
            "entities": {e.name: e.value for e in decision.entities},
            "actions": [a.type for a in decision.actions],
        },
    )

    if decision.response_text:
        await send_message(chat_id, decision.response_text)

    for action in decision.actions:
        await _dispatch_action(chat_id, action, decision.intent)

    # 3) Плавно повертаємось до сценарію, якщо він чекає валідну відповідь
    try:
        await _SCRIPT_RUNTIME.resume_if_pending(chat_id)
    except Exception:
        log.exception("script_resume_failed", extra={"chat_id": chat_id})


async def _dispatch_action(chat_id: int, action: AIAction, intent: AIIntent) -> None:
    """
    Мапимо AI-дії на реальні UC/хендлери.
    Мінімум залежностей, без дублювання бізнес-логіки.
    """
    t = action.type.upper()

    if t == "SHOW_SCHEDULE":
        # Поки без фільтрів (можна додати style/branch/level, зчитавши їх із state.slots)
        msg, rows = render_schedule()
        kb = {"inline_keyboard": [[{"text": r[0]["text"], "callback_data": r[0]["callback_data"]}] for r in rows]} if rows else None
        await send_message(chat_id, msg, reply_markup=kb)
        return

    if t == "START_TRIAL_FSM":
        # Використовуємо існуючу FSM із handlers — тригеримо так, ніби натиснули кнопку меню.
        try:
            from app.presentation.telegram.handlers import process_update as tg_process_update
            await tg_process_update({"message": {"chat": {"id": chat_id}, "text": "🎟 Запис на пробне"}})
        except Exception:
            log.exception("start_trial_fsm_failed", extra={ "chat_id": chat_id })
            await send_message(chat_id, "Не зміг запустити анкету зараз. Спробуй, будь ласка, через меню «🎟 Запис на пробне».")
        return

    if t == "SHOW_PRICES":
        c = get_content()
        await send_message(chat_id, c.get("prices_md", "Ціни ще уточнюються 🤝"), parse_mode="Markdown")
        return

    if t == "SHOW_BRANCHES":
        parts = []
        for b in get_content().get("branches", []):
            parts.append(f"• *{b['title']}* — {b['address']}")
        await send_message(chat_id, "📍 *Наші філії:*\n" + ("\n".join(parts) or "_інформація уточнюється_"), parse_mode="Markdown")
        return

    if t == "SHOW_TEACHERS":
        parts = []
        for tchr in get_content().get("teachers", []):
            parts.append(f"• *{tchr['name']}* — {', '.join(tchr.get('styles', []))}")
        await send_message(chat_id, "🧑‍🏫 *Викладачі:*\n" + ("\n".join(parts) or "_інформація уточнюється_"), parse_mode="Markdown")
        return

    if t == "SHOW_EVENTS":
        await send_message(chat_id, get_content().get("events_stub_md", "Події зʼявляться найближчим часом."), parse_mode="Markdown")
        return

    if t == "SHOW_MANAGER":
        await send_message(chat_id, "👤 Передаю розмову менеджеру… (handover)")
        return

    if t == "SHOW_ALTERNATIVES":
        await send_message(chat_id, "Шукаю альтернативи для перенесення за твоїми вподобаннями…")
        return

    if t == "CANCEL_PROMPT":
        await send_message(chat_id, "Підтвердь, будь ласка, скасування запису.")
        return

    if t == "SHOW_MAIN_MENU":
        await send_message(chat_id, "Головне меню доступне за кнопкою нижче.")
        return

    log.warning("Unknown AI action: %s", t, extra={"chat_id": chat_id})
