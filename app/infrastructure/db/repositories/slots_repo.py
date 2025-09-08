# app/infrastructure/db/repositories/slots_repo.py

from __future__ import annotations

import logging
from typing import Optional, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.session import AsyncSessionLocal
from app.infrastructure.db.models import ScheduleSlot

log = logging.getLogger(__name__)


def _as_int(x) -> int:
    try:
        return int(x or 0)
    except Exception:
        return 0


class SlotsRepo:
    """Класовий репозиторій слотів (збережено як ти хотів)."""

    def __init__(self, session_factory=AsyncSessionLocal):
        self._session_factory = session_factory

    # ---------- READ ----------

    async def list_slots(
            self,
            limit: int = 100,
            offset: int = 0,
            branch: Optional[str] = None,
            style: Optional[str] = None,
            level: Optional[str] = None,
    ) -> List[ScheduleSlot]:
        """
        Повертає слоти з опційними фільтрами branch/style/level,
        відсортовані за date/time, з пагінацією (limit/offset).
        """
        async with self._session_factory() as session:  # type: AsyncSession
            q = select(ScheduleSlot)
            if branch:
                q = q.where(ScheduleSlot.branch == branch)
            if style:
                q = q.where(ScheduleSlot.style == style)
            if level:
                q = q.where(ScheduleSlot.level == level)

            q = q.order_by(ScheduleSlot.date.asc(), ScheduleSlot.time.asc())

            if offset:
                q = q.offset(offset)
            if limit:
                q = q.limit(limit)

            res = await session.execute(q)
            return list(res.scalars())

    async def get_slots_map_by_ext_id(self) -> Dict[str, ScheduleSlot]:
        async with self._session_factory() as session:  # type: AsyncSession
            q = select(ScheduleSlot)
            res = await session.execute(q)
            rows = list(res.scalars())
            return {s.ext_id: s for s in rows}

    async def get_slot_by_ext_id(self, ext_id: str) -> Optional[ScheduleSlot]:
        if not ext_id:
            return None
        async with self._session_factory() as session:  # type: AsyncSession
            q = select(ScheduleSlot).where(ScheduleSlot.ext_id == ext_id)
            res = await session.execute(q)
            return res.scalar_one_or_none()

    async def find_move_targets(self, base_slot: ScheduleSlot, max_items: int = 20) -> List[ScheduleSlot]:
        """Підбір альтернатив для перенесення з такими ж style/level/branch, з вільними місцями."""
        async with self._session_factory() as session:  # type: AsyncSession
            q = (
                select(ScheduleSlot)
                    .where(ScheduleSlot.style == base_slot.style)
                    .where(ScheduleSlot.level == base_slot.level)
                    .where(ScheduleSlot.branch == base_slot.branch)
                    .where(ScheduleSlot.ext_id != base_slot.ext_id)  # щоб не повертати поточний
                    .order_by(ScheduleSlot.date.asc(), ScheduleSlot.time.asc())
            )
            res = await session.execute(q)
            rows = list(res.scalars())

        # фільтр за free (capacity - (booked + holds)), але толерантно до відсутніх полів
        out: List[ScheduleSlot] = []
        for s in rows:
            try:
                capacity = _as_int(getattr(s, "capacity", 0))
                booked = _as_int(getattr(s, "booked", 0))
                holds = _as_int(getattr(s, "holds", 0))
                free = capacity - (booked + holds)
                if free > 0:
                    out.append(s)
            except Exception:
                # якщо полів нема — не зрізаємо (краще показати, ніж приховати)
                out.append(s)
            if len(out) >= max_items:
                break
        return out

    # ---------- UPSERT (NEW) ----------

    async def upsert_slots(self, rows: List[dict]) -> int:
        """
        NEW: Масовий upsert слотів із Google Sheets.
        Очікувані ключі в rows:
          - ext_id, date, time, style, level, branch, capacity, booked, holds(опц.)
        Якщо 'holds' відсутній у вході — зберігаємо попереднє значення (не перетираємо на 0).
        Повертає кількість оброблених рядків.
        """
        if not rows:
            return 0

        processed = 0
        async with self._session_factory() as session:  # type: AsyncSession
            async with session.begin():
                ext_ids = [str(r.get("ext_id") or "").strip() for r in rows if r.get("ext_id")]
                existing_map: Dict[str, ScheduleSlot] = {}
                if ext_ids:
                    q = select(ScheduleSlot).where(ScheduleSlot.ext_id.in_(ext_ids))
                    existing_map = {s.ext_id: s for s in (await session.execute(q)).scalars().all()}

                for r in rows:
                    ext_id = str(r.get("ext_id") or "").strip()
                    if not ext_id:
                        continue

                    obj = existing_map.get(ext_id)
                    if obj is None:
                        # create
                        obj = ScheduleSlot(
                            ext_id=ext_id,
                            date=(r.get("date") or "").strip(),
                            time=(r.get("time") or "").strip(),
                            style=(r.get("style") or "").strip(),
                            level=(r.get("level") or "").strip(),
                            branch=(r.get("branch") or "").strip(),
                            capacity=_as_int(r.get("capacity")),
                            booked=_as_int(r.get("booked")),
                            holds=_as_int(r.get("holds")),  # якщо немає — _as_int(None) -> 0
                        )
                        session.add(obj)
                    else:
                        # update
                        obj.date = (r.get("date") or "").strip()
                        obj.time = (r.get("time") or "").strip()
                        obj.style = (r.get("style") or "").strip()
                        obj.level = (r.get("level") or "").strip()
                        obj.branch = (r.get("branch") or "").strip()
                        obj.capacity = _as_int(r.get("capacity"))
                        obj.booked = _as_int(r.get("booked"))
                        if "holds" in r:
                            obj.holds = _as_int(r.get("holds"))  # не перетираємо, якщо ключу немає

                    processed += 1

            # commit робить session.begin()

        log.info("slots.upsert_done", extra={"processed": processed})
        return processed


# ---------- Backward-compatible procedural API ----------

_default = SlotsRepo(session_factory=AsyncSessionLocal)


async def list_slots(
        limit: int = 100,
        offset: int = 0,
        branch: Optional[str] = None,
        style: Optional[str] = None,
        level: Optional[str] = None,
) -> List[ScheduleSlot]:
    return await _default.list_slots(limit, offset, branch, style, level)


async def get_slots_map_by_ext_id():
    return await _default.get_slots_map_by_ext_id()


async def get_slot_by_ext_id(ext_id: str):
    return await _default.get_slot_by_ext_id(ext_id)


async def find_move_targets(base_slot: ScheduleSlot, max_items: int = 20):
    return await _default.find_move_targets(base_slot, max_items)


async def upsert_slots(rows: List[dict]) -> int:
    """Процедурна обгортка, яку імпортує sheets_sync."""
    return await _default.upsert_slots(rows)
