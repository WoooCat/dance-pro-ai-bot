from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Literal

NodeType = Literal["bot", "user_wait"]
MatchType = Literal["any", "regex", "one_of"]


@dataclass(frozen=True)
class ScriptNode:
    node_id: str
    type: NodeType
    text_md: str = ""
    quick_replies: List[str] = field(default_factory=list)
    match_type: MatchType = "any"
    match_value: str = ""
    next_id: Optional[str] = None
    next_on_match: Optional[str] = None
    action: Optional[str] = None
    params: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ScriptFlow:
    version: str
    nodes: Dict[str, ScriptNode]
    start_node: str
