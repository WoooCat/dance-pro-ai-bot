from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Optional, Tuple, Dict

from app.domain.script_entities import ScriptFlow, ScriptNode
from app.application.ports.script_port import ScriptPort


@dataclass(frozen=True)
class ScriptStepResult:
    reply_text: Optional[str]
    quick_replies: list[str]
    action_type: Optional[str]
    action_params: Dict[str, str]
    next_node_id: Optional[str]
    done: bool = False
    no_match: bool = False
    expected_hint: Optional[str] = None  # текст питання, на якому зупинились


class ScriptEngine:
    def __init__(self, script_port: ScriptPort):
        self._port = script_port

    async def start(self) -> Tuple[str, ScriptStepResult]:
        flow = await self._port.load_flow()
        node = flow.nodes[flow.start_node]
        res = self._eval_bot_node(node)
        return node.node_id, res

    async def step(self, current_node_id: str, user_text: Optional[str]) -> Tuple[str, ScriptStepResult]:
        flow = await self._port.load_flow()
        node = flow.nodes.get(current_node_id)
        if not node:
            n0 = flow.nodes[flow.start_node]
            return flow.start_node, self._eval_bot_node(n0)

        if node.type == "bot":
            res = self._eval_bot_node(node)
            return node.node_id, res

        if user_text is None:
            user_text = ""

        mt = (node.match_type or "any").lower()
        matched = False
        if mt == "any":
            matched = True
        elif mt == "regex":
            try:
                matched = bool(re.search(node.match_value or "", user_text, re.I))
            except re.error:
                matched = False
        elif mt == "one_of":
            opts = [s.strip().lower() for s in (node.match_value or "").split(",") if s.strip()]
            matched = user_text.strip().lower() in opts

        if not matched:
            return node.node_id, ScriptStepResult(
                reply_text=None, quick_replies=[], action_type=None, action_params={},
                next_node_id=node.node_id, done=False, no_match=True, expected_hint=(node.text_md or None)
            )

        next_id = node.next_on_match if node.next_on_match else node.next_id
        if not next_id:
            return node.node_id, ScriptStepResult(
                reply_text=None, quick_replies=[], action_type=None, action_params={}, next_node_id=None, done=True
            )

        return next_id, ScriptStepResult(
            reply_text=None, quick_replies=[], action_type=None, action_params={}, next_node_id=next_id, done=False
        )

    def _eval_bot_node(self, node: ScriptNode) -> ScriptStepResult:
        return ScriptStepResult(
            reply_text=node.text_md or None,
            quick_replies=node.quick_replies or [],
            action_type=node.action,
            action_params=node.params or {},
            next_node_id=node.next_id,
            done=False,
        )
