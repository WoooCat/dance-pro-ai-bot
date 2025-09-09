from __future__ import annotations
import logging
from typing import Dict, List, Optional

import pandas as pd

from app.application.ports.script_port import ScriptPort
from app.domain.script_entities import ScriptFlow, ScriptNode


log = logging.getLogger(__name__)

REQUIRED = [
    "node_id", "type", "text_md", "quick_replies_csv", "match_type",
    "match_value", "next_id", "next_on_match", "action", "params_json"
]


class XlsxScriptLoader(ScriptPort):
    """
    Читає сценарій із XLSX (Sheets export).
    Кандидати назв вкладок: ["script", "Скрипт", "скрипт", "Лист1"].
    Якщо потрібної шапки немає — включає дефолтний мінімальний сценарій (привітання → вік).
    """

    def __init__(
            self,
            xlsx_path: str,
            sheet_candidates: Optional[List[str]] = None,
            start_node: str = "start",
            version: str = "v1",
    ):
        self._xlsx_path = xlsx_path
        self._sheet_candidates = sheet_candidates or ["script", "Скрипт", "скрипт", "Лист1"]
        self._start_node = start_node
        self._version = version
        self._cache: Optional[ScriptFlow] = None

    async def load_flow(self) -> ScriptFlow:
        if self._cache:
            return self._cache

        try:
            xls = pd.ExcelFile(self._xlsx_path)
        except Exception as e:
            log.warning("script_xlsx_open_failed", extra={"path": self._xlsx_path, "err": str(e)})
            flow = self._default_flow()
            self._cache = flow
            return flow

        sheet_name = None
        for candidate in self._sheet_candidates:
            if candidate in xls.sheet_names:
                sheet_name = candidate
                break

        if not sheet_name:
            log.warning("script_sheet_not_found",
                        extra={"candidates": self._sheet_candidates, "sheets": xls.sheet_names})
            flow = self._default_flow()
            self._cache = flow
            return flow

        df = pd.read_excel(xls, sheet_name=sheet_name)
        cols_lower = [str(c).strip().lower() for c in df.columns]
        missing = [c for c in REQUIRED if c not in cols_lower]
        if missing:
            log.warning("script_sheet_missing_columns",
                        extra={"sheet": sheet_name, "missing": missing, "got": df.columns.tolist()})
            flow = self._default_flow()
            self._cache = flow
            return flow

        nodes: Dict[str, ScriptNode] = {}

        def get_row(row, name: str) -> str:
            if name in df.columns:
                return str(row.get(name, "")).strip()
            return str(row.get(name.lower(), "")).strip()

        for _, row in df.iterrows():
            node_id = get_row(row, "node_id")
            if not node_id:
                continue
            qrcsv = get_row(row, "quick_replies_csv")
            quick_replies = [x.strip() for x in qrcsv.split(",")] if qrcsv else []

            params_json = get_row(row, "params_json")
            params: Dict[str, str] = {}
            if params_json:
                try:
                    import json
                    raw = json.loads(params_json)
                    if isinstance(raw, dict):
                        params = {str(k): str(v) for k, v in raw.items()}
                except Exception:
                    log.warning("params_json_parse_failed", extra={"node_id": node_id})

            node = ScriptNode(
                node_id=node_id,
                type=(get_row(row, "type") or "bot").lower(),
                text_md=get_row(row, "text_md"),
                quick_replies=quick_replies,
                match_type=(get_row(row, "match_type") or "any").lower(),
                match_value=get_row(row, "match_value"),
                next_id=get_row(row, "next_id") or None,
                next_on_match=get_row(row, "next_on_match") or None,
                action=get_row(row, "action") or None,
                params=params,
            )
            nodes[node_id] = node

        flow = ScriptFlow(version=self._version, nodes=nodes, start_node=self._start_node)
        self._cache = flow
        log.info("script_flow_loaded", extra={"version": self._version, "nodes": len(nodes), "sheet": sheet_name})
        return flow

    def _default_flow(self) -> ScriptFlow:
        log.info("script_flow_default_used")
        nodes = {
            "start": ScriptNode(
                node_id="start",
                type="bot",
                text_md="Привіт! Я допоможу з розкладом і записом на пробне. Скажи, будь ласка, *скільки тобі років?*",
                quick_replies=[],
                next_id="ask_age",
            ),
            "ask_age": ScriptNode(
                node_id="ask_age",
                type="user_wait",
                text_md="Вкажи, будь ласка, вік *цифрами* (наприклад: 18).",
                match_type="regex",
                match_value=r"^\s*\d{1,2}\s*$",
                next_id="age_ok",
                next_on_match="age_ok",
            ),
            "age_ok": ScriptNode(
                node_id="age_ok",
                type="bot",
                text_md="Дякую! Хочеш побачити розклад чи записатися на пробне? 😊",
                quick_replies=["📅 Розклад", "🎟 Запис на пробне"],
                next_id=None,
            ),
        }
        return ScriptFlow(version=self._version, nodes=nodes, start_node="start")
