import os
import re
from datetime import datetime, timedelta, timezone
from secrets import compare_digest
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBasic, HTTPBasicCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import BigInteger, Integer, String, select
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base, get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)
owner_basic = HTTPBasic(auto_error=False, realm="FixHub owner")
hasher = PasswordHasher()
# Verify a hash even when the username does not exist.
dummy_hash = "$argon2id$v=19$m=65536,t=3,p=4$wC98D9HSW+o2Wm494OjNfw$a+XIZqjs86CKxZCQnRmO2zTTKa6EiWgS183WwX6QLws"
Db = Annotated[Session, Depends(get_db)]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(BIGINT(unsigned=True), "mysql")
        .with_variant(Integer, "sqlite"), primary_key=True
    )
    username: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone_number: Mapped[str | None] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class ProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=150, pattern=r"\S")
    email: str = Field(max_length=255, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    phone_number: str | None = None

    @field_validator("phone_number", mode="before")
    @classmethod
    def normalize_phone(cls, value):
        if not isinstance(value, str):
            return value
        if not value.strip():
            return None
        normalized = re.sub(r"[\s().-]", "", value)
        national = normalized.removeprefix("+60").removeprefix("0")
        if len(value) > 30 or not re.fullmatch(r"[1-9][0-9]{7,9}", national):
            raise ValueError("Enter a Malaysian phone number (+60)")
        return f"+60{national}"


class Registration(ProfileFields):
    phone_number: str
    password: str = Field(min_length=12, max_length=128)


class ProfileUpdate(ProfileFields):
    current_password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)
    confirm_password: str = Field(min_length=12, max_length=128)


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    name: str
    email: str
    phone_number: str | None
    role: str


def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret.encode()) < 32:
        raise HTTPException(503, "Authentication secret is not configured")
    return secret


def unauthorized():
    return HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})


@router.post("/register", response_model=Profile, status_code=201)
def register(data: Registration, db: Db):
    return create_user(data, db, role="customer")


def create_user(data: Registration, db: Db, *, role: str):
    user = User(username=data.username.lower(), name=data.name.strip(),
                email=data.email.lower(), password_hash=hasher.hash(data.password),
                phone_number=data.phone_number,
                role=role)
    db.add(user)
    return save_user(db, user)


def save_user(db: Session, user: User):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Username or email is already registered") from exc
    db.refresh(user)
    return user


@router.post("/login")
def login(data: Login, db: Db):
    secret = jwt_secret()
    identifier = data.username.strip().lower()
    field = User.email if "@" in identifier else User.username
    user = db.scalar(select(User).where(field == identifier))
    try:
        valid = hasher.verify(user.password_hash if user else dummy_hash, data.password)
    except (VerificationError, InvalidHashError):
        raise unauthorized() from None
    if not valid or user is None:
        raise unauthorized()
    token = jwt.encode(
        {"sub": str(user.id), "iss": "fixhub", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        secret, algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer", "role": user.role}


def current_user(db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials is None:
        raise unauthorized()
    try:
        claims = jwt.decode(credentials.credentials, jwt_secret(), algorithms=["HS256"],
                            issuer="fixhub", options={"require": ["sub", "exp", "iss"]})
        user_id = int(claims["sub"])
        if not 0 < user_id < 2**64:
            raise ValueError("Invalid user ID")
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized() from None
    user = db.get(User, user_id)
    if user is None or user.role not in {"customer", "admin"}:
        raise unauthorized()
    return user


def require_admin(user: Annotated[User, Depends(current_user)]):
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user


@router.get("/me", response_model=Profile)
def me(user: Annotated[User, Depends(current_user)]):
    return user


@router.put("/me", response_model=Profile)
def update_me(data: ProfileUpdate, db: Db, user: Annotated[User, Depends(current_user)]):
    verify_current_password(db, user, data.current_password)
    user.username = data.username.lower()
    user.name = data.name.strip()
    user.email = data.email.lower()
    if "phone_number" in data.model_fields_set:
        if data.phone_number is None and user.phone_number is not None:
            raise HTTPException(422, "A phone number is required so the workshop can contact you.")
        user.phone_number = data.phone_number
    return save_user(db, user)


@router.post("/me/password", response_model=Profile)
def change_password(data: PasswordChange, db: Db, user: Annotated[User, Depends(current_user)]):
    if data.new_password != data.confirm_password:
        raise HTTPException(422, "New passwords do not match")
    verify_current_password(db, user, data.current_password)
    user.password_hash = hasher.hash(data.new_password)
    return save_user(db, user)


def verify_current_password(db: Session, user: User, password: str):
    db.refresh(user, with_for_update=True)
    try:
        hasher.verify(user.password_hash, password)
    except (VerificationError, InvalidHashError):
        raise HTTPException(403, "Current password is incorrect") from None


def require_owner(credentials: Annotated[HTTPBasicCredentials | None, Depends(owner_basic)]):
    key = os.getenv("ADMIN_REGISTRATION_KEY", "")
    if len(key) != 64 or any(char not in "0123456789abcdef" for char in key):
        raise HTTPException(404, "Not found")
    if credentials is None or not compare_digest(credentials.password.encode(), key.encode()) or credentials.username != "owner":
        raise HTTPException(401, "Owner credentials required", headers={
            "WWW-Authenticate": 'Basic realm="FixHub owner"',
            "Cache-Control": "no-store",
        })


@router.post("/register-admin", response_model=Profile, status_code=201,
             dependencies=[Depends(require_owner)], include_in_schema=False)
def register_admin(data: Registration, db: Db):
    return create_user(data, db, role="admin")
