from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from fixhub.models import Base


class Booking(Base):
    __tablename__ = "fixhub_bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("fixhub_users.id"), index=True)
    description: Mapped[str] = mapped_column(String(1000))
    # shortcut: UTC ISO strings preserve timezone on MySQL; use a native timestamp if date queries grow complex.
    scheduled_at: Mapped[str] = mapped_column(String(35))
    status: Mapped[str] = mapped_column(String(20), default="pending")
