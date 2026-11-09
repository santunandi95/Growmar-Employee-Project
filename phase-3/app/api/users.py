"""User administration endpoints (Task 13 — ADMIN only)."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import conflict, invalid, not_found
from app.core.security import VALID_ROLES, hash_password, require_role
from app.models.hr import Employee, User

router = APIRouter(
    prefix="/users",
    tags=["Users"],
    dependencies=[Depends(require_role("ADMIN", strict=True))],
)


class UserCreateIn(BaseModel):
    employee_id: str
    username: str
    role: str = "EMPLOYEE"
    password: str | None = None
    is_active: bool = True


class UserPatchIn(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    password: str | None = None


def _user_dict(u: User) -> dict:
    return {
        "user_id": u.user_id,
        "employee_id": u.employee_id,
        "username": u.username,
        "role": u.role,
        "is_active": u.is_active,
        "mfa_enabled": u.mfa_enabled,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
    }


@router.get("", summary="List user accounts (ADMIN only)")
def list_users(
    role: str | None = None,
    is_active: bool | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = select(User).order_by(User.user_id)
    if role:
        q = q.where(User.role == role.upper())
    if is_active is not None:
        q = q.where(User.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list(db.scalars(q.offset((page - 1) * size).limit(size)))
    return {
        "items": [_user_dict(u) for u in rows],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total else 0,
    }


@router.post("", status_code=201, summary="Create a user account with bcrypt-hashed password (ADMIN only)")
def create_user(body: UserCreateIn, db: Session = Depends(get_db)):
    role = body.role.strip().upper()
    if role not in VALID_ROLES:
        raise invalid("role", f"must be one of {', '.join(sorted(VALID_ROLES))}")
    if db.get(Employee, body.employee_id) is None:
        raise invalid("employee_id", f"Employee {body.employee_id} does not exist")
    if db.scalars(select(User).where(User.username == body.username.strip())).first():
        raise conflict(f"Username {body.username} already exists")

    last = db.scalar(select(func.max(User.user_id)).where(User.user_id.like("U-%")))
    next_no = int(last[2:]) + 1 if last and last[2:].isdigit() else 1
    raw_pw = body.password or f"Zenith#{body.employee_id}"
    u = User(
        user_id=f"U-{next_no:04d}",
        employee_id=body.employee_id,
        username=body.username.strip(),
        role=role,
        password_hash=hash_password(raw_pw),
        is_active=body.is_active,
        mfa_enabled=False,
    )
    db.add(u)
    db.commit()
    return _user_dict(u)


@router.patch("/{user_id}", summary="Update user role, password, or active status (ADMIN only)")
def patch_user(user_id: str, body: UserPatchIn, db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise not_found(f"User {user_id}")
    if body.role is not None:
        role = body.role.strip().upper()
        if role not in VALID_ROLES:
            raise invalid("role", f"must be one of {', '.join(sorted(VALID_ROLES))}")
        u.role = role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.password is not None:
        u.password_hash = hash_password(body.password)
    db.commit()
    return _user_dict(u)
