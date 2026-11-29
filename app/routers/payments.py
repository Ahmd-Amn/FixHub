import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

import stripe
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, select, update
from sqlalchemy.orm import Mapped, mapped_column
from starlette.concurrency import run_in_threadpool

from app.database import Base, SessionLocal
from app.routers.auth import Db
from app.routers.bookings import Admin, Customer
from app.routers.inventory import SparePart
from app.routers.orders import Identifier, Order, id_type, locked_order_items

router = APIRouter(prefix="/api/payments", tags=["payments"])
CURRENCY = "myr"
WORKSHOP_TIME = ZoneInfo("Asia/Kuala_Lumpur")


class Payment(Base):
    __tablename__ = "payments"

    order_id: Mapped[int] = mapped_column(id_type, ForeignKey("orders.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    stripe_session_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    checkout_url: Mapped[str | None] = mapped_column(String(2048))
    idempotency_key: Mapped[str] = mapped_column(String(36), unique=True)
    return_base_url: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime]
    paid_at: Mapped[datetime | None]


class CheckoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: Identifier


class PaymentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    order_id: int
    status: str
    paid_at: datetime | None


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def change_stock(db: Db, items, *, release: bool):
    for item in sorted(items, key=lambda item: item.spare_part_id):
        query = update(SparePart).where(SparePart.id == item.spare_part_id)
        if release:
            quantity = SparePart.stock_quantity + item.quantity
        else:
            query = query.where(SparePart.active.is_(True),
                                SparePart.stock_quantity >= item.quantity)
            quantity = SparePart.stock_quantity - item.quantity
        result = db.execute(query.values(stock_quantity=quantity))
        if result.rowcount != 1:
            raise HTTPException(409, "An order item is no longer available in the requested quantity")


@router.post("/create-checkout-session")
def create_checkout(data: CheckoutInput, db: Db, user: Customer):
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if not key.startswith("sk_test_") or not os.getenv("STRIPE_WEBHOOK_SECRET", "").startswith("whsec_"):
        raise HTTPException(503, "Stripe sandbox key and webhook secret are required")
    order = db.scalar(select(Order).where(Order.id == data.order_id,
                                          Order.customer_id == user.id).with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.order_status != "pending" or order.total_price <= 0:
        raise HTTPException(409, "Order cannot be paid")
    payment = db.get(Payment, order.id, with_for_update=True)
    if payment and payment.checkout_url:
        return {"checkout_url": payment.checkout_url}
    items = locked_order_items(db, order.id)
    if payment is None:
        return_base = os.getenv("FRONTEND_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
        if len(return_base) > 512 or not return_base.startswith(("https://", "http://")):
            raise HTTPException(503, "Invalid Checkout return URL configuration")
        change_stock(db, items, release=False)
        payment = Payment(order_id=order.id, return_base_url=return_base, created_at=utc_now(),
                          idempotency_key=str(uuid4()))
        db.add(payment)
    # shortcut: keep uncertain reservations for manual reconciliation after the safe retry window.
    if utc_now() - payment.created_at >= timedelta(hours=23):
        raise HTTPException(409, "Checkout requires reconciliation")
    order_id = order.id
    idempotency_key = payment.idempotency_key
    return_base = payment.return_base_url
    params = {
        "mode": "payment",
        "allowed_payment_method_types": ["card"],
        "success_url": f"{return_base}/?checkout=returned",
        "cancel_url": f"{return_base}/?checkout=cancelled",
        "metadata": {"fixhub_order_id": str(order_id), "fixhub_checkout_key": idempotency_key},
        "line_items": [{
            "quantity": item.quantity,
            "price_data": {"currency": CURRENCY, "unit_amount": int(item.price * 100),
                           "product_data": {"name": item.name}},
        } for item in items],
    }
    db.commit()
    try:
        session = stripe.StripeClient(key, max_network_retries=1).v1.checkout.sessions.create(
            params, options={"idempotency_key": idempotency_key}
        )
    except stripe.StripeError:
        raise HTTPException(502, "Stripe Checkout is unavailable. Retry this order.") from None
    order = db.get(Order, order_id, with_for_update=True, populate_existing=True)
    payment = db.get(Payment, order_id, with_for_update=True, populate_existing=True)
    if order.order_status != "pending" or payment.status != "pending":
        raise HTTPException(409, "Checkout has already ended")
    if payment.stripe_session_id not in (None, session.id) or not session.url:
        raise HTTPException(502, "Stripe returned an unexpected Checkout session")
    payment.stripe_session_id = session.id
    payment.checkout_url = session.url
    db.commit()
    return {"checkout_url": session.url}


def apply_event(event):
    kind = event["type"]
    if kind not in {"checkout.session.completed", "checkout.session.expired"}:
        return
    session = event["data"]["object"]
    reference = (session.get("metadata") or {}).get("fixhub_order_id")
    if not isinstance(reference, str) or not reference.isascii() or not reference.isdigit() or len(reference) > 19:
        return
    with SessionLocal() as db:
        order = db.get(Order, int(reference), with_for_update=True)
        payment = db.get(Payment, int(reference), with_for_update=True)
        if order is None or payment is None or payment.status != "pending":
            return
        apply_session(db, order, payment, kind, session)


def apply_session(db: Db, order: Order, payment: Payment, kind: str, session: dict):
    metadata = session.get("metadata") or {}
    if (metadata.get("fixhub_checkout_key") != payment.idempotency_key
            or metadata.get("fixhub_order_id") != str(order.id)
            or not session.get("id")
            or payment.stripe_session_id not in (None, session.get("id"))
            or session.get("mode") != "payment"
            or session.get("currency") != CURRENCY
            or session.get("amount_total") != int(order.total_price * 100)):
        raise HTTPException(400, "Checkout session does not match the order")
    if kind == "checkout.session.completed" and session.get("payment_status") == "paid":
        payment.status = order.order_status = "paid"
        payment.paid_at = utc_now()
    elif (kind == "checkout.session.expired" and session.get("status") == "expired"
          and session.get("payment_status") == "unpaid"):
        change_stock(db, order.items, release=True)
        payment.status = order.order_status = "cancelled"
    else:
        raise HTTPException(400, "Unexpected Checkout payment status")
    payment.stripe_session_id = session["id"]
    db.commit()


@router.post("/stripe-webhook")
async def stripe_webhook(request: Request):
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    if not secret.startswith("whsec_"):
        raise HTTPException(503, "Stripe webhook secret is required")
    try:
        event = stripe.Webhook.construct_event(await request.body(),
                                               request.headers.get("Stripe-Signature", ""), secret).to_dict()
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Invalid Stripe webhook signature or payload") from None
    if event.get("livemode") is not False:
        raise HTTPException(400, "Only Stripe sandbox events are accepted")
    await run_in_threadpool(apply_event, event)
    return {"received": True}


@router.get("/my", response_model=list[PaymentView])
def list_customer_payments(db: Db, user: Customer):
    return db.scalars(select(Payment).join(Order).where(Order.customer_id == user.id)).all()


@router.get("/{order_id}", response_model=PaymentView)
def payment_status(order_id: Identifier, db: Db, user: Customer):
    payment = db.scalar(select(Payment).join(Order).where(
        Payment.order_id == order_id, Order.customer_id == user.id
    ))
    if payment is None:
        raise HTTPException(404, "Payment not found")
    return payment


@router.post("/{order_id}/confirm", response_model=PaymentView)
def confirm_payment(order_id: Identifier, db: Db, user: Customer):
    payment = payment_status(order_id, db, user)
    if payment.status != "pending" or not payment.stripe_session_id:
        return payment
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if not key.startswith("sk_test_"):
        raise HTTPException(503, "Stripe sandbox key is required")
    session_id = payment.stripe_session_id
    db.rollback()
    try:
        session = stripe.StripeClient(key, max_network_retries=1).v1.checkout.sessions.retrieve(session_id).to_dict()
    except stripe.StripeError:
        raise HTTPException(502, "Could not check Stripe payment status. Try again.") from None
    if session.get("id") != session_id or session.get("livemode") is not False:
        raise HTTPException(400, "Stripe returned an unexpected checkout session")

    order = db.get(Order, order_id, with_for_update=True)
    payment = db.get(Payment, order_id, with_for_update=True)
    if order is None or payment is None:
        raise HTTPException(404, "Payment not found")
    if payment.status == "pending" and session.get("status") == "complete" and session.get("payment_status") == "paid":
        apply_session(db, order, payment, "checkout.session.completed", session)
    return payment


@router.get("/admin/list", response_model=list[PaymentView])
def list_payments(db: Db, admin: Admin):
    return db.scalars(select(Payment).order_by(Payment.order_id.desc())).all()


@router.get("/admin/revenue")
def revenue(db: Db, admin: Admin, period: Literal["daily", "weekly", "monthly", "yearly"] = "weekly"):
    now = datetime.now(WORKSHOP_TIME)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "daily":
        starts = [today + timedelta(hours=hour) for hour in range(now.hour + 1)]
        label_format = "%H:%M"
    elif period == "yearly":
        starts = [today.replace(month=month, day=1) for month in range(1, now.month + 1)]
        label_format = "%b"
    else:
        start = today - timedelta(days=today.weekday()) if period == "weekly" else today.replace(day=1)
        starts = [start + timedelta(days=offset) for offset in range((today - start).days + 1)]
        label_format = "%d %b"

    totals = dict.fromkeys(starts, Decimal("0.00"))
    payments = db.execute(
        select(Payment.paid_at, Order.total_price).join(Order, Order.id == Payment.order_id)
        .where(Payment.status == "paid", Payment.paid_at >= starts[0].astimezone(timezone.utc).replace(tzinfo=None),
               Payment.paid_at <= now.astimezone(timezone.utc).replace(tzinfo=None))
    )
    for paid_at, amount in payments:
        local = paid_at.replace(tzinfo=timezone.utc).astimezone(WORKSHOP_TIME)
        bucket = local.replace(minute=0, second=0, microsecond=0)
        if period != "daily":
            bucket = bucket.replace(hour=0)
        if period == "yearly":
            bucket = bucket.replace(day=1)
        totals[bucket] += amount

    return {
        "total": str(sum(totals.values())),
        "points": [{"label": start.strftime(label_format).lstrip("0") if period != "daily" else start.strftime(label_format),
                    "amount": str(amount)} for start, amount in totals.items()],
    }
