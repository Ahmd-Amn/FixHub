import hashlib
import hmac
import json
import os
import time
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers import payments
from app.routers.auth import User, current_user
from app.routers.inventory import SparePart
from app.routers.orders import Order, OrderItem
from main import app


class PaymentTest(unittest.TestCase):
    def test_checkout_reservation_and_signed_terminal_events(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(engine)
        with sessions.begin() as db:
            db.add(User(id=1, username="customer", name="Customer", email="test@example.com",
                        password_hash="unused", role="customer"))
            db.add(SparePart(id=1, name="Filter", category="Engine",
                             price=Decimal("10.00"), stock_quantity=1))
            for index in (1, 2):
                db.add(Order(id=index, customer_id=1, total_price=Decimal("10.00"),
                             items=[OrderItem(spare_part_id=1, name="Filter", quantity=1,
                                              price=Decimal("10.00"), subtotal=Decimal("10.00"))]))

        def test_db():
            with sessions() as db:
                yield db

        actor = User(id=1, role="customer")
        app.dependency_overrides.update({
            get_db: test_db, current_user: lambda: actor,
        })
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        secret = "whsec_test_fixture"
        with (patch.dict(os.environ, STRIPE_SECRET_KEY="sk_test_fixture", STRIPE_WEBHOOK_SECRET=secret),
              patch.object(payments, "SessionLocal", sessions),
              patch.object(payments.stripe, "StripeClient") as stripe_client,
              TestClient(app) as client):
            create = stripe_client.return_value.v1.checkout.sessions.create
            create.side_effect = [
                SimpleNamespace(id=f"cs_test_{i}", url=f"https://checkout.stripe.com/test/{i}")
                for i in (1, 2)
            ]
            checkout = "/api/payments/create-checkout-session"
            webhook = "/api/payments/stripe-webhook"

            def send(kind, index, status, amount=1000, live=False):
                params = create.call_args.args[0]
                event = {"id": "evt_fixture", "object": "event", "type": kind,
                         "livemode": live, "data": {"object": {
                             "id": f"cs_test_{index}", "object": "checkout.session",
                             "mode": "payment", "currency": "myr", "amount_total": amount,
                             "status": status, "payment_status": "paid" if status == "complete" else "unpaid",
                             "metadata": params["metadata"],
                         }}}
                body = json.dumps(event)
                timestamp = int(time.time())
                digest = hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256).hexdigest()
                return client.post(webhook, content=body,
                                   headers={"Stripe-Signature": f"t={timestamp},v1={digest}"})

            with patch.dict(os.environ, STRIPE_SECRET_KEY="sk_live_fixture"):
                self.assertEqual(client.post(checkout, json={"order_id": 1}).status_code, 503)
            first = client.post(checkout, json={"order_id": 1})
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(client.post(checkout, json={"order_id": 1}).json(), first.json())
            self.assertEqual(client.post(checkout, json={"order_id": 2}).status_code, 409)
            self.assertEqual(create.call_count, 1)
            self.assertEqual(client.post(webhook, json={}).status_code, 400)
            expired = "checkout.session.expired"
            self.assertEqual(send(expired, 1, "expired", live=True).status_code, 400)
            for _ in range(2):
                self.assertEqual(send(expired, 1, "expired").status_code, 200)
            with sessions() as db:
                self.assertEqual(db.get(SparePart, 1).stock_quantity, 1)
                self.assertEqual(db.get(Order, 1).order_status, "cancelled")
            self.assertEqual(client.post(checkout, json={"order_id": 2}).status_code, 200)
            completed = "checkout.session.completed"
            self.assertEqual(send(completed, 2, "complete", amount=1).status_code, 400)
            confirm = "/api/payments/2/confirm"
            retrieve = stripe_client.return_value.v1.checkout.sessions.retrieve
            stripe_session = {"id": "cs_test_2", "livemode": False, "mode": "payment",
                              "currency": "myr", "amount_total": 1000, "status": "open",
                              "payment_status": "unpaid", "metadata": create.call_args.args[0]["metadata"]}
            retrieve.return_value.to_dict.side_effect = lambda: stripe_session.copy()
            self.assertEqual(client.post(confirm).json()["status"], "pending")
            retrieve.assert_called_with("cs_test_2")
            stripe_session.update(status="complete", payment_status="paid", amount_total=1)
            self.assertEqual(client.post(confirm).status_code, 400)
            self.assertEqual(client.get("/api/payments/2").json()["status"], "pending")
            stripe_session["amount_total"] = 1000
            self.assertEqual(client.post(confirm).json()["status"], "paid")
            for _ in range(2):
                self.assertEqual(send(completed, 2, "complete").status_code, 200)
            self.assertEqual(send(expired, 2, "expired").status_code, 200)
            self.assertEqual(client.get("/api/payments/2").json()["status"], "paid")
            self.assertEqual({row["order_id"]: row["status"] for row in client.get("/api/payments/my").json()},
                             {1: "cancelled", 2: "paid"})
            actor.id = 2
            self.assertEqual(client.get("/api/payments/my").json(), [])
            with sessions() as db:
                self.assertEqual(db.get(SparePart, 1).stock_quantity, 0)
                self.assertEqual(db.get(Order, 2).order_status, "paid")
