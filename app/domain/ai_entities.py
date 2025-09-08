# app/domain/ai_entities.py
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, List, Optional


class AIIntent(Enum):
    UNKNOWN = auto()
    SHOW_SCHEDULE = auto()
    BOOK_TRIAL = auto()
    RESCHEDULE = auto()
    CANCEL_ENROLLMENT = auto()
    PRICES = auto()
    BRANCHES = auto()
    TEACHERS = auto()
    EVENTS = auto()
    FAQ = auto()
    TALK_TO_MANAGER = auto()


@dataclass(frozen=True)
class AIEntity:
    name: str
    value: str


@dataclass(frozen=True)
class AIChatRequest:
    chat_id: int
    text: str
    language: Optional[str] = "uk"
    # Optional user context for better routing (extensible)
    profile: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AIAction:
    """Declarative action that Presentation maps to concrete UI / use-cases."""
    type: str
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AIChatDecision:
    intent: AIIntent
    entities: List[AIEntity]
    response_text: Optional[str]
    actions: List[AIAction] = field(default_factory=list)
