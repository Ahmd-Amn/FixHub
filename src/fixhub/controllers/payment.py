import os

import stripe
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from fixhub.models.booking import Booking
from fixhub.models.order import Order
from fixhub.models.payment import Payment
from fixhub.models.staff_user import StaffUser


def quote(db: Session, order_id: int, amount: int) -> Payment:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != "placed":
        raise HTTPException(status_code=409, detail="Order is cancelled")
    if db.get(Booking, order.booking_id).status == "cancelled":
        raise HTTPException(status_code=409, detail="Booking is cancelled")
    if amount <= 0:
        raise ValueError("Amount must be positive")
    payment = Payment(order_id=order_id, amount=amount, currency=os.environ["STRIPE_CURRENCY"].lower())
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Order already has a payment quote") from None
    db.refresh(payment)
    return payment


def get(db: Session, user_id: int, order_id: int) -> Payment:
    query = select(Payment).join(Order).join(Booking).where(Payment.order_id == order_id)
    if db.get(StaffUser, user_id) is None:
        query = query.where(Booking.user_id == user_id)
    payment = db.scalar(query)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment


def checkout(db: Session, user_id: int, order_id: int) -> str:
    # Lock the order before its quote so cancellation and checkout cannot cross.
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    query = select(Payment).join(Order).join(Booking).where(Payment.order_id == order_id, Booking.user_id == user_id).with_for_update()
    payment = db.scalar(query)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    if order.status != "placed" or db.get(Booking, order.booking_id).status == "cancelled" or payment.status == "paid":
        raise HTTPException(status_code=409, detail="Payment is unavailable")
    return_url = os.getenv("PAYMENT_RETURN_URL")
    if not return_url:
        raise HTTPException(status_code=503, detail="Payment return URL is not configured")
    client = stripe.StripeClient(os.environ["STRIPE_SECRET_KEY"])
    try:
        if payment.stripe_session_id:
            existing = client.v1.checkout.sessions.retrieve(payment.stripe_session_id)
            if existing.status == "open":
                return payment.checkout_url
            if existing.payment_status == "paid":
                raise HTTPException(status_code=409, detail="Payment is processing")
        payment.checkout_attempt += 1
        session = client.v1.checkout.sessions.create(
            {
                "mode": "payment",
                "line_items": [{"price_data": {"currency": payment.currency, "unit_amount": payment.amount, "product_data": {"name": f"Repair order #{order_id}"}}, "quantity": 1}],
                "success_url": return_url,
                "cancel_url": return_url,
                "client_reference_id": str(payment.id),
            },
            {"idempotency_key": f"fixhub-payment-{payment.id}-{payment.checkout_attempt}"},
        )
        payment.stripe_session_id = session.id
        payment.checkout_url = session.url
        payment.status = "checkout"
        db.commit()
    except stripe.StripeError:
        db.rollback()
        raise HTTPException(status_code=502, detail="Stripe is unavailable") from None
    return payment.checkout_url


def handle_event(db: Session, event: dict) -> None:
    if event["type"] not in ("checkout.session.completed", "checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed"):
        return
    session = event["data"]["object"]
    payment = db.scalar(select(Payment).where(Payment.stripe_session_id == session["id"]).with_for_update())
    if payment is None:
        raise HTTPException(status_code=503, detail="Payment not ready for webhook")
    if session["amount_total"] != payment.amount or session["currency"] != payment.currency:
        raise HTTPException(status_code=400, detail="Payment amount mismatch")
    if payment.status != "paid":
        if session["payment_status"] == "paid":
            payment.status = "paid"
        elif event["type"] == "checkout.session.async_payment_failed":
            payment.status = "failed"
        db.commit()
