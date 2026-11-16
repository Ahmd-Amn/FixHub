import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers import booking, inventory, order
from fixhub.models import Base
from fixhub.models.order import Order  # noqa: F401
from fixhub.models.staff_user import StaffUser
from fixhub.models.user import User
from fixhub.routers.order import OrderCreate, OrderResponse


class OrderTests(unittest.TestCase):
    @patch("fixhub.notifications.telegram.send")
    def test_order_reserves_stock_atomically_and_limits_visibility(self, send):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([User(email="owner@example.com", password_hash="x"), User(email="other@example.com", password_hash="x")])
            db.commit()
            db.add(StaffUser(user_id=2))
            db.commit()
            reserved_booking = booking.create(db, 1, "Fix laptop", datetime.now(timezone.utc) + timedelta(days=1))
            first = inventory.create(db, "BAT", "Battery", 2)
            second = inventory.create(db, "SCR", "Screen", 1)

            with self.assertRaises(HTTPException) as error:
                order.create(db, reserved_booking.id, [(first.id, 1), (second.id, 2)])
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(inventory.get(db, first.id).quantity, 2)
            self.assertEqual(order.list_for_user(db, 1), [])

            created = order.create(db, reserved_booking.id, [(first.id, 1), (second.id, 1)])
            self.assertEqual(inventory.get(db, first.id).quantity, 1)
            self.assertEqual(OrderResponse.model_validate(created, from_attributes=True).items[0].quantity, 1)
            self.assertEqual([item.id for item in order.list_for_user(db, 1)], [created.id])
            self.assertEqual([item.id for item in order.list_for_user(db, 2)], [created.id])
            self.assertEqual(order.cancel(db, created.id).status, "cancelled")
            self.assertEqual(order.cancel(db, created.id).status, "cancelled")
            self.assertEqual(inventory.get(db, first.id).quantity, 2)
            db.delete(db.get(StaffUser, 2))
            db.commit()
            with self.assertRaises(HTTPException) as error:
                order.get(db, 2, created.id)
            self.assertEqual(error.exception.status_code, 404)

    def test_order_request_rejects_duplicate_parts(self):
        with self.assertRaises(ValidationError):
            OrderCreate(booking_id=1, items=[{"part_id": 1, "quantity": 1}, {"part_id": 1, "quantity": 1}])


if __name__ == "__main__":
    unittest.main()
