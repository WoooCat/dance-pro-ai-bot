from __future__ import annotations
import logging
from typing import Optional

from app.application.use_cases.script_engine import ScriptEngine, ScriptStepResult
from app.application.ports.script_port import ScriptPort
from app.application.ports.conversation_state_port import ConversationStatePort
from app.infrastructure.telegram.client import send_message
from app.infrastructure.di.service_locator import get_state_port

log = logging.getLogger(__name__)

class ScriptRuntime:
    def __init__(self, port: ScriptPort):
        self._engine = ScriptEngine(port)
        self._state_port: Optional[ConversationStatePort] = None  # lazy DI

    def _state(self) -> ConversationStatePort:
        if self._state_port is None:
            sp = get_state_port()
            if sp is None:
                raise RuntimeError("ConversationStatePort is not set (DI not initialized).")
            self._state_port = sp
        return self._state_port

    async def start_or_continue(self, chat_id: int, user_text: Optional[str]) -> bool:
        """
        True => сценарій сам відповів; False => віддаємо на AI (а потім resume()).
        """
        st_port = self._state()
        st = await st_port.load(chat_id)

        # --- Перший запуск сценарію ---
        if not st.node_id:
            node_id, res = await self._engine.start()
            st.node_id = node_id
            await st_port.save(st)
            await self._apply_result(chat_id, res)

            # Автопрохід ТІЛЬКИ на старті — поки не дійдемо до user_wait
            while res.next_node_id and not res.no_match:
                node_id, res = await self._engine.step(res.next_node_id, None)
                st.node_id = node_id
                await st_port.save(st)
                await self._apply_result(chat_id, res)
            return True

        # --- Крок після відповіді користувача ---
        prev_id = st.node_id
        node_id, res = await self._engine.step(prev_id, user_text)
        st.node_id = node_id

        # 1) no_match → AI
        if res.no_match:
            st.pending_question_hint = res.expected_hint or "Давай продовжимо знайомство 🙂"
            st.interrupted = True
            await st_port.save(st)
            return False

        # 2) ЕХО-БОТ: лишились на тій самій ноді і engine повторив ботове повідомлення
        #    (інколи next_node_id == поточній ноді — самопосилання)
        is_echo = (
            node_id == prev_id
            and (bool(res.reply_text and res.reply_text.strip()) or bool(res.quick_replies))
            and (res.next_node_id in (None, "", prev_id))
        )
        if is_echo:
            st.pending_question_hint = res.expected_hint or "Обери, будь ласка: «📅 Розклад» або «🎟 Запис на пробне»."
            st.interrupted = True
            await st_port.save(st)
            return False  # → AI обробляє фразу «розклад/пробне»

        await st_port.save(st)

        # 3) Якщо це був перехід у bot-ноду без власного тексту — один follow-up крок
        if res.next_node_id and not res.reply_text:
            node_id, res = await self._engine.step(res.next_node_id, None)
            st.node_id = node_id
            await st_port.save(st)

        await self._apply_result(chat_id, res)
        # Більше не крокуємо далі — щоб уникати «стрибків».
        return True

    async def resume_if_pending(self, chat_id: int) -> None:
        st_port = self._state()
        st = await st_port.load(chat_id)
        if not st.interrupted or not st.node_id:
            return
        if st.pending_question_hint:
            await send_message(chat_id, f"👉 {st.pending_question_hint}")
        st.interrupted = False
        await st_port.save(st)

    async def _apply_result(self, chat_id: int, res: ScriptStepResult) -> None:
        if res.reply_text:
            kb = None
            if res.quick_replies:
                kb = {
                    "keyboard": [[{"text": t} for t in res.quick_replies]],
                    "resize_keyboard": True,
                    "one_time_keyboard": True,
                }
            await send_message(chat_id, res.reply_text, reply_markup=kb)

        if res.action_type:
            t = res.action_type.upper()
            if t == "START_TRIAL_FSM":
                await send_message(chat_id, "Запускаю анкету для запису на пробне. Вкажіть імʼя:")
            elif t == "SHOW_SCHEDULE":
                await send_message(chat_id, "Надсилаю розклад… Оберіть зручний слот у розділі 📅")
