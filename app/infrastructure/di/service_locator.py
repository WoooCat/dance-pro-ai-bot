# app/infrastructure/di/service_locator.py
from __future__ import annotations
from typing import Optional
from app.application.ports.ai_chat_port import AIChatPort

_ai_port: Optional[AIChatPort] = None

def set_ai_port(port: AIChatPort) -> None:
    """Register a concrete implementation of AIChatPort (Stub or real)."""
    global _ai_port
    _ai_port = port

def get_ai_port() -> Optional[AIChatPort]:
    """Resolve the AIChatPort for Presentation layer."""
    return _ai_port
