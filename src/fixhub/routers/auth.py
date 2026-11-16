from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from fixhub.controllers import auth
from fixhub.database import get_db
from fixhub.models.user import User
from fixhub.models.staff_user import StaffUser

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer()


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> User:
    return auth.current_user(db, credentials.credentials)


def require_staff(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    if db.get(StaffUser, user.id) is None:
        raise HTTPException(status_code=403, detail="Staff access required")
    return user


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class UserResponse(BaseModel):
    id: int
    email: EmailStr


@router.post("/register", response_model=UserResponse, status_code=201)
def register(credentials: Credentials, db: Session = Depends(get_db)):
    return auth.register(db, credentials.email, credentials.password)


@router.post("/login")
def login(credentials: Credentials, db: Session = Depends(get_db)):
    return {"access_token": auth.login(db, credentials.email, credentials.password), "token_type": "bearer"}


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user
