from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from fixhub.controllers import inventory
from fixhub.database import get_db
from fixhub.routers.auth import require_staff

router = APIRouter(prefix="/parts", tags=["inventory"], dependencies=[Depends(require_staff)])


class PartCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    quantity: int = Field(default=0, ge=0)


class StockChange(BaseModel):
    change: int

    @field_validator("change")
    @classmethod
    def nonzero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Change must be nonzero")
        return value


class PartResponse(BaseModel):
    id: int
    sku: str
    name: str
    quantity: int


@router.post("", response_model=PartResponse, status_code=201)
def create(data: PartCreate, db: Session = Depends(get_db)):
    return inventory.create(db, data.sku, data.name, data.quantity)


@router.get("", response_model=list[PartResponse])
def list_parts(db: Session = Depends(get_db)):
    return inventory.list_parts(db)


@router.get("/{part_id}", response_model=PartResponse)
def get(part_id: int, db: Session = Depends(get_db)):
    return inventory.get(db, part_id)


@router.post("/{part_id}/adjust", response_model=PartResponse)
def adjust(part_id: int, data: StockChange, db: Session = Depends(get_db)):
    return inventory.adjust(db, part_id, data.change)
