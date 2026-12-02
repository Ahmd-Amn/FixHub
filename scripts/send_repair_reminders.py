from argparse import ArgumentParser
from datetime import datetime, timezone

from app.database import SessionLocal
from app.routers.notifications import ReminderSchedule, schedule_due, send_repair_reminders, telegram_config

from app.routers.repairs import Repair


def main():
    parser = ArgumentParser(description="Send Telegram repair reminders.")
    parser.add_argument("--repair-id", type=int, help="Test one eligible repair outside the saved schedule.")
    repair_id = parser.parse_args().repair_id
    if repair_id is not None and repair_id < 1:
        parser.error("--repair-id must be positive")

    with SessionLocal() as db:
        if repair_id is not None and db.get(Repair, repair_id) is None:
            print(f"Repair #{repair_id} was not found in the configured database.")
            return 1
        now = datetime.now(timezone.utc)
        if repair_id is None and not schedule_due(db.get(ReminderSchedule, 1), now):
            print("Telegram repair reminders skipped. The saved schedule is not due.")
            return 0
        try:
            config = telegram_config()
        except ValueError as error:
            raise SystemExit(str(error)) from None
        counts = send_repair_reminders(db, config, now, only_repair_id=repair_id)
    print(f"Telegram repair reminders: {counts['sent']} sent, {counts['failed']} failed, {counts['uncertain']} uncertain.")
    return int(bool(counts["failed"] or counts["uncertain"]))


if __name__ == "__main__":
    raise SystemExit(main())
