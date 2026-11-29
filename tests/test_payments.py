import os
import unittest
from decimal import Decimal
import requests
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
        secret = "test-signature-key"
        with (patch.dict(os.environ, BILLPLZ_API_KEY="sandbox-key", BILLPLZ_COLLECTION_ID="collection",
                         BILLPLZ_X_SIGNATURE_KEY=secret, FRONTEND_BASE_URL="https://fixhub.example.test"),
              patch.object(payments, "SessionLocal", sessions),
              patch.object(payments.requests, "request") as request,
              TestClient(app) as client):
            bill = {"id": "bill1", "collection_id": "collection", "amount": 1000,
                    "paid_amount": 0, "paid": False, "state": "due",
                    "url": "https://www.billplz-sandbox.com/bills/bill1"}
            request.return_value.json.side_effect = lambda: bill.copy()
            checkout = "/api/payments/create-checkout-session"
            first = client.post(checkout, json={"order_id": 1})
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(client.post(checkout, json={"order_id": 1}).json(), first.json())
            self.assertEqual(request.call_count, 1)
            self.assertEqual(client.post(checkout, json={"order_id": 2}).status_code, 409)
            params = request.call_args.kwargs["data"]
            callback = params["callback_url"]
            self.assertIn("/customer/payments?order=1&checkout=returned", params["redirect_url"])
            self.assertEqual(request.call_args.kwargs["auth"], ("sandbox-key", ""))

            def send(overrides=None, signature=True):
                body = {key: str(value).lower() if isinstance(value, bool) else str(value)
                        for key, value in bill.items()}
                body.update(overrides or {})
                body["x_signature"] = payments.callback_signature(body, secret) if signature else "bad"
                return client.post(callback, data=body)

            self.assertEqual(send(signature=False).status_code, 400)
            self.assertEqual(send({"amount": "1"}).status_code, 400)
            self.assertEqual(send({"collection_id": "wrong"}).status_code, 400)
            self.assertEqual(client.post("/api/payments/1/confirm").json()["status"], "pending")
            request.return_value.json.side_effect = [
                bill.copy(), {"bill_id": "bill1", "transactions": [{"status": "failed"}]},
            ]
            result = client.post("/api/payments/1/confirm").json()
            self.assertEqual(result["status"], "pending")
            self.assertTrue(result["failed_attempt"])
            request.return_value.json.side_effect = lambda: bill.copy()

            bill.update(state="deleted")
            for _ in range(2):
                self.assertEqual(send().status_code, 200)
            with sessions() as db:
                self.assertEqual(db.get(SparePart, 1).stock_quantity, 1)
                self.assertEqual(db.get(Order, 1).order_status, "cancelled")

            bill.update(id="bill2", state="due", url="https://www.billplz-sandbox.com/bills/bill2")
            self.assertEqual(client.post(checkout, json={"order_id": 2}).status_code, 200)
            callback = request.call_args.kwargs["data"]["callback_url"]
            bill.update(state="paid", paid=True, paid_amount=1000,
                        paid_at="2026-11-29T16:30:00.000+08:00")
            self.assertEqual(send({"paid_amount": "1"}).status_code, 400)
            self.assertEqual(client.post("/api/payments/2/confirm").json()["status"], "paid")
            for _ in range(2):
                self.assertEqual(send().status_code, 200)
            self.assertEqual(send({"paid": "false", "state": "deleted"}).status_code, 200)
            self.assertEqual(client.get("/api/payments/2").json()["status"], "paid")
            with sessions() as db:
                self.assertEqual(db.get(SparePart, 1).stock_quantity, 0)
                self.assertEqual(db.get(payments.Payment, 2).paid_at.hour, 8)
            actor.id = 2
            self.assertEqual(client.get("/api/payments/my").json(), [])
            self.assertEqual(client.get("/api/payments/2").status_code, 404)
            self.assertEqual(client.post(checkout, json={"order_id": 2}).status_code, 404)
            actor.id = 1
            with sessions.begin() as db:
                db.get(SparePart, 1).stock_quantity = 3
                for index in (3, 4, 5):
                    db.add(Order(id=index, customer_id=1, total_price=Decimal("10.00"),
                                 items=[OrderItem(spare_part_id=1, name="Filter", quantity=1,
                                                  price=Decimal("10.00"), subtotal=Decimal("10.00"))]))
            request.side_effect = requests.Timeout()
            self.assertEqual(client.post(checkout, json={"order_id": 3}).status_code, 502)
            calls = request.call_count
            self.assertEqual(client.post(checkout, json={"order_id": 3}).status_code, 409)
            self.assertEqual(request.call_count, calls)
            request.side_effect = None

            # A callback can arrive before the bill creation response is persisted.
            def callback_during_create(*args, **kwargs):
                nonlocal callback
                callback = kwargs["data"]["callback_url"]
                bill.update(id="bill4", url="https://www.billplz-sandbox.com/bills/bill4")
                self.assertEqual(send().status_code, 200)
                return type("Response", (), {"raise_for_status": lambda _: None,
                                             "json": lambda _: bill.copy()})()
            request.side_effect = callback_during_create
            self.assertEqual(client.post(checkout, json={"order_id": 4}).status_code, 200)
            self.assertEqual(client.get("/api/payments/4").json()["status"], "paid")
            with sessions.begin() as db:
                db.add(payments.Payment(order_id=5, status="pending", stripe_session_id="cs_old",
                                        idempotency_key="legacy", return_base_url="https://example.test",
                                        created_at=payments.utc_now()))
            calls = request.call_count
            self.assertEqual(client.post(checkout, json={"order_id": 5}).status_code, 409)
            self.assertEqual(request.call_count, calls)

    def test_official_signature_example(self):
        body = {
            "id": "zq0tm2wc", "collection_id": "yhx5t1pp", "paid": "true", "state": "paid",
            "amount": "100", "paid_amount": "100", "due_at": "2018-9-27",
            "email": "tester@test.com", "mobile": "", "name": "TESTER",
            "url": "http://www.billplz-sandbox.com/bills/zq0tm2wc",
            "paid_at": "2018-09-27 15:15:09 +0800",
        }
        self.assertEqual(payments.callback_signature(body, "S-s7b4yWpp9h7rrkNM1i3Z_g"),
                         "0fe0a20b8d557eeae570377783d062a3816a9ea80f368860bacfa7ec3ca4d00e")

    def test_billplz_payment_timestamps(self):
        for value in (
            "2026-11-29 16:30:00 +0800",
            "2026-11-29T16:30:00+08:00",
            "2026-11-29T16:30:00.000+08:00",
            "2026-11-29T08:30:00Z",
        ):
            with self.subTest(value=value):
                self.assertEqual(payments.billplz_paid_time(value).isoformat(), "2026-11-29T08:30:00")
        for value in (None, "", "invalid", "2026-11-29T16:30:00"):
            with self.subTest(value=value), self.assertRaises(Exception):
                payments.billplz_paid_time(value)
