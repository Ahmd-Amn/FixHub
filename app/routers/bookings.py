from datetime import date, datetime, time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import Date, ForeignKey, String, Text, Time, select, update
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.routers.auth import Db, User, current_user, require_admin

router = APIRouter(prefix="/api", tags=["bookings"])
Customer = Annotated[User, Depends(current_user)]
Admin = Annotated[User, Depends(require_admin)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(User.__table__.c.id.type, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    car_brand: Mapped[str] = mapped_column(String(100))
    car_model: Mapped[str] = mapped_column(String(100))
    plate_number: Mapped[str] = mapped_column(String(30))
    problem_description: Mapped[str] = mapped_column(Text)
    appointment_date: Mapped[date] = mapped_column(Date)
    appointment_time: Mapped[time] = mapped_column(Time)
    booking_status: Mapped[str] = mapped_column(String(40), server_default="pending")
    admin_note: Mapped[str | None] = mapped_column(Text)


class BookingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    car_brand: str = Field(min_length=1, max_length=100)
    car_model: str = Field(min_length=1, max_length=100)
    plate_number: str = Field(min_length=1, max_length=30)
    problem_description: Description
    appointment_date: date
    appointment_time: time

    @field_validator("plate_number", mode="before")
    @classmethod
    def normalize_plate_number(cls, value):
        return "".join(value.split()).upper() if isinstance(value, str) else value


class BookingView(BookingInput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    booking_status: str
    admin_note: str | None


class AdminBookingView(BookingView):
    customer_name: str
    customer_phone_number: str | None


class BookingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_status: Literal["approved", "rejected"]
    admin_note: Description | None = None


@router.post("/bookings", response_model=BookingView, status_code=201)
def create_booking(data: BookingInput, db: Db, user: Customer):
    if user.role != "customer":
        raise HTTPException(403, "Customer access required")
    if data.appointment_time.tzinfo is not None or data.appointment_time.microsecond:
        raise HTTPException(422, "Use workshop local time without fractional seconds")
    workshop = ZoneInfo("Asia/Kuala_Lumpur")
    appointment = datetime.combine(data.appointment_date, data.appointment_time, workshop)
    if appointment <= datetime.now(workshop):
        raise HTTPException(422, "Appointment must be in the future")
    booking = Booking(customer_id=user.id, **data.model_dump())
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


@router.get("/bookings/my", response_model=list[BookingView])
def list_own_bookings(db: Db, user: Customer):
    return db.scalars(select(Booking).where(Booking.customer_id == user.id)
                      .order_by(Booking.id.desc())).all()


@router.get("/bookings/{booking_id}", response_model=BookingView)
def booking_detail(booking_id: int, db: Db, user: Customer):
    booking = db.scalar(select(Booking).where(
        Booking.id == booking_id, Booking.customer_id == user.id
    ))
    if booking is None:
        raise HTTPException(404, "Booking not found")
    return booking


@router.get("/admin/bookings", response_model=list[AdminBookingView])
def list_bookings(db: Db, admin: Admin):
    rows = db.execute(select(Booking, User.name, User.phone_number).join(User).order_by(Booking.id.desc()))
    return [AdminBookingView(**BookingView.model_validate(booking).model_dump(),
                             customer_name=name, customer_phone_number=phone)
            for booking, name, phone in rows]


@router.patch("/admin/bookings/{booking_id}/status", response_model=BookingView)
def decide_booking(booking_id: int, data: BookingDecision, db: Db, admin: Admin):
    result = db.execute(update(Booking).where(
        Booking.id == booking_id, Booking.booking_status == "pending"
    ).values(**data.model_dump()))
    if result.rowcount != 1:
        if db.get(Booking, booking_id) is None:
            raise HTTPException(404, "Booking not found")
        raise HTTPException(409, "Only pending bookings can be approved or rejected")
    db.commit()
    return db.get(Booking, booking_id)
