import unittest
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, current_user
from main import app


class BookingTest(unittest.TestCase):
    def test_customer_booking_and_admin_decision(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all(User(id=i, username=f"user{i}", email=f"user{i}@example.com",
                            name=f"Test Customer {i}", phone_number="0125550123",
                            password_hash="unused", role=role)
                       for i, role in [(1, "customer"), (2, "customer"), (3, "admin")])
            db.commit()

        def test_db():
            with Session(engine) as db:
                yield db

        actor = User(id=1, role="customer")
        app.dependency_overrides.update({get_db: test_db, current_user: lambda: actor})
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        data = {"car_brand": "Proton", "car_model": "Saga", "plate_number": " test  123 ",
                "problem_description": "Check brakes",
                "appointment_date": str(date.today() + timedelta(days=2)),
                "appointment_time": "10:00"}
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/bookings", json={
                **data, "appointment_date": "2000-01-01"
            }).status_code, 422)
            response = client.post("/api/bookings", json=data)
            self.assertEqual(response.status_code, 201, response.text)
            booking = response.json()
            self.assertNotIn("customer_phone_number", booking)
            self.assertEqual(booking["plate_number"], "TEST123")
            self.assertEqual(booking["booking_status"], "pending")
            detail = f"/api/bookings/{booking['id']}"
            decision = f"/api/admin/bookings/{booking['id']}/status"
            self.assertEqual(client.get("/api/bookings/my").json(), [booking])
            self.assertEqual(client.patch(decision, json={"booking_status": "approved"}).status_code, 403)
            actor = User(id=2, role="customer")
            self.assertEqual(client.get(detail).status_code, 404)
            self.assertEqual(client.get("/api/bookings/my").json(), [])
            actor = User(id=3, role="admin")
            self.assertEqual(client.get("/api/admin/bookings").json(), [
                {**booking, "customer_name": "Test Customer 1", "customer_phone_number": "0125550123"},
            ])
            self.assertEqual(client.patch(decision, json={"booking_status": "completed"}).status_code, 422)
            response = client.patch(decision, json={"booking_status": "approved", "admin_note": "Confirmed"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["admin_note"], "Confirmed")
            self.assertEqual(client.patch(decision, json={"booking_status": "rejected"}).status_code, 409)
            actor = User(id=1, role="customer")
            self.assertEqual(client.get(detail).json()["booking_status"], "approved")
