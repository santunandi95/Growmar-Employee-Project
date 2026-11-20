import math
import re

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import conflict, invalid, not_found
from app.models.hr import Department, Employee, EmployeeAssignment, Role
from app.schemas.hr import EmployeeCreate, EmployeeUpdate

SORTABLE = {"employee_id", "full_name", "hire_date", "work_email", "department_id", "employment_status"}


def paginate(db: Session, stmt, page: int, size: int):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.limit(size).offset((page - 1) * size)).all()
    return {"items": items, "total": total, "page": page, "size": size, "pages": math.ceil(total / size)}


def get_employee(db: Session, employee_id: str) -> Employee:
    emp = db.get(Employee, employee_id)
    if not emp:
        raise not_found("Employee")
    return emp


def list_employees(db: Session, *, page: int, size: int, sort: str | None, q: str | None, **filters):
    stmt = select(Employee)
    for name in ("department_id", "role_id", "employment_status", "work_location", "work_mode", "manager_id"):
        if filters.get(name):
            stmt = stmt.where(getattr(Employee, name) == filters[name])
    if filters.get("hire_date_from"):
        stmt = stmt.where(Employee.hire_date >= filters["hire_date_from"])
    if filters.get("hire_date_to"):
        stmt = stmt.where(Employee.hire_date <= filters["hire_date_to"])
    if filters.get("is_active") is not None:
        stmt = stmt.where(Employee.is_active == filters["is_active"])
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Employee.employee_id.ilike(like),
                Employee.full_name.ilike(like),
                Employee.work_email.ilike(like),
            )
        )
    field, desc = ("employee_id", False)
    if sort:
        desc = sort.startswith("-")
        field = sort.lstrip("-")
        if field not in SORTABLE:
            raise invalid("sort", f"must be one of {sorted(SORTABLE)}")
    col = getattr(Employee, field)
    stmt = stmt.order_by(col.desc() if desc else col.asc(), Employee.employee_id)
    return paginate(db, stmt, page, size)


def _check_refs(db: Session, department_id=None, role_id=None, manager_id=None):
    if department_id and not db.get(Department, department_id):
        raise invalid("department_id", "unknown department")
    if role_id and not db.get(Role, role_id):
        raise invalid("role_id", "unknown role")
    if manager_id and not db.get(Employee, manager_id):
        raise invalid("manager_id", "unknown employee")


def _next_id(db: Session) -> str:
    last = db.scalar(select(func.max(Employee.employee_id)).where(Employee.employee_id.op("~")(r"^EMP-\d{4}$")))
    n = int(last.split("-")[1]) + 1 if last else 1
    return f"EMP-{n:04d}"


def _commit(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        text = str(exc.orig)
        if "uq_employees_work_email" in text:
            raise conflict("work_email already exists")
        if "ck_employees_exit_after_hire" in text:
            raise invalid("exit_date", "must be on or after hire_date")
        raise conflict("Database constraint violated")


def create_employee(db: Session, data: EmployeeCreate) -> Employee:
    _check_refs(db, data.department_id, data.role_id, data.manager_id)
    values = data.model_dump()
    values["work_email"] = str(data.work_email).lower()
    emp = Employee(employee_id=_next_id(db), full_name=f"{data.first_name} {data.last_name}", **values)
    db.add(emp)
    _commit(db)
    db.refresh(emp)
    return emp


def update_employee(db: Session, employee_id: str, data: EmployeeUpdate) -> Employee:
    emp = get_employee(db, employee_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("manager_id") == employee_id:
        raise invalid("manager_id", "an employee cannot be their own manager")
    _check_refs(db, changes.get("department_id"), changes.get("role_id"), changes.get("manager_id"))
    if "work_email" in changes and changes["work_email"]:
        changes["work_email"] = str(changes["work_email"]).lower()
    for k, v in changes.items():
        setattr(emp, k, v)
    if "first_name" in changes or "last_name" in changes:
        emp.full_name = f"{emp.first_name} {emp.last_name}"
    _commit(db)
    db.refresh(emp)
    return emp


def deactivate_employee(db: Session, employee_id: str) -> None:
    """Soft delete: the row stays (payroll needs history); exit_date is set and is_active turns false."""
    emp = get_employee(db, employee_id)
    emp.is_active = False
    if emp.exit_date is None:
        emp.exit_date = max(get_settings().demo_today, emp.hire_date)
    db.commit()


def team_of(db: Session, employee_id: str, page: int, size: int, include_left: bool = False):
    """Direct reports. People who have left are hidden unless include_left=true."""
    get_employee(db, employee_id)
    stmt = select(Employee).where(Employee.manager_id == employee_id).order_by(Employee.employee_id)
    if not include_left:
        stmt = stmt.where(Employee.is_active.is_(True))
    return paginate(db, stmt, page, size)


def assignments_of(db: Session, employee_id: str):
    get_employee(db, employee_id)
    return db.scalars(
        select(EmployeeAssignment)
        .where(EmployeeAssignment.employee_id == employee_id)
        .order_by(EmployeeAssignment.effective_from)
    ).all()


def list_departments(db: Session):
    return db.scalars(select(Department).order_by(Department.department_id)).all()


def get_department(db: Session, department_id: str) -> Department:
    dept = db.get(Department, department_id)
    if not dept:
        raise not_found("Department")
    return dept


def department_employees(db: Session, department_id: str, page: int, size: int):
    get_department(db, department_id)
    stmt = select(Employee).where(Employee.department_id == department_id).order_by(Employee.employee_id)
    return paginate(db, stmt, page, size)


def list_roles(db: Session, department_id: str | None):
    stmt = select(Role).order_by(Role.role_id)
    if department_id:
        stmt = stmt.where(Role.department_id == department_id)
    return db.scalars(stmt).all()


_ = re
