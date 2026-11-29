import hashlib
import hmac
import logging
import os
import re
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

import requests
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
BILLPLZ_HOST = "https://www.billplz-sandbox.com"
WORKSHOP_TIME = ZoneInfo("Asia/Kuala_Lumpur")
logger = logging.getLogger(__name__)


class Payment(Base):
    __tablename__ = "payments"

    order_id: Mapped[int] = mapped_column(id_type, ForeignKey("orders.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    stripe_session_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    billplz_bill_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    billplz_collection_id: Mapped[str | None] = mapped_column(String(255))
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


def billplz_config():
    key = os.getenv("BILLPLZ_API_KEY", "").strip()
    collection = os.getenv("BILLPLZ_COLLECTION_ID", "").strip()
    signature_key = os.getenv("BILLPLZ_X_SIGNATURE_KEY", "").strip()
    if not all((key, collection, signature_key)):
        raise HTTPException(503, "Billplz sandbox credentials and collection are required")
    return key, collection, signature_key


def billplz_request(method, path, data=None):
    key, _, _ = billplz_config()
    try:
        response = requests.request(method, f"{BILLPLZ_HOST}/api/v3/{path}",
                                    auth=(key, ""), data=data, timeout=(5, 20),
                                    allow_redirects=False)
        response.raise_for_status()
        result = response.json()
    except requests.HTTPError as error:
        status = error.response.status_code
        logger.warning("Billplz sandbox %s returned HTTP %s", method, status)
        details = {
            401: "Billplz sandbox rejected the API key. Ask the workshop to check its payment settings.",
            403: "Billplz sandbox denied access. Ask the workshop to check its payment settings.",
            404: "Billplz sandbox could not find the bill or collection. Ask the workshop to check it.",
            429: "Billplz sandbox is limiting requests. Check payment status again shortly.",
        }
        raise HTTPException(502, details.get(status, "Billplz sandbox returned an error. Check payment status before retrying.")) from None
    except requests.JSONDecodeError:
        logger.warning("Billplz sandbox %s returned invalid JSON", method)
        raise HTTPException(502, "Billplz sandbox returned an unexpected response.") from None
    except requests.RequestException as error:
        logger.warning("Billplz sandbox %s failed with %s", method, type(error).__name__)
        raise HTTPException(502, "Could not reach Billplz sandbox. Check payment status before retrying.") from None
    if not isinstance(result, dict):
        raise HTTPException(502, "Billplz returned an unexpected response")
    return result


def validate_bill(bill, order, payment):
    if (not isinstance(bill.get("id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", bill["id"])
            or payment.billplz_bill_id not in (None, bill["id"])
            or bill.get("collection_id") != payment.billplz_collection_id
            or str(bill.get("amount")) != str(int(order.total_price * 100))):
        raise HTTPException(400, "Billplz bill does not match the order")


def billplz_paid_time(value):
    try:
        paid_at = datetime.fromisoformat(value)
        if paid_at.tzinfo is None:
            raise ValueError("Missing timezone")
    except (ValueError, TypeError):
        raise HTTPException(400, "Billplz payment time is invalid") from None
    return paid_at.astimezone(timezone.utc).replace(tzinfo=None)


def apply_bill(db, order, payment, bill):
    validate_bill(bill, order, payment)
    if payment.status != "pending":
        return
    payment.billplz_bill_id = bill["id"]
    if bill.get("paid") in (True, "true") and bill.get("state") == "paid":
        if str(bill.get("paid_amount")) != str(int(order.total_price * 100)):
            raise HTTPException(400, "Billplz paid amount does not match the order")
        paid_at = billplz_paid_time(bill.get("paid_at"))
        payment.status = order.order_status = "paid"
        payment.paid_at = paid_at
    elif bill.get("paid") in (False, "false") and bill.get("state") == "deleted":
        change_stock(db, order.items, release=True)
        payment.status = order.order_status = "cancelled"
    elif bill.get("paid") not in (False, "false") or bill.get("state") != "due":
        raise HTTPException(400, "Unexpected Billplz payment status")
    db.commit()


@router.post("/create-checkout-session")
def create_checkout(data: CheckoutInput, db: Db, user: Customer):
    _, collection, _ = billplz_config()
    order = db.scalar(select(Order).where(Order.id == data.order_id,
                                          Order.customer_id == user.id).with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.order_status != "pending" or order.total_price <= 0:
        raise HTTPException(409, "Order cannot be paid")
    payment = db.get(Payment, order.id, with_for_update=True)
    if payment:
        if payment.stripe_session_id:
            raise HTTPException(409, "This order has an existing Stripe checkout. Contact the workshop to reconcile it.")
        if payment.status != "pending":
            raise HTTPException(409, "Checkout has already ended")
        if payment.billplz_bill_id and payment.checkout_url:
            return {"checkout_url": payment.checkout_url}
        # Bill creation has no documented idempotency guarantee. Never retry an uncertain POST.
        raise HTTPException(409, "Checkout needs reconciliation. Contact the workshop before trying another payment.")

    return_base = os.getenv("FRONTEND_BASE_URL", "").rstrip("/")
    parsed = urlsplit(return_base)
    if (len(return_base) > 512 or parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise HTTPException(503, "FRONTEND_BASE_URL must be your public HTTPS FixHub address")
    change_stock(db, locked_order_items(db, order.id), release=False)
    payment = Payment(order_id=order.id, return_base_url=return_base, created_at=utc_now(),
                      idempotency_key=str(uuid4()), billplz_collection_id=collection)
    db.add(payment)
    order_id, checkout_key = order.id, payment.idempotency_key
    params = {
        "collection_id": collection, "email": user.email, "name": user.name,
        "amount": int(order.total_price * 100), "description": f"FixHub order #{order.id}",
        "callback_url": f"{return_base}/api/payments/billplz-callback?checkout_key={checkout_key}",
        "redirect_url": f"{return_base}/customer/payments?order={order.id}&checkout=returned",
        "reference_2_label": "FixHub order", "reference_2": str(order.id),
    }
    db.commit()
    bill = billplz_request("POST", "bills", params)
    order = db.get(Order, order_id, with_for_update=True, populate_existing=True)
    payment = db.get(Payment, order_id, with_for_update=True, populate_existing=True)
    validate_bill(bill, order, payment)
    if bill.get("url") != f"{BILLPLZ_HOST}/bills/{bill['id']}":
        raise HTTPException(502, "Billplz returned an unexpected checkout address")
    payment.billplz_bill_id = bill["id"]
    payment.checkout_url = bill["url"]
    db.commit()
    return {"checkout_url": bill["url"]}


def callback_signature(params, key):
    source = "|".join(sorted((name + value for name, value in params.items()
                              if name != "x_signature"), key=str.lower))
    return hmac.new(key.encode(), source.encode(), hashlib.sha256).hexdigest()


def apply_callback(checkout_key, bill):
    with SessionLocal() as db:
        reference = db.scalar(select(Payment.order_id).where(Payment.idempotency_key == checkout_key))
        if reference is None:
            raise HTTPException(404, "Payment not found")
        order = db.get(Order, reference, with_for_update=True)
        payment = db.get(Payment, reference, with_for_update=True)
        if not payment.billplz_collection_id:
            raise HTTPException(400, "Payment is not a Billplz checkout")
        apply_bill(db, order, payment, bill)


@router.post("/billplz-callback")
async def billplz_callback(request: Request):
    try:
        _, _, key = billplz_config()
        form = await request.form()
        params = dict(form)
        if len(params) != len(form.multi_items()) or any(not isinstance(value, str) for value in params.values()):
            raise HTTPException(400, "Invalid Billplz callback")
        supplied = params.get("x_signature", "")
        if not supplied:
            raise HTTPException(400, "Billplz callback signature is missing")
        if not re.fullmatch(r"[a-f0-9]{64}", supplied) or not hmac.compare_digest(callback_signature(params, key), supplied):
            raise HTTPException(400, "Invalid Billplz callback signature")
        await run_in_threadpool(apply_callback, request.query_params.get("checkout_key", ""), params)
    except HTTPException as error:
        logger.warning("Billplz callback rejected status=%s reason=%s", error.status_code, error.detail)
        raise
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


class PaymentConfirmation(PaymentView):
    failed_attempt: bool = False


@router.post("/{order_id}/confirm", response_model=PaymentConfirmation)
def confirm_payment(order_id: Identifier, db: Db, user: Customer):
    payment = payment_status(order_id, db, user)
    if payment.status != "pending":
        return payment
    if payment.stripe_session_id:
        raise HTTPException(409, "This Stripe payment requires reconciliation by the workshop")
    if not payment.billplz_bill_id:
        raise HTTPException(409, "Checkout needs reconciliation by the workshop")
    bill_id = payment.billplz_bill_id
    db.rollback()
    try:
        bill = billplz_request("GET", f"bills/{bill_id}")
    except HTTPException:
        # A signed callback may have confirmed payment during the lookup.
        latest = payment_status(order_id, db, user)
        if latest.status != "pending":
            return latest
        raise
    order = db.get(Order, order_id, with_for_update=True)
    payment = db.get(Payment, order_id, with_for_update=True)
    if order is None or payment is None:
        raise HTTPException(404, "Payment not found")
    apply_bill(db, order, payment, bill)
    result = PaymentConfirmation.model_validate(payment)
    if result.status == "pending":
        try:
            history = billplz_request("GET", f"bills/{bill_id}/transactions?status=failed")
        except HTTPException:
            return result
        transactions = history.get("transactions")
        result.failed_attempt = (
            history.get("bill_id") == bill_id
            and isinstance(transactions, list)
            and any(isinstance(item, dict) and item.get("status") == "failed" for item in transactions)
        )
    return result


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
