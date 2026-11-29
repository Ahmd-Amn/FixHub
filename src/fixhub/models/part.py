from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from fixhub.models import Base


class Part(Base):
    __tablename__ = "fixhub_parts"
    __table_args__ = (CheckConstraint("quantity >= 0", name="nonnegative_quantity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[int] = mapped_column(default=0)
