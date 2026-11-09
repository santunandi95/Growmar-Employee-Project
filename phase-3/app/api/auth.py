"""Login, refresh, and 'who am I' endpoints (Tasks 8 & 13)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    CurrentUser,
    _decode_and_load_user,
    authenticate,
    create_access_token,
    create_refresh_token,
    get_current_user,
)
from app.models.hr import Employee

router = APIRouter(prefix="/auth", tags=["Auth"])


class LoginIn(BaseModel):
    username: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


@router.post("/login", summary="Exchange work email + password for a 30-minute JWT bearer token")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = authenticate(db, body.username.strip(), body.password)
    token, expires_in = create_access_token(user)
    refresh = create_refresh_token(user)
    return {
        "access_token": token,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user_id": user.user_id,
        "employee_id": user.employee_id,
        "role": user.role,
    }


@router.post("/refresh", summary="Exchange a valid refresh token for a new access + refresh token pair")
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    user = _decode_and_load_user(body.refresh_token, db, expected_type="refresh")
    token, expires_in = create_access_token(user)
    new_refresh = create_refresh_token(user)
    return {
        "access_token": token,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


@router.get("/me", summary="Who is logged in")
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    emp = db.get(Employee, user.employee_id)
    return {
        "user_id": user.user_id,
        "employee_id": user.employee_id,
        "role": user.role,
        "full_name": emp.full_name if emp else None,
        "work_email": emp.work_email if emp else None,
    }
