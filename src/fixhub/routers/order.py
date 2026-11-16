from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from fixhub.controllers import order
from fixhub.database import get_db
from fixhub.models.user import User
from fixhub.routers.auth import get_current_user, require_staff

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderItemCreate(BaseModel):
    part_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class OrderCreate(BaseModel):
    booking_id: int = Field(gt=0)
    items: list[OrderItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def distinct_parts(self):
        if len({item.part_id for item in self.items}) != len(self.items):
            raise ValueError("Each part can appear only once")
        return self


class OrderItemResponse(BaseModel):
    part_id: int
    quantity: int


class OrderResponse(BaseModel):
    id: int
    booking_id: int
    status: str
    items: list[OrderItemResponse]


@router.post("", response_model=OrderResponse, status_code=201)
def create(data: OrderCreate, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    return order.create(db, data.booking_id, [(item.part_id, item.quantity) for item in data.items])


@router.get("", response_model=list[OrderResponse])
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order.list_for_user(db, user.id)


@router.get("/{order_id}", response_model=OrderResponse)
def get(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order.get(db, user.id, order_id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel(order_id: int, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    return order.cancel(db, order_id)
