import os
import re
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import ForeignKey, Numeric, String, Text, func, select, true
from sqlalchemy.orm import Mapped, mapped_column
from starlette.concurrency import run_in_threadpool

from app.database import Base
from app.routers.auth import Db, User
from app.routers.bookings import Admin, Description

router = APIRouter(prefix="/api", tags=["inventory"])
id_type = User.__table__.c.id.type
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Quantity = Annotated[int, Field(ge=0, le=2**31 - 1)]
IMAGE_URL_PREFIX = "/api/spare-part-images/"
IMAGE_FILENAME = r"[a-f0-9]{64}\.(?:jpg|png|webp)"
ImageUrl = Annotated[AnyHttpUrl, Field(max_length=2048)] | Annotated[
    str, StringConstraints(pattern=rf"^{IMAGE_URL_PREFIX}{IMAGE_FILENAME}$")
]
IMAGE_DIR = Path(os.getenv("FIXHUB_IMAGE_DIR", "uploads/spare-parts"))
IMAGE_LIMIT = 5 * 1024 * 1024
IMAGE_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
# shortcut: use five units provisionally until the workshop confirms its threshold.
LOW_STOCK_THRESHOLD = 5


class SparePart(Base):
    __tablename__ = "spare_parts"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    stock_quantity: Mapped[int]
    image_url: Mapped[str | None] = mapped_column(String(2048))
    active: Mapped[bool] = mapped_column(server_default=true())

    @property
    def availability_status(self) -> str:
        if self.stock_quantity == 0:
            return "out_of_stock"
        return "low_stock" if self.stock_quantity <= LOW_STOCK_THRESHOLD else "available"


class InventoryLog(Base):
    __tablename__ = "inventory_logs"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    spare_part_id: Mapped[int] = mapped_column(ForeignKey("spare_parts.id"), index=True)
    changed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    old_quantity: Mapped[int]
    new_quantity: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    category: Category
    description: Description | None = None
    price: Price
    stock_quantity: Quantity
    image_url: ImageUrl | None = None


class PartChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    category: Category | None = None
    description: Description | None = None
    price: Price | None = None
    stock_quantity: Quantity | None = None
    image_url: ImageUrl | None = None


class PartView(PartInput):
    model_config = ConfigDict(from_attributes=True)
    id: int
    active: bool
    availability_status: str


class LogView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    spare_part_id: int
    changed_by: int
    action: str
    old_quantity: int
    new_quantity: int
    created_at: datetime


@router.post("/admin/spare-part-images", status_code=201)
async def upload_part_image(request: Request, admin: Admin):
    media_type = request.headers.get("content-type")
    if media_type not in IMAGE_TYPES.values():
        raise HTTPException(415, "Choose a JPEG, PNG, or WebP image")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > IMAGE_LIMIT:
            raise HTTPException(413, "Image must be 5 MB or smaller")
        data.extend(chunk)
    if data.startswith(b"\xff\xd8\xff"):
        extension = "jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = "png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        extension = "webp"
    else:
        raise HTTPException(415, "Choose a JPEG, PNG, or WebP image")
    if media_type != IMAGE_TYPES[extension]:
        raise HTTPException(415, "Image content does not match its format")
    filename = f"{sha256(data).hexdigest()}.{extension}"
    await run_in_threadpool(store_part_image, filename, data)
    return {"image_url": f"{IMAGE_URL_PREFIX}{filename}"}


def store_part_image(filename: str, data: bytearray):
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=IMAGE_DIR, delete=False) as pending:
            temporary = Path(pending.name)
            pending.write(data)
        temporary.replace(IMAGE_DIR / filename)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@router.get("/spare-part-images/{filename}")
def part_image(filename: str):
    if not re.fullmatch(IMAGE_FILENAME, filename):
        raise HTTPException(404, "Image not found")
    image = IMAGE_DIR / filename
    if not image.is_file():
        raise HTTPException(404, "Image not found")
    return FileResponse(image, media_type=IMAGE_TYPES[image.suffix[1:]],
                        headers={"X-Content-Type-Options": "nosniff"})


@router.get("/spare-parts", response_model=list[PartView])
def browse_parts(db: Db, search: str = Query("", max_length=150),
                 category: str = Query("", max_length=100)):
    query = select(SparePart).where(SparePart.active.is_(True))
    if search:
        query = query.where(SparePart.name.contains(search, autoescape=True))
    if category:
        query = query.where(SparePart.category == category)
    return db.scalars(query.order_by(SparePart.id)).all()


@router.get("/spare-parts/{part_id}", response_model=PartView)
def part_detail(part_id: int, db: Db):
    part = db.get(SparePart, part_id)
    if part is None or not part.active:
        raise HTTPException(404, "Spare part not found")
    return part


@router.get("/admin/spare-parts", response_model=list[PartView])
def list_inventory(db: Db, admin: Admin):
    return db.scalars(select(SparePart).order_by(SparePart.id)).all()


@router.post("/admin/spare-parts", response_model=PartView, status_code=201)
def create_part(data: PartInput, db: Db, admin: Admin):
    part = add_part(data, db, admin.id)
    db.commit()
    db.refresh(part)
    return part


@router.post("/admin/spare-parts/bulk", response_model=list[PartView], status_code=201)
def create_parts(data: Annotated[list[PartInput], Field(min_length=1, max_length=20)],
                 db: Db, admin: Admin):
    parts = [add_part(item, db, admin.id) for item in data]
    db.commit()
    return parts


def add_part(data: PartInput, db: Db, admin_id: int):
    values = data.model_dump()
    if data.image_url is not None:
        values["image_url"] = str(data.image_url)
    part = SparePart(**values)
    db.add(part)
    db.flush()
    db.add(InventoryLog(spare_part_id=part.id, changed_by=admin_id,
                        action="created", old_quantity=0, new_quantity=part.stock_quantity))
    return part


@router.patch("/admin/spare-parts/{part_id}", response_model=PartView)
def update_part(part_id: int, data: PartChange, db: Db, admin: Admin):
    values = data.model_dump(exclude_unset=True)
    if any(key in values and values[key] is None
           for key in ("name", "category", "price", "stock_quantity")):
        raise HTTPException(422, "Name, category, price and stock cannot be null")
    part = db.get(SparePart, part_id, with_for_update=True)
    if part is None or not part.active:
        raise HTTPException(404, "Spare part not found")
    old_quantity = part.stock_quantity
    if data.image_url is not None:
        values["image_url"] = str(data.image_url)
    for key, value in values.items():
        setattr(part, key, value)
    if part.stock_quantity != old_quantity:
        db.add(InventoryLog(spare_part_id=part.id, changed_by=admin.id, action="adjusted",
                            old_quantity=old_quantity, new_quantity=part.stock_quantity))
    db.commit()
    db.refresh(part)
    return part


@router.delete("/admin/spare-parts/{part_id}", status_code=204)
def deactivate_part(part_id: int, db: Db, admin: Admin):
    part = db.get(SparePart, part_id, with_for_update=True)
    if part is None:
        raise HTTPException(404, "Spare part not found")
    if part.active:
        part.active = False
        db.add(InventoryLog(spare_part_id=part.id, changed_by=admin.id, action="deactivated",
                            old_quantity=part.stock_quantity, new_quantity=part.stock_quantity))
        db.commit()
    return Response(status_code=204)


@router.get("/admin/inventory-logs", response_model=list[LogView])
def inventory_logs(db: Db, admin: Admin):
    return db.scalars(select(InventoryLog).order_by(InventoryLog.id.desc())).all()
