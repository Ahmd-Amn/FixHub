import hmac
import os
import re
from datetime import date, datetime, timezone
from typing import Annotated
from zoneinfo import ZoneInfo

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import JSON, Date, ForeignKey, SmallInteger, String, Text, UniqueConstraint, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base
from app.routers.auth import Db
from app.routers.bookings import Admin, Booking
from app.routers.repairs import Repair, id_type

router = APIRouter(prefix="/api/admin/notifications", tags=["notifications"])
WORKSHOP_TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")
TERMINAL_STATUSES = ("completed", "collected")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("repair_id", "channel", "reminder_date"),)

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id"))
    channel: Mapped[str] = mapped_column(String(20))
    reminder_date: Mapped[date] = mapped_column(Date)
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    sent_at: Mapped[datetime | None]


class ReminderSchedule(Base):
    __tablename__ = "notification_schedule"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    days: Mapped[list[int]] = mapped_column(JSON)
    send_time: Mapped[str | None] = mapped_column(String(5))


class ScheduleSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    days: Annotated[list[Annotated[int, Field(strict=True, ge=1, le=7)]], Field(max_length=7)]
    send_time: str | None = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def validate_schedule(self):
        if len(set(self.days)) != len(self.days):
            raise ValueError("Choose each weekday once.")
        if self.days and self.send_time is None:
            raise ValueError("Choose a reminder time.")
        return self


def schedule_due(schedule: ReminderSchedule | None, now: datetime):
    if schedule is None:
        return False
    local = now.astimezone(WORKSHOP_TIMEZONE)
    return local.isoweekday() in schedule.days and local.strftime("%H:%M") == schedule.send_time


@router.get("/schedule", response_model=ScheduleSettings)
def get_schedule(db: Db, admin: Admin):
    schedule = db.get(ReminderSchedule, 1)
    return schedule if schedule is not None else ScheduleSettings(days=[], send_time=None)


@router.put("/schedule", response_model=ScheduleSettings)
def update_schedule(data: ScheduleSettings, db: Db, admin: Admin):
    schedule = db.get(ReminderSchedule, 1, with_for_update=True)
    if schedule is None:
        raise HTTPException(503, "Apply the notification schedule migration first.")
    schedule.days = sorted(data.days)
    schedule.send_time = data.send_time
    db.commit()
    return schedule


def telegram_config():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"-?[0-9]+|@[A-Za-z0-9_]+", chat):
        raise ValueError("Configure TELEGRAM_BOT_TOKEN and TELEGRAM_ADMIN_CHAT_ID.")
    return token, chat


def send_telegram(config: tuple[str, str], message: str):
    token, chat = config
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": message},
            timeout=(3, 8),
            allow_redirects=False,
        )
        result = response.json()
    except requests.ConnectTimeout:
        return "failed"
    except (requests.RequestException, ValueError):
        return "uncertain"
    if isinstance(result, dict):
        if response.ok and result.get("ok") is True:
            return "sent"
        if result.get("ok") is False:
            return "failed"
    return "uncertain"


def send_repair_reminders(db: Session, config: tuple[str, str], now: datetime | None = None, *, only_repair_id: int | None = None):
    workshop_now = (now or datetime.now(timezone.utc)).astimezone(WORKSHOP_TIMEZONE)
    midnight = workshop_now.replace(hour=0, minute=0, second=0, microsecond=0)
    # Repair DATETIME values use the database session clock. Translate local midnight to that clock.
    cutoff = db.scalar(select(func.now())) - (workshop_now - midnight)
    reminder_date = workshop_now.date()
    eligible = select(Repair.id).where(
        Repair.last_updated_at < cutoff, Repair.repair_status.not_in(TERMINAL_STATUSES),
    )
    if only_repair_id is not None:
        eligible = eligible.where(Repair.id == only_repair_id)
    repair_ids = db.scalars(eligible.order_by(Repair.id)).all()
    db.rollback()
    counts = {"sent": 0, "failed": 0, "uncertain": 0}
    for repair_id in repair_ids:
        with db.begin():
            repair = db.get(Repair, repair_id, with_for_update=True)
            if (repair is None or repair.repair_status in TERMINAL_STATUSES
                    or repair.last_updated_at >= cutoff):
                continue
            entry = db.scalar(select(Notification).where(
                Notification.repair_id == repair_id, Notification.channel == "telegram",
                Notification.reminder_date == reminder_date,
            ).with_for_update())
            if entry is not None and entry.status != "failed":
                continue
            booking = db.get(Booking, repair.booking_id)
            vehicle = f"{booking.plate_number}, {booking.car_brand} {booking.car_model}"
            message = f"FixHub reminder: Repair for {vehicle} has not been updated today."
            if entry is None:
                entry = Notification(repair_id=repair_id, channel="telegram", reminder_date=reminder_date,
                                     message=message, status="sending")
                db.add(entry)
            else:
                entry.message = message
                entry.status = "sending"
            db.flush()
            entry_id = entry.id

        # shortcut: Telegram has no deduplication key, reconcile ambiguous sends before retrying.
        outcome = send_telegram(config, message)
        with db.begin():
            entry = db.get(Notification, entry_id, with_for_update=True)
            entry.status = outcome
            if outcome == "sent":
                entry.sent_at = datetime.now(timezone.utc).replace(tzinfo=None)
        counts[outcome] += 1
    return counts


@router.post("/run-scheduled")
def run_scheduled(db: Db, authorization: str | None = Header(default=None)):
    secret = os.getenv("CRON_SECRET")
    if not secret or not hmac.compare_digest((authorization or "").encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Invalid scheduler credentials.")
    now = datetime.now(timezone.utc)
    if not schedule_due(db.get(ReminderSchedule, 1), now):
        return {"status": "not_due"}
    try:
        config = telegram_config()
    except ValueError as error:
        raise HTTPException(503, str(error)) from None
    counts = send_repair_reminders(db, config, now)
    if counts["failed"] or counts["uncertain"]:
        raise HTTPException(502, counts)
    return counts


@router.post("/test-telegram")
def test_telegram(admin: Admin):
    try:
        config = telegram_config()
    except ValueError as error:
        raise HTTPException(503, str(error)) from None
    outcome = send_telegram(config, "FixHub test notification. Telegram reminders are connected.")
    if outcome != "sent":
        raise HTTPException(502, "Telegram delivery could not be confirmed.")
    return {"status": "sent"}
