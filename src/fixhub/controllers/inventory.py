from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from fixhub.models.part import Part


def create(db: Session, sku: str, name: str, quantity: int) -> Part:
    if quantity < 0:
        raise ValueError("Quantity cannot be negative")
    part = Part(sku=sku, name=name, quantity=quantity)
    db.add(part)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="SKU already exists") from None
    db.refresh(part)
    return part


def list_parts(db: Session) -> list[Part]:
    return list(db.scalars(select(Part).order_by(Part.sku)))


def get(db: Session, part_id: int) -> Part:
    part = db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=404, detail="Part not found")
    return part


def adjust(db: Session, part_id: int, change: int) -> Part:
    if change == 0:
        raise ValueError("Change must be nonzero")
    result = db.execute(
        update(Part)
        .where(Part.id == part_id, Part.quantity + change >= 0)
        .values(quantity=Part.quantity + change)
    )
    if result.rowcount != 1:
        if db.get(Part, part_id) is None:
            raise HTTPException(status_code=404, detail="Part not found")
        raise HTTPException(status_code=409, detail="Insufficient stock")
    db.commit()
    return get(db, part_id)
