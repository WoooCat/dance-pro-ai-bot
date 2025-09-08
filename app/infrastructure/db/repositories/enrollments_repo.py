import logging
from typing import Optional, List
from sqlalchemy import select

# CHANGED: imports to DDD layout
from app.infrastructure.db.session import AsyncSessionLocal  # session factory
from app.infrastructure.db.models import EnrollmentStatus, Enrollment

log = logging.getLogger(__name__)


class EnrollmentsRepo:
    """# NEW: Class-based repository with DI for session factory."""

    def __init__(self, session_factory=AsyncSessionLocal):
        self._session_factory = session_factory

    @staticmethod
    def _normalize_chat_id(chat_id: int | str) -> int:
        try:
            return int(chat_id)
        except Exception:
            log.warning("enrollments.bad_chat_id", extra={"chat_id": chat_id})
            return int(str(chat_id).strip())

    async def create_pending(self, chat_id: int | str, slot_ext_id: str, note: str = "") -> int:
        chat_id_int = self._normalize_chat_id(chat_id)
        async with self._session_factory() as session:
            obj = Enrollment(
                chat_id=chat_id_int,
                slot_ext_id=slot_ext_id,
                status=EnrollmentStatus.PENDING,
                note=note or "",
            )
            session.add(obj)
            await session.commit()
            await session.refresh(obj)
            log.info("enrollments.pending_created", extra={"id": obj.id, "slot": slot_ext_id, "chat": chat_id_int})
            return obj.id

    async def get_enrollment(self, enrollment_id: int) -> Optional[Enrollment]:
        async with self._session_factory() as session:
            return await session.get(Enrollment, enrollment_id)

    async def set_status(self, enrollment_id: int, status: EnrollmentStatus) -> bool:
        async with self._session_factory() as session:
            obj = await session.get(Enrollment, enrollment_id)
            if not obj:
                return False
            obj.status = status
            await session.commit()
            log.info("enrollments.status_changed", extra={"id": enrollment_id, "status": status.value})
            return True

    async def list_enrollments(self, status: Optional[str] = None, limit: int = 50) -> List[Enrollment]:
        async with self._session_factory() as session:
            q = select(Enrollment).order_by(Enrollment.created_at.desc()).limit(limit)
            if status:
                try:
                    enum_status = EnrollmentStatus(status)
                    q = q.where(Enrollment.status == enum_status)
                except ValueError:
                    return []
            res = await session.execute(q)
            return list(res.scalars())

    async def list_by_chat(self, chat_id: int | str, include_canceled: bool = False, limit: int = 100,
                           only_active: bool = True) -> List[Enrollment]:
        chat_id_int = self._normalize_chat_id(chat_id)
        async with self._session_factory() as session:
            q = (
                select(Enrollment)
                    .where(Enrollment.chat_id == chat_id_int)
                    .order_by(Enrollment.created_at.desc())
                    .limit(limit)
            )
            if only_active:
                q = q.where(Enrollment.status.in_([EnrollmentStatus.PENDING, EnrollmentStatus.CONFIRMED]))
            elif not include_canceled:
                q = q.where(Enrollment.status != EnrollmentStatus.CANCELED)
            res = await session.execute(q)
            return list(res.scalars())

    async def cancel_enrollment(self, enrollment_id: int, by_chat_id: Optional[int | str] = None) -> Optional[str]:
        async with self._session_factory() as session:
            obj = await session.get(Enrollment, enrollment_id)
            if not obj:
                return None
            if by_chat_id is not None and obj.chat_id != self._normalize_chat_id(by_chat_id):
                return None
            if obj.status == EnrollmentStatus.CANCELED:
                return None
            old_ext = obj.slot_ext_id
            obj.status = EnrollmentStatus.CANCELED
            await session.commit()
            log.info("enrollments.canceled", extra={"id": enrollment_id, "slot": old_ext, "chat": obj.chat_id})
            return old_ext

    async def change_slot(self, enrollment_id: int, new_ext_id: str, by_chat_id: Optional[int | str] = None) -> \
    Optional[str]:
        async with self._session_factory() as session:
            obj = await session.get(Enrollment, enrollment_id)
            if not obj:
                return None
            if by_chat_id is not None and obj.chat_id != self._normalize_chat_id(by_chat_id):
                return None
            if obj.status == EnrollmentStatus.CANCELED:
                return None
            old_ext = obj.slot_ext_id
            obj.slot_ext_id = new_ext_id
            await session.commit()
            log.info("enrollments.rescheduled", extra={"id": enrollment_id, "from": old_ext, "to": new_ext_id})
            return old_ext


# NEW: default instance and function wrappers for backward compatibility
_default = EnrollmentsRepo(session_factory=AsyncSessionLocal)


async def create_pending(chat_id: int, slot_ext_id: str, note: str = "") -> int:  # CHANGED
    return await _default.create_pending(chat_id, slot_ext_id, note)


async def get_enrollment(enrollment_id: int) -> Optional[Enrollment]:
    return await _default.get_enrollment(enrollment_id)


async def set_status(enrollment_id: int, status: EnrollmentStatus) -> bool:
    return await _default.set_status(enrollment_id, status)


async def list_enrollments(status: Optional[str] = None, limit: int = 50) -> List[Enrollment]:
    return await _default.list_enrollments(status, limit)


async def list_by_chat(chat_id: int, include_canceled: bool = False, limit: int = 100) -> List[Enrollment]:  # CHANGED
    return await _default.list_by_chat(chat_id, include_canceled, limit, only_active=True)


async def cancel_enrollment(enrollment_id: int, by_chat_id: Optional[int] = None) -> Optional[str]:
    return await _default.cancel_enrollment(enrollment_id, by_chat_id)


async def change_slot(enrollment_id: int, new_ext_id: str, by_chat_id: Optional[int] = None) -> Optional[str]:
    return await _default.change_slot(enrollment_id, new_ext_id, by_chat_id)
