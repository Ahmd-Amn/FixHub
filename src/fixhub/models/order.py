from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fixhub.models import Base


class Order(Base):
    __tablename__ = "fixhub_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("fixhub_bookings.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="placed")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "fixhub_order_items"
    __table_args__ = (UniqueConstraint("order_id", "part_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("fixhub_orders.id"))
    part_id: Mapped[int] = mapped_column(ForeignKey("fixhub_parts.id"))
    quantity: Mapped[int]
    order: Mapped[Order] = relationship(back_populates="items")
