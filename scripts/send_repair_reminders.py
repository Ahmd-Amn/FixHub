from datetime import datetime, timezone

from app.database import SessionLocal
from app.routers.notifications import ReminderSchedule, schedule_due, send_repair_reminders, telegram_config


def main():
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        if not schedule_due(db.get(ReminderSchedule, 1), now):
            return 0
        try:
            config = telegram_config()
        except ValueError as error:
            raise SystemExit(str(error)) from None
        counts = send_repair_reminders(db, config, now)
    print(f"Telegram repair reminders: {counts['sent']} sent, {counts['failed']} failed, {counts['uncertain']} uncertain.")
    return int(bool(counts["failed"] or counts["uncertain"]))


if __name__ == "__main__":
    raise SystemExit(main())
