from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import CurrentUser, require_owner_or_hr, require_role
from app.schemas.salary import ComponentOut, RevisionCreate, RevisionOut, SalaryOut
from app.services import salary_service as svc

router = APIRouter(tags=["Salary"])


@router.get("/salary/components", response_model=list[ComponentOut], summary="List salary components")
def components(
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.list_components(db)


@router.get("/employees/{employee_id}/salary", response_model=SalaryOut,
            summary="Pay structure on a date (default: DEMO_TODAY)")
def salary(
    employee_id: str,
    on_date: date | None = None,
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    require_owner_or_hr(user, employee_id)
    return svc.salary_on(db, employee_id, on_date or get_settings().demo_today)


@router.get("/employees/{employee_id}/salary/history", response_model=list[RevisionOut],
            summary="Every salary revision with its reason")
def salary_history(
    employee_id: str,
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    require_owner_or_hr(user, employee_id)
    return svc.history(db, employee_id)


@router.post("/employees/{employee_id}/salary/revisions", response_model=RevisionOut, status_code=201,
             summary="Create a salary revision")
def create_revision(
    employee_id: str,
    body: RevisionCreate,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.revise_salary(db, employee_id, body)
