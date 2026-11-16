import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers import booking, repair_status
from fixhub.models import Base
from fixhub.models.repair_status import RepairStatus  # noqa: F401
from fixhub.models.user import User


class RepairStatusTests(unittest.TestCase):
    @patch("fixhub.notifications.telegram.send")
    def test_owner_can_read_and_cancelled_booking_cannot_advance(self, send):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([User(email="a@example.com", password_hash="x"), User(email="b@example.com", password_hash="x")])
            db.commit()
            created = booking.create(db, 1, "Fix laptop", datetime.now(timezone.utc) + timedelta(days=1))
            self.assertEqual(repair_status.get_for_user(db, 1, created.id), "not_started")
            with self.assertRaises(HTTPException) as error:
                repair_status.get_for_user(db, 2, created.id)
            self.assertEqual(error.exception.status_code, 404)
            repair_status.set_stage(db, created.id, "diagnosing")
            self.assertEqual(repair_status.get_for_user(db, 1, created.id), "diagnosing")
            booking.cancel(db, 1, created.id)
            with self.assertRaises(HTTPException) as error:
                repair_status.set_stage(db, created.id, "completed")
            self.assertEqual(error.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
