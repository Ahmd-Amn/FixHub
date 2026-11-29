from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.routers.auth import Db, User
from app.routers.bookings import Admin, Booking, Customer, Description

router = APIRouter(prefix="/api", tags=["repairs"])
id_type = User.__table__.c.id.type
Status = Literal["not_started", "in_progress", "waiting_for_parts", "completed", "collected"]
transitions = {
    "not_started": {"in_progress"},
    "in_progress": {"waiting_for_parts", "completed"},
    "waiting_for_parts": {"in_progress"},
    "completed": {"collected"},
    "collected": set(),
}


class Repair(Base):
    __tablename__ = "repairs"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), unique=True)
    repair_status: Mapped[str] = mapped_column(String(40), default="not_started")
    repair_notes: Mapped[str | None] = mapped_column(Text)
    progress_percentage: Mapped[int] = mapped_column(default=0)
    last_updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    last_updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RepairUpdate(Base):
    __tablename__ = "repair_updates"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id"), index=True)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    old_status: Mapped[str] = mapped_column(String(40))
    new_status: Mapped[str] = mapped_column(String(40))
    progress_percentage: Mapped[int]
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class RepairCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_id: Annotated[int, Field(gt=0)]


class RepairChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repair_status: Status
    progress_percentage: Annotated[int, Field(ge=0, le=100)]
    repair_notes: Description | None = None


class RepairView(RepairChange):
    model_config = ConfigDict(from_attributes=True)
    id: int
    booking_id: int
    last_updated_at: datetime


class CustomerRepairView(RepairView):
    car_brand: str
    car_model: str
    plate_number: str


class HistoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    updated_by: int
    old_status: Status
    new_status: Status
    progress_percentage: int
    note: str | None
    created_at: datetime


@router.get("/repairs/my", response_model=list[CustomerRepairView])
def my_repairs(db: Db, user: Customer):
    rows = db.execute(select(Repair, Booking.car_brand, Booking.car_model, Booking.plate_number)
                      .join(Booking).where(Booking.customer_id == user.id).order_by(Repair.id.desc()))
    return [CustomerRepairView(**RepairView.model_validate(repair).model_dump(),
                               car_brand=brand, car_model=model, plate_number=plate)
            for repair, brand, model, plate in rows]


@router.get("/repairs/{repair_id}", response_model=RepairView)
def repair_detail(repair_id: int, db: Db, user: Customer):
    repair = db.scalar(select(Repair).join(Booking).where(
        Repair.id == repair_id, Booking.customer_id == user.id))
    if repair is None:
        raise HTTPException(404, "Repair not found")
    return repair


@router.get("/admin/repairs", response_model=list[RepairView])
def list_repairs(db: Db, admin: Admin):
    return db.scalars(select(Repair).order_by(Repair.id.desc())).all()


@router.post("/admin/repairs", response_model=RepairView, status_code=201)
def create_repair(data: RepairCreate, db: Db, admin: Admin):
    booking = db.get(Booking, data.booking_id, with_for_update=True)
    if booking is None:
        raise HTTPException(404, "Booking not found")
    if booking.booking_status != "approved":
        raise HTTPException(409, "Repair requires an approved booking")
    if db.scalar(select(Repair.id).where(Repair.booking_id == booking.id)) is not None:
        raise HTTPException(409, "Booking already has a repair")
    repair = Repair(booking_id=booking.id, last_updated_by=admin.id)
    db.add(repair)
    db.commit()
    db.refresh(repair)
    return repair


@router.patch("/admin/repairs/{repair_id}", response_model=RepairView)
def update_repair(repair_id: int, data: RepairChange, db: Db, admin: Admin):
    repair = db.get(Repair, repair_id, with_for_update=True)
    if repair is None:
        raise HTTPException(404, "Repair not found")
    old_status = repair.repair_status
    if data.repair_status != old_status and data.repair_status not in transitions[old_status]:
        raise HTTPException(409, "Invalid repair status transition")
    if data.repair_status in {"completed", "collected"} and data.progress_percentage != 100:
        raise HTTPException(422, "Completed and collected repairs require 100% progress")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(repair, key, value)
    repair.last_updated_by = admin.id
    repair.last_updated_at = func.now()
    db.add(RepairUpdate(repair_id=repair.id, updated_by=admin.id, old_status=old_status,
                        new_status=repair.repair_status, progress_percentage=repair.progress_percentage,
                        note=repair.repair_notes))
    db.commit()
    db.refresh(repair)
    return repair


@router.get("/admin/repairs/{repair_id}/history", response_model=list[HistoryView])
def repair_history(repair_id: int, db: Db, admin: Admin):
    if db.get(Repair, repair_id) is None:
        raise HTTPException(404, "Repair not found")
    return db.scalars(select(RepairUpdate).where(
        RepairUpdate.repair_id == repair_id).order_by(RepairUpdate.id)).all()
