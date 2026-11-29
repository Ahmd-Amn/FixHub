import unittest
from base64 import b64decode
from datetime import date, time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, current_user
from app.routers.bookings import Booking
from main import app


class WorkshopTest(unittest.TestCase):
    def test_repair_and_inventory_workflows(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all(User(id=i, username=f"user{i}", email=f"user{i}@example.com",
                            name="Test", password_hash="unused", role=role)
                       for i, role in [(1, "customer"), (2, "customer"), (3, "admin")])
            db.add(Booking(id=1, customer_id=1, car_brand="Proton", car_model="Saga",
                           plate_number="TEST1", problem_description="Brakes",
                           appointment_date=date(2030, 1, 1), appointment_time=time(10)))
            db.commit()

        def test_db():
            with Session(engine) as db:
                yield db

        actor = User(id=3, role="admin")
        app.dependency_overrides.update({get_db: test_db, current_user: lambda: actor})
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        with TestClient(app) as client:
            repairs = "/api/admin/repairs"
            self.assertEqual(client.post(repairs, json={"booking_id": 1}).status_code, 409)
            self.assertEqual(client.patch("/api/admin/bookings/1/status",
                                          json={"booking_status": "approved"}).status_code, 200)
            response = client.post(repairs, json={"booking_id": 1})
            self.assertEqual(response.status_code, 201, response.text)
            repair_id = response.json()["id"]
            repair = f"{repairs}/{repair_id}"
            self.assertEqual(client.post(repairs, json={"booking_id": 1}).status_code, 409)
            self.assertEqual(client.patch(repair, json={"repair_status": "collected",
                                                       "progress_percentage": 100}).status_code, 409)
            self.assertEqual(client.patch(repair, json={"repair_status": "in_progress",
                                                       "progress_percentage": 101}).status_code, 422)
            self.assertEqual(client.patch(repair, json={"repair_status": "in_progress",
                                                       "progress_percentage": 25}).status_code, 200)
            self.assertEqual(len(client.get(repair + "/history").json()), 1)
            actor = User(id=2, role="customer")
            self.assertEqual(client.get(f"/api/repairs/{repair_id}").status_code, 404)
            self.assertEqual(client.get("/api/repairs/my").json(), [])
            self.assertEqual(client.get(repair + "/history").status_code, 403)
            actor = User(id=1, role="customer")
            customer_repair = client.get("/api/repairs/my").json()[0]
            self.assertEqual(customer_repair["progress_percentage"], 25)
            self.assertEqual(
                (customer_repair["car_brand"], customer_repair["car_model"], customer_repair["plate_number"]),
                ("Proton", "Saga", "TEST1"),
            )
            parts = "/api/admin/spare-parts"
            self.assertEqual(client.get("/admin/inventory/stock-history").status_code, 200)
            data = {"name": "Brake pad", "category": "Brakes", "price": "25.00",
                    "stock_quantity": 4, "image_url": "https://example.com/pad.jpg"}
            upload = "/api/admin/spare-part-images"
            image = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j/5sAAAAASUVORK5CYII=")
            png = {"content-type": "image/png"}
            self.assertEqual(client.post(upload, content=image, headers=png).status_code, 403)
            self.assertEqual(client.post(parts, json=data).status_code, 403)
            actor = User(id=3, role="admin")
            self.assertEqual(client.post(parts, json={**data, "stock_quantity": -1}).status_code, 422)
            response = client.post(parts, json=data)
            self.assertEqual(response.status_code, 201, response.text)
            part = response.json()
            self.assertEqual(part["availability_status"], "low_stock")
            self.assertEqual(client.get("/api/spare-parts?search=pad&category=Brakes").json(), [part])
            edit = f"{parts}/{part['id']}"
            with TemporaryDirectory() as storage, patch("app.routers.inventory.IMAGE_DIR", Path(storage)):
                self.assertEqual(client.post(upload, content=b"not an image", headers=png).status_code, 415)
                with patch("app.routers.inventory.IMAGE_LIMIT", 8):
                    self.assertEqual(client.post(upload, content=image, headers=png).status_code, 413)
                response = client.post(upload, content=image, headers=png)
                self.assertEqual(response.status_code, 201, response.text)
                image_url = response.json()["image_url"]
                self.assertEqual(client.patch(edit, json={"image_url": image_url}).json()["image_url"], image_url)
                self.assertEqual(client.get(f"/api/spare-parts/{part['id']}").json()["image_url"], image_url)
                downloaded = client.get(image_url)
                self.assertEqual(downloaded.headers["content-type"], "image/png")
                self.assertEqual(downloaded.content, image)
            self.assertEqual(client.patch(edit, json={"stock_quantity": 0}).json()["availability_status"], "out_of_stock")
            self.assertEqual(client.delete(edit).status_code, 204)
            self.assertEqual(client.get(f"/api/spare-parts/{part['id']}").status_code, 404)
            self.assertFalse(client.get(parts).json()[0]["active"])
            self.assertEqual([x["action"] for x in client.get("/api/admin/inventory-logs").json()],
                             ["deactivated", "adjusted", "created"])
            batch = [{**data, "name": "Rear brake pad"}, {**data, "name": "Front brake pad"}]
            bulk = f"{parts}/bulk"
            self.assertEqual(client.post(bulk, json=[batch[0], {**batch[1], "stock_quantity": -1}]).status_code, 422)
            self.assertEqual(len(client.get(parts).json()), 1)
            response = client.post(bulk, json=batch)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual([part["name"] for part in response.json()], ["Rear brake pad", "Front brake pad"])
            self.assertEqual([entry["spare_part_id"] for entry in client.get("/api/admin/inventory-logs").json()[:2]],
                             [part["id"] for part in reversed(response.json())])
