# app/infrastructure/sheets/client.py

import time
import logging
from typing import List, Dict, Optional

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.oauth2 import service_account

log = logging.getLogger(__name__)

# In-memory cache для таби schedule
_CACHE: Dict[str, Dict[str, object]] = {}
_TTL_SECONDS = 60


def _cache_key(spreadsheet_id: str, sheet_tab: str) -> str:
    return f"{spreadsheet_id}:{sheet_tab}"


def _get_cached(spreadsheet_id: str, sheet_tab: str):
    key = _cache_key(spreadsheet_id, sheet_tab)
    item = _CACHE.get(key)
    if not item:
        return None
    if time.time() - item["ts"] > _TTL_SECONDS:
        _CACHE.pop(key, None)
        return None
    return item["data"]


def _set_cached(spreadsheet_id: str, sheet_tab: str, data):
    _CACHE[_cache_key(spreadsheet_id, sheet_tab)] = {"ts": time.time(), "data": data}


def _strip_outer_quotes(s: str) -> str:
    s = s.strip()
    if (s.startswith("'") and s.endswith("'")) or (s.startswith('"') and s.endswith('"')):
        return s[1:-1]
    return s


def _normalize_title(s: str) -> str:
    """Нормалізація для пошуку вкладки: зняти лапки/пробіли, tolower."""
    return _strip_outer_quotes(s or "").strip().lower()


def _quote_for_a1(title: str) -> str:
    """Екранування назви аркуша для A1-нотації (одинарні лапки + escape одинарних усередині)."""
    return "'" + (title or "").replace("'", "''") + "'"


def _a1_range_exact_title(exact_title: str, cols: Optional[str]) -> str:
    """Формує A1 з УЖЕ точним заголовком аркуша."""
    if cols:
        return f"{_quote_for_a1(exact_title)}!{cols}"
    return _quote_for_a1(exact_title)


