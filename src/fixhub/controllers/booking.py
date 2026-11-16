from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from fixhub.models.booking import Booking
from fixhub.models.order import Order
from fixhub.models.payment import Payment
from fixhub.notifications import telegram


def create(db: Session, user_id: int, description: str, scheduled_at: datetime) -> Booking:
    booking = Booking(user_id=user_id, description=description, scheduled_at=scheduled_at.astimezone(timezone.utc).isoformat())
    db.add(booking)
    db.commit()
    db.refresh(booking)
    telegram.send(f"New booking #{booking.id} scheduled for {booking.scheduled_at}")
    return booking


def list_for_user(db: Session, user_id: int) -> list[Booking]:
    return list(db.scalars(select(Booking).where(Booking.user_id == user_id).order_by(Booking.scheduled_at)))


def get(db: Session, user_id: int, booking_id: int) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user_id))
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


def cancel(db: Session, user_id: int, booking_id: int) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user_id).with_for_update())
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status != "cancelled":
        active_payment = db.scalar(
            select(Payment.id).join(Order).where(Order.booking_id == booking_id, Payment.status.in_(("checkout", "paid")))
        )
        if active_payment is not None:
            raise HTTPException(status_code=409, detail="Booking has an active or paid checkout")
        booking.status = "cancelled"
        db.commit()
        db.refresh(booking)
        telegram.send(f"Booking #{booking.id} cancelled")
    return booking
