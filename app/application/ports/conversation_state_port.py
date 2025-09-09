from __future__ import annotations
from abc import ABC, abstractmethod
from app.domain.conversation_state import ConversationState


class ConversationStatePort(ABC):

    @abstractmethod
    async def load(self, chat_id: int) -> ConversationState:
        ...

    @abstractmethod
    async def save(self, state: ConversationState) -> None:
        ...

    @abstractmethod
    async def clear(self, chat_id: int) -> None:
        ...
