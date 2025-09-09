from __future__ import annotations
import logging

from app.infrastructure.di.service_locator import get_ai_port
from app.infrastructure.ai.stub_ai_service import StubAIService  # fallback if DI not wired yet
from app.domain.ai_entities import AIChatRequest, AIAction, AIIntent
from app.infrastructure.telegram.client import send_message


log = logging.getLogger(__name__)


async def handle_free_text(chat_id: int, text: str) -> None:
    """
    Entry point for free-text messages:
    - resolves AIChatPort via DI (or Stub fallback)
    - maps declarative actions to existing flows (kept minimal here)
    """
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


async def _dispatch_action(chat_id: int, action: AIAction, intent: AIIntent) -> None:
    t = action.type.upper()

    if t == "SHOW_SCHEDULE":
        # TODO: дерни твій render_schedule та надішли результат (коли готовий)
        await send_message(chat_id, "Надсилаю релевантні варіанти з розкладу (застосовано фільтри).")
        return

    if t == "START_TRIAL_FSM":
        await send_message(chat_id, "Запускаю анкету для запису на пробне. (Старт FSM — інтегруємо в наступному кроці)")
        return

    if t == "SHOW_ALTERNATIVES":
        await send_message(chat_id, "Шукаю альтернативи для перенесення за твоїми вподобаннями…")
        return

    if t == "CANCEL_PROMPT":
        await send_message(chat_id, "Підтвердь, будь ласка, скасування запису.")
        return

    if t == "SHOW_PRICES":
        await send_message(chat_id, "🧾 Тарифи: разове, абонементи, умови оплати…")
        return

    if t == "SHOW_BRANCHES":
        await send_message(chat_id, "📍 Наші адреси/філії: Поділ, Золоті ворота…")
        return

    if t == "SHOW_TEACHERS":
        await send_message(chat_id, "🧑‍🏫 Наші викладачі та напрямки…")
        return

    if t == "SHOW_EVENTS":
        await send_message(chat_id, "🎉 Найближчі події та вечірки…")
        return

    if t == "SHOW_MANAGER":
        await send_message(chat_id, "👤 Контакт менеджера: @dancepro_manager")
        return

    if t == "SHOW_MAIN_MENU":
        await send_message(chat_id, "Головне меню доступне за кнопкою нижче.")
        return

    log.warning("Unknown AI action: %s", t, extra={"chat_id": chat_id})
