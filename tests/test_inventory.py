import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers import inventory
from fixhub.models import Base
from fixhub.models.part import Part  # noqa: F401
from fixhub.models.staff_user import StaffUser
from fixhub.models.user import User
from fixhub.routers.auth import require_staff
from fixhub.routers.inventory import PartCreate, StockChange
from pydantic import ValidationError


class InventoryTests(unittest.TestCase):
    def test_create_unique_sku_and_atomic_stock_adjustment(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            part = inventory.create(db, "BAT-001", "Laptop battery", 2)
            self.assertEqual(inventory.adjust(db, part.id, -1).quantity, 1)
            with self.assertRaises(HTTPException) as error:
                inventory.adjust(db, part.id, -2)
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(inventory.get(db, part.id).quantity, 1)
            with self.assertRaises(HTTPException) as error:
                inventory.create(db, "BAT-001", "Duplicate", 1)
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual([item.sku for item in inventory.list_parts(db)], ["BAT-001"])

    def test_staff_gate_and_request_validation(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            user = User(email="staff@example.com", password_hash="x")
            db.add(user)
            db.commit()
            with self.assertRaises(HTTPException) as error:
                require_staff(user, db)
            self.assertEqual(error.exception.status_code, 403)
            db.add(StaffUser(user_id=user.id))
            db.commit()
            self.assertEqual(require_staff(user, db).id, user.id)
        with self.assertRaises(ValidationError):
            PartCreate(sku="BAT-001", name="Battery", quantity=-1)
        with self.assertRaises(ValidationError):
            StockChange(change=0)


if __name__ == "__main__":
    unittest.main()
