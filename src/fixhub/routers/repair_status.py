from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from fixhub.controllers import repair_status
from fixhub.database import get_db
from fixhub.models.user import User
from fixhub.routers.auth import get_current_user

router = APIRouter(prefix="/bookings", tags=["repair status"])


class RepairStatusResponse(BaseModel):
    booking_id: int
    stage: str


@router.get("/{booking_id}/repair-status", response_model=RepairStatusResponse)
def get_repair_status(booking_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"booking_id": booking_id, "stage": repair_status.get_for_user(db, user.id, booking_id)}
