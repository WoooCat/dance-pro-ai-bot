# app/infrastructure/ai/stub_ai_service.py
from __future__ import annotations
import logging
import re
from typing import List

from app.application.ports.ai_chat_port import AIChatPort
from app.domain.ai_entities import (
    AIChatRequest,
    AIChatDecision,
    AIIntent,
    AIEntity,
    AIAction,
)

log = logging.getLogger(__name__)


class StubAIService(AIChatPort):
    """
    Deterministic rule-based stub for AI replies.
    - Multi-lingual keywords (uk/ru) + styles.
    - Returns declarative actions Presentation can map to existing flows.
    """

    STYLES = ("bachata", "kizomba", "salsa", "high heels", "bachata sensual")
    LEVELS = ("open", "beginner", "intermediate", "advanced")
    BRANCHES = ("поділ", "podil", "золоті", "zoloti", "kyiv")

    RX_STYLE = re.compile(r"\b(bachata|kizomba|salsa|heels?)\b", re.I)
    RX_LEVEL = re.compile(r"\b(open|beginner|intermediate|advanced|початк|середн|просун)\w*\b", re.I)
    RX_BRANCH = re.compile(r"\b(поділ|podil|золоті|zoloti|київ|kyiv)\b", re.I)

    def _extract_entities(self, text: str) -> List[AIEntity]:
        ents: List[AIEntity] = []
        if (m := self.RX_STYLE.search(text)):
            ents.append(AIEntity("style", m.group(1).lower()))
        if (m := self.RX_LEVEL.search(text)):
            lvl = m.group(1).lower()
            norm = (
                "beginner" if "почат" in lvl else
                "intermediate" if "середн" in lvl else
                "advanced" if "просун" in lvl else
                lvl
            )
            ents.append(AIEntity("level", norm))
        if (m := self.RX_BRANCH.search(text)):
            b = m.group(1).lower()
            norm = "podil" if "поділ" in b or "podil" in b else ("zoloti" if "золот" in b else "kyiv")
            ents.append(AIEntity("branch", norm))
        return ents

    def _is_prices(self, text: str) -> bool:
        return bool(re.search(r"\b(ціни?|прайс|скільки коштує|стоімост|цена)\b", text, re.I))

    def _is_branches(self, text: str) -> bool:
        return bool(re.search(r"\b(адрес[аи]|філі(я|ї)|локаці(я|ї)|відділення)\b", text, re.I))

    def _is_teachers(self, text: str) -> bool:
        return bool(re.search(r"\b(тренер(и)?|викладач(і)?|педагог(и)?)\b", text, re.I))

    def _is_events(self, text: str) -> bool:
        return bool(re.search(r"\b(події|івенти|вечірк|party|івент)\b", text, re.I))

    def _is_reschedule(self, text: str) -> bool:
        return bool(re.search(r"\b(перенес(ти|ти)?|move|resched)\w*\b", text, re.I))

    def _is_cancel(self, text: str) -> bool:
        return bool(re.search(r"\b(скасув(ати)?|відмін(ити)?|cancel)\b", text, re.I))

    def _is_trial(self, text: str) -> bool:
        return bool(re.search(r"\b(пробн(е|ий)|trial|записатис[я|ь])\b", text, re.I))

    def _is_schedule(self, text: str) -> bool:
        return bool(re.search(r"\b(розклад|schedule|коли|сьогодні|завтра)\b", text, re.I))

    def _is_manager(self, text: str) -> bool:
        return bool(re.search(r"\b(менеджер|оператор|зв'?язок|контакт)\b", text, re.I))

    async def infer(self, request: AIChatRequest) -> AIChatDecision:
        txt = request.text.strip()
        ents = self._extract_entities(txt)

        # Intent classification (priority order)
        if self._is_reschedule(txt):
            return AIChatDecision(
                intent=AIIntent.RESCHEDULE,
                entities=ents,
                response_text="Хочеш перенести заняття. Ось доступні альтернативи за твоїми вподобаннями 👇",
                actions=[AIAction("SHOW_ALTERNATIVES", {e.name: e.value for e in ents})],
            )
        if self._is_cancel(txt):
            return AIChatDecision(
                intent=AIIntent.CANCEL_ENROLLMENT,
                entities=ents,
                response_text="Скасовуємо поточний запис. Підтвердити?",
                actions=[AIAction("CANCEL_PROMPT", {})],
            )
        if self._is_trial(txt):
            return AIChatDecision(
                intent=AIIntent.BOOK_TRIAL,
                entities=ents,
                response_text="Запишемо на пробне. Заповнимо коротку анкету?",
                actions=[AIAction("START_TRIAL_FSM", {e.name: e.value for e in ents})],
            )
        if self._is_schedule(txt):
            return AIChatDecision(
                intent=AIIntent.SHOW_SCHEDULE,
                entities=ents,
                response_text="Ось розклад за твоїми фільтрами 👇",
                actions=[AIAction("SHOW_SCHEDULE", {e.name: e.value for e in ents})],
            )
        if self._is_prices(txt):
            return AIChatDecision(
                intent=AIIntent.PRICES,
                entities=ents,
                response_text="Наші тарифи та умови оплати 👇",
                actions=[AIAction("SHOW_PRICES", {})],
            )
        if self._is_branches(txt):
            return AIChatDecision(
                intent=AIIntent.BRANCHES,
                entities=ents,
                response_text="Адреси та філії DancePro 👇",
                actions=[AIAction("SHOW_BRANCHES", {})],
            )
        if self._is_teachers(txt):
            return AIChatDecision(
                intent=AIIntent.TEACHERS,
                entities=ents,
                response_text="Наші викладачі 👇",
                actions=[AIAction("SHOW_TEACHERS", {})],
            )
        if self._is_events(txt):
            return AIChatDecision(
                intent=AIIntent.EVENTS,
                entities=ents,
                response_text="Найближчі події 👇",
                actions=[AIAction("SHOW_EVENTS", {})],
            )
        if self._is_manager(txt):
            return AIChatDecision(
                intent=AIIntent.TALK_TO_MANAGER,
                entities=ents,
                response_text="Передаю контакт менеджера, або можемо залишити заявку.",
                actions=[AIAction("SHOW_MANAGER", {})],
            )

        # Default fallback
        return AIChatDecision(
            intent=AIIntent.UNKNOWN,
            entities=ents,
            response_text=(
                "Можу: показати розклад, записати на пробне, допомогти з перенесенням/скасуванням, "
                "дати ціни, адреси, події, або з’єднати з менеджером. Що саме потрібно?"
            ),
            actions=[AIAction("SHOW_MAIN_MENU", {})],
        )
