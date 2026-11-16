import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import stripe
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers import booking, order, payment, report
from fixhub.models import Base
from fixhub.models.booking import Booking
from fixhub.models.order import Order
from fixhub.models.part import Part
from fixhub.models.payment import Payment  # noqa: F401
from fixhub.models.user import User


class PaymentReportTests(unittest.TestCase):
    @patch.dict(os.environ, {"STRIPE_CURRENCY": "myr", "STRIPE_SECRET_KEY": "sk_test_dummy", "PAYMENT_RETURN_URL": "https://example.com/payments"})
    @patch("fixhub.controllers.payment.stripe.StripeClient")
    def test_quote_checkout_webhook_and_summary(self, client_class):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(User(email="owner@example.com", password_hash="x"))
            db.commit()
            db.add(Booking(user_id=1, description="Fix laptop", scheduled_at="2027-01-01T00:00:00+00:00", status="pending"))
            db.add(Part(sku="BAT", name="Battery", quantity=3))
            db.commit()
            db.add(Order(booking_id=1, status="placed"))
            db.commit()

            quoted = payment.quote(db, 1, 2500)
            with self.assertRaises(HTTPException) as error:
                payment.quote(db, 1, 2500)
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(payment.get(db, 1, 1).amount, 2500)

            client = client_class.return_value
            client.v1.checkout.sessions.create.return_value = SimpleNamespace(id="cs_test_1", url="https://checkout.stripe.com/test")
            client.v1.checkout.sessions.retrieve.return_value = SimpleNamespace(status="open", payment_status="unpaid")
            self.assertEqual(payment.checkout(db, 1, 1), "https://checkout.stripe.com/test")
            self.assertEqual(payment.checkout(db, 1, 1), "https://checkout.stripe.com/test")
            client.v1.checkout.sessions.create.assert_called_once()
            with self.assertRaises(HTTPException) as error:
                order.cancel(db, 1)
            self.assertEqual(error.exception.status_code, 409)
            with self.assertRaises(HTTPException) as error:
                booking.cancel(db, 1, 1)
            self.assertEqual(error.exception.status_code, 409)

            event = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_test_1", "amount_total": 2500, "currency": "myr", "payment_status": "paid"}}}
            payment.handle_event(db, event)
            payment.handle_event(db, event)
            self.assertEqual(db.get(Payment, quoted.id).status, "paid")
            self.assertEqual(report.summary(db), {"bookings": 1, "orders": 1, "paid_payments": 1, "gross_paid_by_currency": {"myr": 2500}, "parts": 1, "units_in_stock": 3})
            bad_event = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_test_1", "amount_total": 1, "currency": "myr", "payment_status": "paid"}}}
            with self.assertRaises(HTTPException) as error:
                payment.handle_event(db, bad_event)
            self.assertEqual(error.exception.status_code, 400)
            with self.assertRaises(HTTPException) as error:
                payment.checkout(db, 1, 1)
            self.assertEqual(error.exception.status_code, 409)

    def test_signed_webhook_and_amount_check(self):
        secret = "whsec_test"
        payload = json.dumps({"id": "evt_test", "type": "checkout.session.completed", "data": {"object": {"id": "cs_test_1"}}})
        signature = stripe.WebhookSignature.generate_signature_header(payload, secret)
        event = stripe.StripeClient("sk_test_dummy").construct_event(payload, signature, secret)
        self.assertEqual(event["type"], "checkout.session.completed")
        with self.assertRaises(stripe.SignatureVerificationError):
            stripe.StripeClient("sk_test_dummy").construct_event(payload, signature, "wrong-secret")


if __name__ == "__main__":
    unittest.main()
