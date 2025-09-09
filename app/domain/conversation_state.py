from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Optional
from datetime import datetime


@dataclass
class ConversationState:
    chat_id: int
    node_id: Optional[str] = None
    pending_question_hint: Optional[str] = None
    slots: Dict[str, str] = field(default_factory=dict)
    last_intent: Optional[str] = None
    interrupted: bool = False
    flow_version: Optional[str] = None
    updated_at: datetime = field(default_factory=datetime.utcnow)
