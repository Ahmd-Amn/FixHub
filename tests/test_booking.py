import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers import booking
from fixhub.models import Base
from fixhub.models.booking import Booking  # noqa: F401
from fixhub.models.user import User
from fixhub.routers.booking import BookingCreate, BookingResponse


class BookingTests(unittest.TestCase):
    @patch("fixhub.notifications.telegram.send")
    def test_booking_belongs_to_user_and_can_be_cancelled(self, send):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([User(email="a@example.com", password_hash="x"), User(email="b@example.com", password_hash="x")])
            db.commit()
            scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)
            created = booking.create(db, 1, "Fix laptop", scheduled_at)
            self.assertEqual(BookingResponse.model_validate(created, from_attributes=True).scheduled_at.tzinfo, timezone.utc)
            self.assertEqual([item.id for item in booking.list_for_user(db, 1)], [created.id])
            self.assertEqual(booking.list_for_user(db, 2), [])
            with self.assertRaises(HTTPException) as error:
                booking.get(db, 2, created.id)
            self.assertEqual(error.exception.status_code, 404)
            self.assertEqual(booking.cancel(db, 1, created.id).status, "cancelled")
            self.assertEqual(booking.cancel(db, 1, created.id).status, "cancelled")

    def test_appointment_must_be_future_and_timezone_aware(self):
        for scheduled_at in (datetime.now(timezone.utc) - timedelta(seconds=1), datetime.now() + timedelta(days=1)):
            with self.assertRaises(ValidationError):
                BookingCreate(description="Fix laptop", scheduled_at=scheduled_at)


if __name__ == "__main__":
    unittest.main()
