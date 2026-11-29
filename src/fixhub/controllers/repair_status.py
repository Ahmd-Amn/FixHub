from typing import Literal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from fixhub.controllers.booking import get as get_booking
from fixhub.models.booking import Booking
from fixhub.models.repair_status import RepairStatus
from fixhub.notifications import telegram

Stage = Literal["diagnosing", "in_repair", "ready", "completed"]


def get_for_user(db: Session, user_id: int, booking_id: int) -> str:
    get_booking(db, user_id, booking_id)
    status = db.get(RepairStatus, booking_id)
    return status.stage if status else "not_started"


def set_stage(db: Session, booking_id: int, stage: Stage) -> RepairStatus:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status == "cancelled":
        raise HTTPException(status_code=409, detail="Booking is cancelled")
    if stage not in ("diagnosing", "in_repair", "ready", "completed"):
        raise ValueError("Invalid repair stage")
    status = db.get(RepairStatus, booking_id)
    if status is None:
        status = RepairStatus(booking_id=booking_id, stage=stage)
        db.add(status)
    else:
        status.stage = stage
    db.commit()
    db.refresh(status)
    telegram.send(f"Booking #{booking_id} repair status: {stage}")
    return status
