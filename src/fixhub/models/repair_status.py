from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from fixhub.models import Base


class RepairStatus(Base):
    __tablename__ = "fixhub_repair_statuses"

    booking_id: Mapped[int] = mapped_column(ForeignKey("fixhub_bookings.id"), primary_key=True)
    stage: Mapped[str] = mapped_column(String(20))
