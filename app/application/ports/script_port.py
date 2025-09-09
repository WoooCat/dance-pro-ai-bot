from __future__ import annotations
from abc import ABC, abstractmethod
from app.domain.script_entities import ScriptFlow


class ScriptPort(ABC):
    @abstractmethod
    async def load_flow(self) -> ScriptFlow:
        raise NotImplementedError
