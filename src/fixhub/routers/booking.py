from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from fixhub.controllers import booking
from fixhub.database import get_db
from fixhub.models.user import User
from fixhub.routers.auth import get_current_user

router = APIRouter(prefix="/bookings", tags=["bookings"])


class BookingCreate(BaseModel):
    description: str = Field(min_length=1, max_length=1000)
    scheduled_at: AwareDatetime

    @field_validator("scheduled_at")
    @classmethod
    def future_date(cls, value: datetime) -> datetime:
        if value <= datetime.now(timezone.utc):
            raise ValueError("Appointment time must be in the future")
        return value


class BookingResponse(BaseModel):
    id: int
    description: str
    scheduled_at: AwareDatetime
    status: str


@router.post("", response_model=BookingResponse, status_code=201)
def create(data: BookingCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return booking.create(db, user.id, data.description, data.scheduled_at)


@router.get("", response_model=list[BookingResponse])
def list_bookings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return booking.list_for_user(db, user.id)


@router.get("/{booking_id}", response_model=BookingResponse)
def get(booking_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return booking.get(db, user.id, booking_id)


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
def cancel(booking_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return booking.cancel(db, user.id, booking_id)
