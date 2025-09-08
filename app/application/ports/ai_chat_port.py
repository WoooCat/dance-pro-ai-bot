# app/application/ports/ai_chat_port.py
from __future__ import annotations
from abc import ABC, abstractmethod
from app.domain.ai_entities import AIChatRequest, AIChatDecision


class AIChatPort(ABC):
    """Application-level port. Implementations live in Infrastructure."""

    @abstractmethod
    async def infer(self, request: AIChatRequest) -> AIChatDecision:
        """Turn free text into an intent + entities + declarative actions."""
        raise NotImplementedError
