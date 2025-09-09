from __future__ import annotations
from typing import Optional
from app.application.ports.ai_chat_port import AIChatPort
from app.application.ports.conversation_state_port import ConversationStatePort


_ai_port: Optional[AIChatPort] = None
_state_port: Optional[ConversationStatePort] = None


def set_ai_port(port: AIChatPort) -> None:
    global _ai_port
    _ai_port = port


def get_ai_port() -> Optional[AIChatPort]:
    return _ai_port


def set_state_port(port: ConversationStatePort) -> None:
    global _state_port
    _state_port = port


def get_state_port() -> Optional[ConversationStatePort]:
    return _state_port
