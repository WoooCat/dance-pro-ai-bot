from __future__ import annotations
import asyncio
import logging
from typing import Dict
from datetime import datetime

from app.application.ports.conversation_state_port import ConversationStatePort
from app.domain.conversation_state import ConversationState


log = logging.getLogger(__name__)


class InMemoryConversationStateRepo(ConversationStatePort):
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._store: Dict[int, ConversationState] = {}

    async def load(self, chat_id: int) -> ConversationState:
        async with self._lock:
            st = self._store.get(chat_id)
            if not st:
                st = ConversationState(chat_id=chat_id)
                self._store[chat_id] = st
            return st

    async def save(self, state: ConversationState) -> None:
        state.updated_at = datetime.utcnow()
        async with self._lock:
            self._store[state.chat_id] = state

    async def clear(self, chat_id: int) -> None:
        async with self._lock:
            self._store.pop(chat_id, None)
