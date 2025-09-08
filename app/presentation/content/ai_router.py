# app/presentation/content/ai_router.py

import logging
from typing import Tuple, List, Optional, Dict, Set  # CHANGED
from app.infrastructure.config.settings import settings
from app.infrastructure.sheets.client import get_schedule_from_sheets

log = logging.getLogger(__name__)


def _safe_str(v) -> str:
    """# NEW: безпечне перетворення у str для порівнянь/виводу."""
    try:
        return (v or "").strip()
    except Exception:
        return ""


# NEW: фасети для фільтрів у розкладі
def list_schedule_facets(
    credentials_path: str,
    spreadsheet_id: str,
    schedule_tab: str,
) -> Dict[str, Set[str]]:
    """
    Повертає множини унікальних значень:
      {
        "style": { ... },
        "branch": { ... },
        "level": { ... },
      }
    """
    facets: Dict[str, Set[str]] = {"style": set(), "branch": set(), "level": set()}
    try:
        raw = get_schedule_from_sheets(credentials_path, spreadsheet_id, schedule_tab)
        for r in raw:
            style = _safe_str(r.get("style"))
            branch = _safe_str(r.get("branch"))
            level = _safe_str(r.get("level"))
            if style:
                facets["style"].add(style)
            if branch:
                facets["branch"].add(branch)
            if level:
                facets["level"].add(level)
    except Exception:
        log.exception("list_schedule_facets.sheets_error")

    return facets


def render_schedule(
    branch: Optional[str] = None,
    style: Optional[str] = None,
    level: Optional[str] = None,
    capacity_limit: int = 10,
) -> Tuple[str, List[list]]:
    """Знімаємо розклад із Sheets з фільтрами. Вільні місця = capacity - (booked + holds[опц])."""
    try:
        raw = get_schedule_from_sheets(
            settings.google_application_credentials,
            settings.google_sheets_spreadsheet_id,
            settings.sheet_tab_schedule,
        )
        items = []
        for r in raw:
            if branch and _safe_str(r.get("branch")) != branch:
                continue
            if style and _safe_str(r.get("style")).lower() != style.lower():
                continue
            if level and _safe_str(r.get("level")).lower() != level.lower():
                continue

            # оборона на числах
            try:
                cap = int(r.get("capacity", 0) or 0)
            except Exception:
                cap = 0
            try:
                booked = int(r.get("booked", 0) or 0)
            except Exception:
                booked = 0
            try:
                holds = int(r.get("holds", 0) or 0)
            except Exception:
                holds = 0

            free = max(0, cap - (booked + holds))

            dt = f"{_safe_str(r.get('date'))} {_safe_str(r.get('time'))}".strip()
            lvl = _safe_str(r.get("level"))
            title = f"{_safe_str(r.get('style'))}{(' (' + lvl + ')') if lvl else ''}".strip()
            ext_id = _safe_str(r.get("ext_id")) or dt or title

            items.append({"id": ext_id, "dt": dt, "title": title, "free": free})

        items = items[:capacity_limit]
        if not items:
            return ("Поки що розклад порожній або немає доступу до Sheets.", [])

        msg_lines = ["Найближчі заняття:"] + [
            f"• {i['dt']} — {i['title']} • вільно: {i['free']}" for i in items
        ]
        rows: List[list] = []
        for i in items:
            if i["free"] > 0:
                rows.append(
                    [{"text": f"{i['dt']} • {i['title']}", "callback_data": f"enroll:{i['id']}"}]
                )
            else:
                rows.append(
                    [
                        {
                            "text": f"{i['dt']} • {i['title']} (очікування)",
                            "callback_data": f"wait:{i['id']}",
                        }
                    ]
                )
        return ("\n".join(msg_lines), rows)
    except Exception:
        log.exception("render_schedule.sheets_error")
        return ("Сталася помилка при завантаженні розкладу з Sheets.", [])
