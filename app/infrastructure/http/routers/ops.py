from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import List, Optional

from app.infrastructure.sheets.sheets_sync import sync_schedule_once
from app.infrastructure.db.repositories.slots_repo import list_slots
from app.infrastructure.db.repositories.enrollments_repo import (
    list_enrollments,
    get_enrollment,
    set_status,
)
from app.infrastructure.db.models import EnrollmentStatus
from app.infrastructure.sheets.client import confirm_hold, release_hold
from app.infrastructure.config.settings import settings

router = APIRouter(prefix="/ops", tags=["ops"])


class SlotOut(BaseModel):
    ext_id: str
    date: Optional[str] = None
    time: Optional[str] = None
    style: Optional[str] = None
    level: Optional[str] = None
    branch: Optional[str] = None
    capacity: int
    booked: int
    holds: int


class EnrollmentOut(BaseModel):
    id: int
    chat_id: int
    slot_ext_id: str
    status: str
    note: Optional[str] = None


@router.get("/slots", response_model=List[SlotOut])
async def get_slots(branch: Optional[str] = None, limit: int = Query(10, ge=1, le=100), sync: bool = False):
    if sync:
        await sync_schedule_once()
    rows = await list_slots(branch=branch, limit=limit)
    return [SlotOut(ext_id=r.ext_id, date=r.date, time=r.time, style=r.style, level=r.level, branch=r.branch,
                    capacity=r.capacity, booked=r.booked, holds=r.holds) for r in rows]


@router.get("/enrollments", response_model=List[EnrollmentOut])
async def get_enrollments(status: Optional[str] = None, limit: int = Query(50, ge=1, le=500)):
    rows = await list_enrollments(status=status, limit=limit)
    return [EnrollmentOut(id=r.id, chat_id=r.chat_id, slot_ext_id=r.slot_ext_id, status=r.status.value, note=r.note) for
            r in rows]


@router.post("/enrollments/{enrollment_id}/confirm", response_model=EnrollmentOut)
async def confirm_enrollment(enrollment_id: int):
    enr = await get_enrollment(enrollment_id)
    if not enr:
        raise HTTPException(404, "enrollment not found")
    confirm_hold(settings.google_application_credentials, settings.google_sheets_spreadsheet_id,
                 settings.sheet_tab_schedule, enr.slot_ext_id)
    await set_status(enrollment_id, EnrollmentStatus.CONFIRMED)
    enr = await get_enrollment(enrollment_id)
    return EnrollmentOut(id=enr.id, chat_id=enr.chat_id, slot_ext_id=enr.slot_ext_id, status=enr.status.value,
                         note=enr.note)


@router.post("/enrollments/{enrollment_id}/cancel", response_model=EnrollmentOut)
async def cancel_enrollment(enrollment_id: int):
    enr = await get_enrollment(enrollment_id)
    if not enr:
        raise HTTPException(404, "enrollment not found")
    release_hold(settings.google_application_credentials, settings.google_sheets_spreadsheet_id,
                 settings.sheet_tab_schedule, enr.slot_ext_id)
    await set_status(enrollment_id, EnrollmentStatus.CANCELED)
    enr = await get_enrollment(enrollment_id)
    return EnrollmentOut(id=enr.id, chat_id=enr.chat_id, slot_ext_id=enr.slot_ext_id, status=enr.status.value,
                         note=enr.note)
