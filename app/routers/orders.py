from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, Numeric, String, delete, func, select, update
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.routers.auth import Db, User
from app.routers.bookings import Admin, Customer
from app.routers.inventory import SparePart

router = APIRouter(prefix="/api", tags=["orders"])
id_type = User.__table__.c.id.type
Identifier = Annotated[int, Field(gt=0, lt=2**63)]


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    total_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    order_status: Mapped[str] = mapped_column(String(40), server_default="pending")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    items: Mapped[list["OrderItem"]] = relationship(lazy="selectin", order_by="OrderItem.id")


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    spare_part_id: Mapped[int] = mapped_column(ForeignKey("spare_parts.id"))
    name: Mapped[str] = mapped_column(String(150))
    quantity: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class CartItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spare_part_id: Identifier
    quantity: Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]


class OrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: Annotated[list[CartItem], Field(min_length=1, max_length=100)]


class OrderItemView(CartItem):
    model_config = ConfigDict(from_attributes=True)
    name: str
    price: Decimal
    subtotal: Decimal


class OrderView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    total_price: Decimal
    order_status: str
    created_at: datetime
    items: list[OrderItemView]


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_status: Literal["processing", "completed"]


def build_order_items(data: OrderInput, db: Db, existing: dict[int, OrderItem] | None = None):
    quantities = {}
    for item in data.items:
        quantities[item.spare_part_id] = quantities.get(item.spare_part_id, 0) + item.quantity
    parts = {part.id: part for part in db.scalars(
        select(SparePart).where(SparePart.id.in_(quantities), SparePart.active.is_(True))
    )}
    items = []
    for part_id, quantity in quantities.items():
        part = parts.get(part_id)
        if part is None or quantity > part.stock_quantity:
            raise HTTPException(409, f"Requested quantity unavailable for spare part {part_id}")
        snapshot = existing.get(part_id, part) if existing else part
        items.append(OrderItem(spare_part_id=part.id, name=snapshot.name, quantity=quantity,
                               price=snapshot.price, subtotal=snapshot.price * quantity))
    total = sum(item.subtotal for item in items)
    if total > Decimal("9999999999.99"):
        raise HTTPException(422, "Order total exceeds the supported limit")
    return items, total


def locked_order_items(db: Db, order_id: int):
    return db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)
                      .order_by(OrderItem.id).with_for_update().execution_options(populate_existing=True)).all()


@router.post("/orders", response_model=OrderView, status_code=201)
def create_order(data: OrderInput, db: Db, user: Customer):
    if user.role != "customer":
        raise HTTPException(403, "Customer access required")
    items, total = build_order_items(data, db)
    # shortcut: pending orders do not hold stock until Checkout implements reservations.
    order = Order(customer_id=user.id, total_price=total, items=items)
    db.add(order)
    db.commit()
    return db.get(Order, order.id)


@router.put("/orders/{order_id}", response_model=OrderView)
def edit_order(order_id: Identifier, data: OrderInput, db: Db, user: Customer):
    from app.routers.payments import Payment

    if user.role != "customer":
        raise HTTPException(403, "Customer access required")
    order = db.scalar(select(Order).where(Order.id == order_id, Order.customer_id == user.id)
                      .with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.order_status != "pending" or db.get(Payment, order_id, with_for_update=True) is not None:
        raise HTTPException(409, "You can only edit orders before checkout starts")
    existing = {item.spare_part_id: item for item in locked_order_items(db, order_id)}
    items, order.total_price = build_order_items(data, db, existing)
    db.execute(delete(OrderItem).where(OrderItem.order_id == order_id))
    for item in items:
        item.order_id = order_id
    db.add_all(items)
    db.commit()
    return db.get(Order, order_id)


@router.get("/orders/my", response_model=list[OrderView])
def list_own_orders(db: Db, user: Customer):
    return db.scalars(select(Order).where(Order.customer_id == user.id)
                      .order_by(Order.id.desc())).all()


@router.get("/orders/{order_id}", response_model=OrderView)
def order_detail(order_id: Identifier, db: Db, user: Customer):
    order = db.scalar(select(Order).where(Order.id == order_id, Order.customer_id == user.id))
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.get("/admin/orders", response_model=list[OrderView])
def list_orders(db: Db, admin: Admin):
    return db.scalars(select(Order).order_by(Order.id.desc())).all()


@router.patch("/admin/orders/{order_id}/status", response_model=OrderView)
def update_order_status(order_id: Identifier, data: StatusChange, db: Db, admin: Admin):
    previous = {"processing": "paid", "completed": "processing"}[data.order_status]
    result = db.execute(update(Order).where(Order.id == order_id, Order.order_status == previous)
                        .values(order_status=data.order_status))
    if result.rowcount != 1:
        if db.get(Order, order_id) is None:
            raise HTTPException(404, "Order not found")
        raise HTTPException(409, "Invalid order status transition")
    db.commit()
    return db.get(Order, order_id)
