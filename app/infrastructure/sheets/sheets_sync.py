import logging
from app.infrastructure.sheets.client import get_schedule_from_sheets
from app.infrastructure.db.repositories.slots_repo import upsert_slots
from app.infrastructure.config.settings import settings


log = logging.getLogger(__name__)


async def sync_schedule_once() -> int:
    rows = get_schedule_from_sheets(settings.google_application_credentials, settings.google_sheets_spreadsheet_id, settings.sheet_tab_schedule)
    if not rows:
        log.info("sheets_sync.no_rows")
        return 0
    rows = [r for r in rows if (r.get("ext_id") and (r.get("date") or r.get("time")))]
    return await upsert_slots(rows)