class SheetsClient:
    """Клас-обгортка над Google Sheets API."""

    def __init__(
        self,
        credentials_path: str,
        spreadsheet_id: str,
        schedule_tab: str = "schedule",
        enrollments_tab: str = "enrollments",
        leads_tab: str = "leads",
    ):
        self.credentials_path = credentials_path
        self.spreadsheet_id = spreadsheet_id
        self.schedule_tab = schedule_tab
        self.enrollments_tab = enrollments_tab
        self.leads_tab = leads_tab
        self._svc = None
        self._sheets_meta_titles: Optional[List[str]] = None  # кеш заголовків аркушів

    def _service(self):
        if self._svc:
            return self._svc
        creds = service_account.Credentials.from_service_account_file(
            self.credentials_path,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        self._svc = build("sheets", "v4", credentials=creds).spreadsheets()
        return self._svc

    # ---------- Sheets metadata ----------
    def _list_sheet_titles(self) -> List[str]:
        if self._sheets_meta_titles is not None:
            return self._sheets_meta_titles
        svc = self._service()
        meta = svc.get(spreadsheetId=self.spreadsheet_id, fields="sheets.properties.title").execute()
        titles = [sh["properties"]["title"] for sh in meta.get("sheets", []) if "properties" in sh and "title" in sh["properties"]]
        self._sheets_meta_titles = titles
        return titles

    def _resolve_or_create_sheet(self, desired_title: str) -> str:
        """
        Повертає точний title існуючого аркуша, що відповідає desired_title (незалежно від регістру/лапок),
        або створює новий аркуш із таким заголовком (у ТОЧНІЙ формі desired_title без зовнішніх лапок).
        """
        titles = self._list_sheet_titles()
        desired_norm = _normalize_title(desired_title)
        for t in titles:
            if _normalize_title(t) == desired_norm:
                return t  # точний вже існуючий

        # не знайшли — створюємо
        new_title = _strip_outer_quotes(desired_title).strip() or "leads"
        try:
            self._service().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={"requests": [{"addSheet": {"properties": {"title": new_title}}}]},
            ).execute()
            # оновити кеш назв
            self._sheets_meta_titles = None
            _ = self._list_sheet_titles()
            log.info("sheets.addSheet_created", extra={"title": new_title})
        except HttpError as e:
            # якщо одночасно хтось створив/перейменував — перечитаємо тайтли і спробуємо знайти знов
            log.warning("sheets.addSheet_failed", extra={"title": new_title, "error": str(e)})
            self._sheets_meta_titles = None

        # вдруге пробуємо знайти
        titles = self._list_sheet_titles()
        for t in titles:
            if _normalize_title(t) == _normalize_title(new_title):
                # якщо створили тільки-но — додамо хедер
                try:
                    header = [
                        ["ts", "name", "age", "style", "branch", "teacher", "slot_ext_id", "phone", "chat_id"]
                    ]
                    self._service().values().update(
                        spreadsheetId=self.spreadsheet_id,
                        range=_a1_range_exact_title(t, "A1:I1"),
                        valueInputOption="RAW",
                        body={"values": header, "majorDimension": "ROWS"},
                    ).execute()
                except HttpError as e:
                    # якщо вже був хедер — ок
                    log.info("sheets.header_write", extra={"title": t, "error": str(e)})
                return t

        # якщо все одно не знайшли — віддамо initial desired як є (дати шанс append-падінгу з явним error)
        return new_title

    # ---------- Cache ----------
    def invalidate_cache(self):
        prefix = f"{self.spreadsheet_id}:"
        for k in list(_CACHE.keys()):
            if k.startswith(prefix):
                _CACHE.pop(k, None)

    # ---------- Read schedule ----------
    def get_schedule(self) -> List[Dict]:
        cached = _get_cached(self.spreadsheet_id, self.schedule_tab)
        if cached is not None:
            return cached
        svc = self._service()
        # schedule читаємо по A:Z — спрацьовувало і раніше
        rng = _a1_range_exact_title(self._resolve_or_create_sheet(self.schedule_tab), "A:Z")
        values = (
            svc.values()
            .get(spreadsheetId=self.spreadsheet_id, range=rng)
            .execute()
            .get("values", [])
        )
        if not values:
            return []
        header = [h.strip() for h in values[0]]
        rows = [{header[i]: (row[i] if i < len(row) else "") for i in range(len(header))} for row in values[1:]]
        _set_cached(self.spreadsheet_id, self.schedule_tab, rows)
        return rows

    # ---------- Read enrollments ----------
    def read_enrollments(self) -> List[Dict]:
        svc = self._service()
        rng = _a1_range_exact_title(self._resolve_or_create_sheet(self.enrollments_tab), "A:Z")
        values = (
            svc.values()
            .get(spreadsheetId=self.spreadsheet_id, range=rng)
            .execute()
            .get("values", [])
        )
        if not values:
            return []
        header = [h.strip() for h in values[0]]
        return [{header[i]: (row[i] if i < len(row) else "") for i in range(len(header))} for row in values[1:]]

    # ---------- Holds / Append enrollment ----------
    def try_place_hold(self, ext_id: str, chat_id: int, note: str = "") -> bool:
        svc = self._service()
        body = {
            "values": [
                [time.strftime("%Y-%m-%dT%H:%M:%S"), str(chat_id), ext_id, "pending", note or ""]
            ]  # ts, chat_id, ext_id, status, note
        }
        rng = _a1_range_exact_title(self._resolve_or_create_sheet(self.enrollments_tab), "A:E")
        svc.values().append(
            spreadsheetId=self.spreadsheet_id,
            range=rng,
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body=body,
        ).execute()
        self.invalidate_cache()
        return True

    def release_hold(self, ext_id: str, chat_id: int) -> bool:
        log.info("sheets.release_hold", extra={"ext_id": ext_id, "chat_id": chat_id})
        self.invalidate_cache()
        return True

    def confirm_hold(self, ext_id: str, chat_id: int) -> bool:
        log.info("sheets.confirm_hold", extra={"ext_id": ext_id, "chat_id": chat_id})
        self.invalidate_cache()
        return True

    # ---------- Leads ----------
    def append_lead(self, data: Dict) -> None:
        """
        Додає лід у табу leads (схема: ts, name, age, style, branch, teacher, slot_ext_id, phone, chat_id)

        Алгоритм:
          1) знаходимо або створюємо аркуш (точний title),
          2) пробуємо append з кількома безпечними діапазонами (quoted/unquoted, A:I / просто аркуш).
        """
        svc = self._service()
        exact_title = self._resolve_or_create_sheet(self.leads_tab)

        vals = [
            time.strftime("%Y-%m-%dT%H:%M:%S"),
            str(data.get("name", "")),
            str(data.get("age", "")),
            str(data.get("style", "")),
            str(data.get("branch", "")),
            str(data.get("teacher", "")),
            str(data.get("slot_ext_id", "")),
            str(data.get("phone", "")),
            str(data.get("chat_id", "")),
        ]
        body = {"values": [vals], "majorDimension": "ROWS"}

        candidates = [
            _a1_range_exact_title(exact_title, "A:I"),
            _a1_range_exact_title(exact_title, "A1:I1"),
            exact_title,  # без лапок і без колонок — як крайній варіант
        ]

        last_err: Optional[Exception] = None
        for rng in candidates:
            try:
                svc.values().append(
                    spreadsheetId=self.spreadsheet_id,
                    range=rng,
                    valueInputOption="RAW",
                    insertDataOption="INSERT_ROWS",
                    body=body,
                ).execute()
                return
            except HttpError as e:
                last_err = e
                log.error("sheets.append_lead_failed", extra={"range": rng, "error": str(e)})

        # якщо всі варіанти не злетіли — піднімаємо останню помилку
        if last_err:
            raise last_err


