import re
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, HttpUrl, StringConstraints, field_validator
from sqlalchemy import ForeignKey, SmallInteger, String, select
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.routers.auth import Db, User
from app.routers.bookings import Admin

router = APIRouter()
PHONE_PATTERN = r"\+[1-9][0-9]{6,14}"
Phone = Annotated[str, StringConstraints(pattern=f"^{PHONE_PATTERN}$")]


class WorkshopContact(Base):
    __tablename__ = "workshop_contact"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    admin_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    whatsapp: Mapped[str | None] = mapped_column(String(16))
    instagram: Mapped[str | None] = mapped_column(String(2083))
    facebook: Mapped[str | None] = mapped_column(String(2083))
    website: Mapped[str | None] = mapped_column(String(2083))


class ContactSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    whatsapp: Phone | None = None
    instagram: HttpUrl | None = None
    facebook: HttpUrl | None = None
    website: HttpUrl | None = None


class PublicContact(ContactSettings):
    phone_number: Phone | None = None


class ContactUpdate(ContactSettings):
    @field_validator("whatsapp", mode="before")
    @classmethod
    def normalize_whatsapp(cls, value):
        if not isinstance(value, str) or not value.strip():
            return None if isinstance(value, str) else value
        digits = re.sub(r"[^0-9]", "", value)
        if value.lstrip().startswith("+"):
            digits = digits.removeprefix("60")
        national = digits.removeprefix("0")
        if not re.fullmatch(r"[1-9][0-9]{7,9}", national):
            raise ValueError("Enter a Malaysian WhatsApp phone number")
        return f"+60{national}"


def admin_phone(db: Db, contact: WorkshopContact | None):
    query = select(User.phone_number).where(User.role == "admin")
    if contact and contact.admin_user_id is not None:
        query = query.where(User.id == contact.admin_user_id)
    phone = db.scalar(query.order_by(User.id).limit(1))
    return phone if phone and re.fullmatch(PHONE_PATTERN, phone) else None


@router.get("/api/workshop-contact", response_model=PublicContact)
def read_contact(db: Db):
    contact = db.get(WorkshopContact, 1)
    settings = ContactSettings.model_validate(contact) if contact else ContactSettings()
    return PublicContact(phone_number=admin_phone(db, contact), **settings.model_dump())


@router.get("/customer/workshop-phone", include_in_schema=False)
def read_phone(db: Db):
    return {"phone": admin_phone(db, db.get(WorkshopContact, 1))}


@router.put("/api/admin/workshop-contact", response_model=ContactSettings)
def save_contact(data: ContactUpdate, db: Db, admin: Admin):
    contact = db.get(WorkshopContact, 1, with_for_update=True)
    if contact is None:
        raise HTTPException(503, "Apply the workshop contact settings migration first.")
    if contact.admin_user_id is None:
        contact.admin_user_id = db.scalar(select(User.id).where(User.role == "admin").order_by(User.id).limit(1))
    for name, value in data.model_dump(mode="json").items():
        setattr(contact, name, value)
    db.commit()
    return data
