from __future__ import annotations
from abc import ABC, abstractmethod
from app.domain.ai_entities import AIChatRequest, AIChatDecision


class AIChatPort(ABC):

    @abstractmethod
    async def infer(self, request: AIChatRequest) -> AIChatDecision:
        raise NotImplementedError
