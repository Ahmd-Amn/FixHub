import os

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from fixhub.controllers import payment
from fixhub.database import get_db
from fixhub.models.user import User
from fixhub.routers.auth import get_current_user, require_staff

router = APIRouter(tags=["payments"])


class QuoteCreate(BaseModel):
    amount: int = Field(gt=0, description="Amount in the currency's minor unit")


class PaymentResponse(BaseModel):
    id: int
    order_id: int
    amount: int
    currency: str
    status: str


@router.post("/orders/{order_id}/payment", response_model=PaymentResponse, status_code=201)
def quote(order_id: int, data: QuoteCreate, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    return payment.quote(db, order_id, data.amount)


@router.get("/orders/{order_id}/payment", response_model=PaymentResponse)
def get(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return payment.get(db, user.id, order_id)


@router.post("/orders/{order_id}/payment/checkout")
def checkout(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"url": payment.checkout(db, user.id, order_id)}


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request, stripe_signature: str | None = Header(default=None), db: Session = Depends(get_db)):
    try:
        event = stripe.StripeClient(os.environ["STRIPE_SECRET_KEY"]).construct_event(
            await request.body(), stripe_signature, os.environ["STRIPE_WEBHOOK_SECRET"]
        )
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook") from None
    payment.handle_event(db, event)
    return {"received": True}
