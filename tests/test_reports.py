import unittest
from datetime import date, time
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, current_user
from app.routers.bookings import Booking
from main import app


class ReportTest(unittest.TestCase):
    def test_only_admin_can_export_workbook_and_notes_are_text(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(User(id=1, name="Test Customer", username="customer", email="customer@example.com",
                        password_hash="private-hash", role="customer"))
            db.add(Booking(id=2, customer_id=1, car_brand="Nissan", car_model="Almera", plate_number="TEST",
                           appointment_date=date(2026, 11, 29), appointment_time=time(10),
                           problem_description="=HYPERLINK(\"https://example.com\")"))
            db.commit()

        def test_db():
            with Session(engine) as db:
                yield db

        actor = User(id=1, role="customer")
        app.dependency_overrides.update({get_db: test_db, current_user: lambda: actor})
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.addCleanup(app.dependency_overrides.pop, current_user)
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/admin/report.xlsx").status_code, 403)
            actor.role = "admin"
            response = client.get("/api/admin/report.xlsx")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn(".xlsx", response.headers["content-disposition"])
        with ZipFile(BytesIO(response.content)) as archive:
            workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
            self.assertEqual([tab.attrib["name"] for tab in workbook.findall(".//{*}sheet")],
                             ["Summary", "Bookings", "Repairs", "Repair history", "Inventory",
                              "Stock history", "Orders", "Order items", "Payments"])
            booking_sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet2.xml"))
            summary = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            self.assertGreaterEqual(len(summary.findall(".//{*}hyperlink")), 8)
            self.assertEqual(summary.find(".//{*}c[@r='D5']/{*}v").text, "1")
            self.assertIsNotNone(booking_sheet.find(".//{*}autoFilter"))
            self.assertIsNone(booking_sheet.find(".//{*}f"))
            self.assertIn('=HYPERLINK("https://example.com")', list(booking_sheet.itertext()))
            self.assertNotIn("private-hash", "".join(booking_sheet.itertext()))
