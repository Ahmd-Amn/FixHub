import unittest
from datetime import datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, current_user
from app.routers.inventory import SparePart
from app.routers.orders import Order
from app.routers.payments import Payment
from main import app


class OrderTest(unittest.TestCase):
    def test_order_snapshot_ownership_and_fulfillment(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all(User(id=i, username=f"user{i}", email=f"user{i}@example.com",
                            name="Test", password_hash="unused", role=role)
                       for i, role in [(1, "customer"), (2, "customer"), (3, "admin")])
            db.add(SparePart(id=1, name="Filter", category="Engine",
                             price=Decimal("10.25"), stock_quantity=3))
            db.add(SparePart(id=2, name="Brake pad", category="Brakes",
                             price=Decimal("5.00"), stock_quantity=4))
            db.commit()

        def test_db():
            with Session(engine) as db:
                yield db

        actor = User(id=1, role="customer")
        app.dependency_overrides.update({get_db: test_db, current_user: lambda: actor})
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        item = {"spare_part_id": 1, "quantity": 2}
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/orders", json={"items": [{**item, "price": "0.01"}]}).status_code, 422)
            self.assertEqual(client.post("/api/orders", json={"items": [item, item]}).status_code, 409)
            response = client.post("/api/orders", json={"items": [item]})
            self.assertEqual(response.status_code, 201, response.text)
            order = response.json()
            self.assertEqual(order["total_price"], "20.50")
            self.assertEqual(order["order_status"], "pending")
            detail = f"/api/orders/{order['id']}"
            status = f"/api/admin/orders/{order['id']}/status"
            with Session(engine) as db:
                db.get(SparePart, 1).price = Decimal("30.00")
                db.commit()
            added = client.put(detail, json={"items": [item, {"spare_part_id": 2, "quantity": 1}]})
            self.assertEqual(added.status_code, 200, added.text)
            self.assertEqual(added.json()["total_price"], "25.50")
            self.assertEqual(added.json()["items"][0]["price"], "10.25")
            self.assertEqual(client.put(detail, json={"items": []}).status_code, 422)
            self.assertEqual(client.put(detail, json={"items": [{**item, "quantity": 4}]}).status_code, 409)
            self.assertEqual(client.get(detail).json(), added.json())
            order = client.put(detail, json={"items": [item]}).json()
            self.assertEqual(order["total_price"], "20.50")
            self.assertEqual([entry["spare_part_id"] for entry in order["items"]], [1])
            with Session(engine) as db:
                part = db.get(SparePart, 1)
                self.assertEqual(part.stock_quantity, 3)
                self.assertEqual(db.get(SparePart, 2).stock_quantity, 4)
                part.name, part.price, part.active = "Renamed", Decimal("30"), False
                db.commit()
            self.assertEqual(client.get(detail).json(), order)
            self.assertEqual(client.get("/api/orders/my").json(), [order])
            self.assertEqual(client.post("/api/orders", json={"items": [item]}).status_code, 409)
            with Session(engine) as db:
                db.add(Payment(order_id=order["id"], idempotency_key="test-reservation",
                               created_at=datetime(2026, 1, 1), return_base_url="http://localhost"))
                db.commit()
            self.assertEqual(client.put(detail, json={"items": [{"spare_part_id": 2, "quantity": 1}]}).status_code, 409)
            actor = User(id=2, role="customer")
            self.assertEqual(client.get(detail).status_code, 404)
            self.assertEqual(client.put(detail, json={"items": [item]}).status_code, 404)
            self.assertEqual(client.get("/api/admin/orders").status_code, 403)
            actor = User(id=3, role="admin")
            self.assertEqual(client.patch(status, json={"order_status": "paid"}).status_code, 422)
            self.assertEqual(client.patch(status, json={"order_status": "processing"}).status_code, 409)
            with Session(engine) as db:
                db.get(Order, order["id"]).order_status = "paid"
                db.commit()
            for next_status in ("processing", "completed"):
                response = client.patch(status, json={"order_status": next_status})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["order_status"], next_status)
