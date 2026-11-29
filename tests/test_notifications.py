<<<<<<< HEAD
import unittest
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, current_user
from app.routers.bookings import Booking
from app.routers.notifications import Notification, ReminderSchedule, schedule_due, send_repair_reminders, send_telegram
from app.routers.repairs import Repair
from main import app


class NotificationTest(unittest.TestCase):
    def test_admin_schedule_and_kuala_lumpur_weekdays(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(ReminderSchedule(id=1, days=[], send_time=None))
            db.commit()

        def test_db():
            with Session(engine) as db:
                yield db

        user = User(id=1, role="customer")
        app.dependency_overrides.update({get_db: test_db, current_user: lambda: user})
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        path = "/api/admin/notifications/schedule"
        data = {"days": [6, 1], "send_time": "00:15"}
        with TestClient(app) as client:
            self.assertEqual(client.put(path, json=data).status_code, 403)
            user.role = "admin"
            self.assertEqual(client.get("/admin/notifications").status_code, 200)
            self.assertEqual(client.get(path).json(), {"days": [], "send_time": None})
            for invalid in ({"days": [8]}, {"days": [6, 6]}, {"send_time": "24:00"}, {"send_time": None}):
                self.assertEqual(client.put(path, json={**data, **invalid}).status_code, 422)
            self.assertEqual(client.put(path, json=data).json(), {"days": [1, 6], "send_time": "00:15"})
            self.assertEqual(client.get(path).json(), {"days": [1, 6], "send_time": "00:15"})
            with Session(engine) as db:
                schedule = db.get(ReminderSchedule, 1)
                # Friday 16:15 UTC is Saturday 00:15 in Kuala Lumpur.
                due = datetime(2027, 1, 1, 16, 15, tzinfo=timezone.utc)
                self.assertTrue(schedule_due(schedule, due))
                self.assertFalse(schedule_due(schedule, due + timedelta(minutes=1)))
                self.assertFalse(schedule_due(schedule, due + timedelta(days=1)))
            self.assertEqual(client.put(path, json={"days": [], "send_time": "00:15"}).status_code, 200)
            with Session(engine) as db:
                self.assertFalse(schedule_due(db.get(ReminderSchedule, 1), due))

    def test_daily_reminders_skip_recent_and_finished_repairs_and_retry_failures(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        workshop_day = datetime(2027, 1, 1, 17, 30, tzinfo=timezone.utc)
        with Session(engine) as db:
            db.add_all(User(id=i, username=f"user{i}", name="Test", email=f"user{i}@example.com",
                            password_hash="unused", role=role)
                       for i, role in [(1, "customer"), (2, "admin")])
            db_now = db.scalar(select(func.now()))
            for booking_id, status, hours in [(1, "in_progress", 2), (2, "in_progress", 1),
                                              (3, "completed", 2), (4, "collected", 2),
                                              (5, "waiting_for_parts", 2)]:
                db.add(Booking(id=booking_id, customer_id=1, car_brand="Proton", car_model="Saga",
                               plate_number="ABC123", problem_description="Test repair",
                               appointment_date=date(2027, 1, 1), appointment_time=time(9)))
                db.add(Repair(id=booking_id, booking_id=booking_id, repair_status=status,
                              last_updated_by=2, last_updated_at=db_now - timedelta(hours=hours)))
            db.commit()

            with patch("app.routers.notifications.send_telegram", side_effect=["failed", "uncertain", "sent"]) as send:
                config = ("123:test_token", "-1234")
                self.assertEqual(send_repair_reminders(db, config, workshop_day),
                                 {"sent": 0, "failed": 1, "uncertain": 1})
                self.assertEqual(send_repair_reminders(db, config, workshop_day),
                                 {"sent": 1, "failed": 0, "uncertain": 0})
                self.assertEqual(send_repair_reminders(db, config, workshop_day)["sent"], 0)
                self.assertEqual(send.call_count, 3)
            entries = db.scalars(select(Notification).order_by(Notification.repair_id)).all()
            self.assertEqual([(entry.repair_id, entry.status, entry.reminder_date) for entry in entries],
                             [(1, "sent", date(2027, 1, 2)), (5, "uncertain", date(2027, 1, 2))])
            self.assertIsNotNone(entries[0].sent_at)
            self.assertIsNone(entries[1].sent_at)

    def test_telegram_transport_and_admin_only_test_route(self):
        config = ("123:test_token", "-1234")
        with patch("app.routers.notifications.requests.post") as post:
            post.return_value.ok = True
            post.return_value.json.return_value = {"ok": True}
            self.assertEqual(send_telegram(config, "Reminder"), "sent")
            self.assertEqual(post.call_args.kwargs["json"], {"chat_id": "-1234", "text": "Reminder"})
            post.side_effect = requests.ReadTimeout()
            self.assertEqual(send_telegram(config, "Reminder"), "uncertain")
            post.side_effect = requests.ConnectTimeout()
            self.assertEqual(send_telegram(config, "Reminder"), "failed")
        user = User(id=1, role="customer")
        app.dependency_overrides[current_user] = lambda: user
        self.addCleanup(app.dependency_overrides.pop, current_user)
        path = "/api/admin/notifications/test-telegram"
        with (patch.dict("os.environ", TELEGRAM_BOT_TOKEN=config[0], TELEGRAM_ADMIN_CHAT_ID=config[1]),
              patch("app.routers.notifications.send_telegram", return_value="sent") as send,
              TestClient(app) as client):
            self.assertEqual(client.post(path).status_code, 403)
            send.assert_not_called()
            user.role = "admin"
            self.assertEqual(client.post(path).json(), {"status": "sent"})
=======
import os
import unittest
from unittest.mock import patch

import httpx

from fixhub.notifications.telegram import send


class NotificationTests(unittest.TestCase):
    @patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "123"})
    @patch("fixhub.notifications.telegram.httpx.post")
    def test_sends_message_to_configured_chat(self, post):
        post.return_value.json.return_value = {"ok": True}
        send("Booking created")
        post.assert_called_once_with(
            "https://api.telegram.org/bottest-token/sendMessage",
            json={"chat_id": "123", "text": "Booking created"},
            timeout=3,
        )

    @patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "123"})
    @patch("fixhub.notifications.telegram.httpx.post", side_effect=httpx.ConnectError("offline"))
    def test_delivery_failure_does_not_raise(self, post):
        with self.assertLogs("fixhub.notifications.telegram", level="WARNING"):
            send("Booking created")


if __name__ == "__main__":
    unittest.main()
>>>>>>> FixHub/main
