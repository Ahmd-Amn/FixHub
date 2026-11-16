from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from fixhub.models import Base


class User(Base):
    __tablename__ = "fixhub_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
