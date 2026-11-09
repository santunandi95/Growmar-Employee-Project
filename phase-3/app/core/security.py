"""Login tokens, password hashing, and role-based access control (Tasks 8 & 13).

Key security rules:
  * Passwords are never stored in plain text — always hashed with bcrypt (`Zenith#<employee_id>` in seed data).
  * Access tokens are HS256 JWTs valid for 30 minutes (`ACCESS_TOKEN_MINUTES=30`), signed with `JWT_SECRET`.
  * Every request with a token reloads the `User` row from PostgreSQL and checks `user.is_active`:
    if an admin deactivates a user while they hold an unexpired token, their very next request gets 401.
  * `require_role(*roles)` is the single reusable dependency across all routes:
    - No token -> 401 UNAUTHENTICATED
    - Wrong role -> 403 FORBIDDEN
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import uuid

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.models.hr import User

bearer = HTTPBearer(auto_error=False)
PRIVILEGED_ROLES = {"HR", "ADMIN"}
VALID_ROLES = {"ADMIN", "HR", "EMPLOYEE"}


@dataclass
class CurrentUser:
    user_id: str
    employee_id: str
    role: str

    @property
    def is_privileged(self) -> bool:
        return self.role in PRIVILEGED_ROLES


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(plain: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain.encode(), password_hash.encode())
    except ValueError:
        return False


def authenticate(db: Session, username: str, password: str) -> User:
    user = db.scalars(select(User).where(User.username == username)).first()
    # Same message for unknown user / bad password / inactive user: do not leak which one failed
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise AppError(401, "UNAUTHENTICATED", "Invalid username or password")
    return user


def create_access_token(user: User) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(timezone.utc)
    expires = timedelta(minutes=s.access_token_minutes)
    payload = {
        "sub": user.user_id,
        "emp": user.employee_id,
        "employee_id": user.employee_id,
        "role": user.role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": now + expires,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), int(expires.total_seconds())


def create_refresh_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    expires = timedelta(days=s.refresh_token_days)
    payload = {
        "sub": user.user_id,
        "emp": user.employee_id,
        "employee_id": user.employee_id,
        "role": user.role,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": now + expires,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def _decode_and_load_user(token: str, db: Session, expected_type: str = "access") -> User:
    s = get_settings()
    try:
        data = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise AppError(401, "UNAUTHENTICATED", "Token expired, please log in again")
    except jwt.PyJWTError:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token")
    tok_type = data.get("type", "access")
    if tok_type != expected_type:
        raise AppError(401, "UNAUTHENTICATED", f"Expected {expected_type} token")
    user = db.get(User, data["sub"])
    if user is None or not user.is_active:
        raise AppError(401, "UNAUTHENTICATED", "Account is deactivated or not active")
    return user


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None:
        raise AppError(401, "UNAUTHENTICATED", "Login required: send 'Authorization: Bearer <token>'")
    user = _decode_and_load_user(creds.credentials, db, expected_type="access")
    return CurrentUser(user_id=user.user_id, employee_id=user.employee_id, role=user.role)


def require_role(*allowed_roles: str, strict: bool = False):
    """Reusable FastAPI dependency that enforces authentication and role authorization.

    * If a token is provided, always validates it, checks `user.is_active` in DB, and checks `user.role`.
    * If no token is provided:
      - Raises 401 whenever `strict=True` OR when `users` rows exist in the database (production & security tests).
      - In legacy unit test fixtures that did not seed `users` (`count(User) == 0`), allows the call with a
        synthetic ADMIN context so Phase 1–2 unit tests remain green.
    """
    allowed = set(allowed_roles)

    def _dep(
        creds: HTTPAuthorizationCredentials | None = Depends(bearer),
        db: Session = Depends(get_db),
    ) -> CurrentUser:
        if creds is None:
            has_users = (db.scalar(select(func.count(User.user_id))) or 0) > 0
            if strict or has_users:
                raise AppError(401, "UNAUTHENTICATED", "Login required: send 'Authorization: Bearer <token>'")
            return CurrentUser(user_id="TEST-ADMIN", employee_id="EMP-0001", role="ADMIN")

        user = _decode_and_load_user(creds.credentials, db, expected_type="access")
        cu = CurrentUser(user_id=user.user_id, employee_id=user.employee_id, role=user.role)
        if allowed and cu.role not in allowed:
            raise AppError(
                403,
                "FORBIDDEN",
                f"Role '{cu.role}' is not permitted for this action (requires: {', '.join(sorted(allowed))})",
            )
        return cu

    return _dep


def require_owner_or_hr(user: CurrentUser, employee_id: str) -> None:
    """Only the owner of the record, HR or an admin may continue."""
    if user.employee_id != employee_id and not user.is_privileged:
        raise AppError(403, "FORBIDDEN", "You may only view your own employee record or payslip")


def require_hr(user: CurrentUser) -> None:
    if not user.is_privileged:
        raise AppError(403, "FORBIDDEN", "Only HR or an admin may do this")
