from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from fixhub.models import Base


class StaffUser(Base):
    __tablename__ = "fixhub_staff_users"

    user_id: Mapped[int] = mapped_column(ForeignKey("fixhub_users.id"), primary_key=True)
