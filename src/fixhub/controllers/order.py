from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from fixhub.models.booking import Booking
from fixhub.models.order import Order, OrderItem
from fixhub.models.part import Part
from fixhub.models.payment import Payment
from fixhub.models.staff_user import StaffUser


def create(db: Session, booking_id: int, items: list[tuple[int, int]]) -> Order:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status == "cancelled":
        raise HTTPException(status_code=409, detail="Booking is cancelled")
    if not items or len({part_id for part_id, _ in items}) != len(items) or any(quantity <= 0 for _, quantity in items):
        raise ValueError("Order needs distinct parts with positive quantities")

    try:
        for part_id, quantity in items:
            result = db.execute(
                update(Part)
                .where(Part.id == part_id, Part.quantity >= quantity)
                .values(quantity=Part.quantity - quantity)
            )
            if result.rowcount != 1:
                if db.get(Part, part_id) is None:
                    raise HTTPException(status_code=404, detail=f"Part {part_id} not found")
                raise HTTPException(status_code=409, detail=f"Insufficient stock for part {part_id}")
        order = Order(booking_id=booking_id, items=[OrderItem(part_id=part_id, quantity=quantity) for part_id, quantity in items])
        db.add(order)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(order)
    return order


def list_for_user(db: Session, user_id: int) -> list[Order]:
    query = select(Order).join(Booking).options(selectinload(Order.items)).order_by(Order.id)
    if db.get(StaffUser, user_id) is None:
        query = query.where(Booking.user_id == user_id)
    return list(db.scalars(query))


def get(db: Session, user_id: int, order_id: int) -> Order:
    query = select(Order).join(Booking).options(selectinload(Order.items)).where(Order.id == order_id)
    if db.get(StaffUser, user_id) is None:
        query = query.where(Booking.user_id == user_id)
    order = db.scalar(query)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def cancel(db: Session, order_id: int) -> Order:
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    payment = db.scalar(select(Payment).where(Payment.order_id == order_id))
    if payment is not None and payment.status in ("checkout", "paid"):
        raise HTTPException(status_code=409, detail="Order has an active or paid checkout")
    try:
        result = db.execute(update(Order).where(Order.id == order_id, Order.status == "placed").values(status="cancelled"))
        if result.rowcount == 1:
            for item in order.items:
                db.execute(update(Part).where(Part.id == item.part_id).values(quantity=Part.quantity + item.quantity))
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(order)
    return order
