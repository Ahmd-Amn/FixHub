from sqlalchemy import func, select
from sqlalchemy.orm import Session

from fixhub.models.booking import Booking
from fixhub.models.order import Order
from fixhub.models.part import Part
from fixhub.models.payment import Payment


def summary(db: Session) -> dict:
    return {
        "bookings": db.scalar(select(func.count(Booking.id))),
        "orders": db.scalar(select(func.count(Order.id))),
        "paid_payments": db.scalar(select(func.count(Payment.id)).where(Payment.status == "paid")),
        "gross_paid_by_currency": dict(db.execute(
            select(Payment.currency, func.sum(Payment.amount))
            .where(Payment.status == "paid")
            .group_by(Payment.currency)
        ).all()),
        "parts": db.scalar(select(func.count(Part.id))),
        "units_in_stock": db.scalar(select(func.coalesce(func.sum(Part.quantity), 0))),
    }
