"""Login tokens and 'who may see what' checks (used first by payslips, Task 8)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.models.hr import User

bearer = HTTPBearer(auto_error=False)
PRIVILEGED_ROLES = {"HR", "ADMIN"}


@dataclass
class CurrentUser:
    user_id: str
    employee_id: str
    role: str

    @property
    def is_privileged(self) -> bool:
        return self.role in PRIVILEGED_ROLES


def verify_password(plain: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain.encode(), password_hash.encode())
    except ValueError:
        return False


def authenticate(db: Session, username: str, password: str) -> User:
    user = db.scalars(select(User).where(User.username == username)).first()
    # same message for unknown user / bad password / inactive user: do not leak which one it was
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise AppError(401, "UNAUTHENTICATED", "Invalid username or password")
    return user


def create_access_token(user: User) -> tuple[str, int]:
    s = get_settings()
    expires = timedelta(minutes=s.access_token_minutes)
    payload = {
        "sub": user.user_id,
        "emp": user.employee_id,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + expires,
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), int(expires.total_seconds())


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None:
        raise AppError(401, "UNAUTHENTICATED", "Login required: send 'Authorization: Bearer <token>'")
    s = get_settings()
    try:
        data = jwt.decode(creds.credentials, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise AppError(401, "UNAUTHENTICATED", "Token expired, please log in again")
    except jwt.PyJWTError:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token")
    user = db.get(User, data["sub"])
    if user is None or not user.is_active:  # a disabled account stops working at once
        raise AppError(401, "UNAUTHENTICATED", "Account is not active")
    return CurrentUser(user_id=user.user_id, employee_id=user.employee_id, role=user.role)


def require_owner_or_hr(user: CurrentUser, employee_id: str) -> None:
    """Only the owner of the record, HR or an admin may continue."""
    if user.employee_id != employee_id and not user.is_privileged:
        raise AppError(403, "FORBIDDEN", "You may only view your own payslip")


def require_hr(user: CurrentUser) -> None:
    if not user.is_privileged:
        raise AppError(403, "FORBIDDEN", "Only HR or an admin may do this")