# ---------- Procedural (backward-compatible) wrappers ----------
def _default_client():
    from app.infrastructure.config.settings import settings
    return SheetsClient(
        credentials_path=settings.google_application_credentials,
        spreadsheet_id=settings.google_sheets_spreadsheet_id,
        schedule_tab=settings.sheet_tab_schedule,
        enrollments_tab=settings.sheet_tab_enrollments,
        leads_tab=getattr(settings, "sheet_tab_leads", "leads"),
    )


def get_schedule_from_sheets(*_args, **_kwargs):
    return _default_client().get_schedule()


def try_place_hold(*args, **kwargs):
    """
    Сумісний із поточним викликом у handlers.py:
    try_place_hold(credentials_path, spreadsheet_id, sheet_tab_schedule, sheet_tab_enrollments, ext_id, chat_id)
    або спрощений варіант із settings.
    Додатково дублюємо створення pending у БД для "Мої заняття".
    """
    if len(args) >= 6:
        _credentials_path, _spreadsheet_id, _schedule_tab, _enroll_tab, ext_id, chat_id = args[:6]
        client = SheetsClient(_credentials_path, _spreadsheet_id, _schedule_tab, _enroll_tab)
        ok = client.try_place_hold(ext_id, chat_id, kwargs.get("note", ""))
    else:
        client = _default_client()
        ok = client.try_place_hold(kwargs.get("ext_id") or args[0], kwargs.get("chat_id") or args[1], kwargs.get("note", ""))

    if ok:
        try:
            from app.infrastructure.db.repositories.enrollments_repo import EnrollmentsRepo
            import asyncio
            repo = EnrollmentsRepo()

            async def _persist():
                await repo.create_pending(
                    chat_id=chat_id if len(args) >= 6 else (kwargs.get("chat_id") or args[1]),
                    slot_ext_id=ext_id if len(args) >= 6 else (kwargs.get("ext_id") or args[0]),
                    note=kwargs.get("note", ""),
                )

            try:
                loop = asyncio.get_running_loop()
                loop.create_task(_persist())
            except RuntimeError:
                asyncio.run(_persist())
        except Exception:
            log.exception("db_persist_pending_failed")
    return ok


def release_hold(*args, **kwargs):
    if len(args) >= 4:
        _credentials_path, _spreadsheet_id, _schedule_tab, ext_id = args[:4]
        client = SheetsClient(_credentials_path, _spreadsheet_id, _schedule_tab)
        return client.release_hold(ext_id, kwargs.get("chat_id") or 0)
    client = _default_client()
    return client.release_hold(kwargs.get("ext_id") or args[0], kwargs.get("chat_id") or 0)


def confirm_hold(*args, **kwargs):
    if len(args) >= 4:
        _credentials_path, _spreadsheet_id, _schedule_tab, ext_id = args[:4]
        client = SheetsClient(_credentials_path, _spreadsheet_id, _schedule_tab)
        return client.confirm_hold(ext_id, kwargs.get("chat_id") or 0)
    client = _default_client()
    return client.confirm_hold(kwargs.get("ext_id") or args[0], kwargs.get("chat_id") or 0)


def read_enrollments():
    return _default_client().read_enrollments()


# NEW: сумісна функція для виклику з handlers.py
def append_lead_to_sheets(credentials_path: str, spreadsheet_id: str, leads_tab: str, data: Dict) -> None:
    client = SheetsClient(credentials_path, spreadsheet_id, leads_tab=leads_tab)
    client.append_lead(data)
