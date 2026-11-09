from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user, require_owner_or_hr, require_role
from app.schemas.hr import (
    AssignmentOut,
    DepartmentOut,
    EmployeeCreate,
    EmployeeOut,
    EmployeeSummary,
    EmployeeUpdate,
    Page,
    RoleOut,
)
from app.services import hr_service as svc

router = APIRouter()


@router.get("/employees", response_model=Page[EmployeeSummary], tags=["Employees"], summary="List employees")
def list_employees(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    sort: str | None = None,
    q: str | None = None,
    department_id: str | None = None,
    role_id: str | None = None,
    employment_status: str | None = None,
    work_location: str | None = None,
    work_mode: str | None = None,
    manager_id: str | None = None,
    hire_date_from: date | None = None,
    hire_date_to: date | None = None,
    is_active: bool | None = None,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.list_employees(
        db, page=page, size=size, sort=sort, q=q, department_id=department_id, role_id=role_id,
        employment_status=employment_status, work_location=work_location, work_mode=work_mode,
        manager_id=manager_id, hire_date_from=hire_date_from, hire_date_to=hire_date_to, is_active=is_active,
    )


@router.post("/employees", response_model=EmployeeOut, status_code=201, tags=["Employees"], summary="Create employee")
def create_employee(
    body: EmployeeCreate,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.create_employee(db, body)


@router.get("/employees/me", response_model=EmployeeOut, tags=["Employees"], summary="Get my own employee record")
def get_my_employee(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return svc.get_employee(db, user.employee_id)


@router.get("/employees/{employee_id}", response_model=EmployeeOut, tags=["Employees"], summary="Get employee")
def get_employee(
    employee_id: str,
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    require_owner_or_hr(user, employee_id)
    return svc.get_employee(db, employee_id)


@router.patch("/employees/{employee_id}", response_model=EmployeeOut, tags=["Employees"], summary="Update employee")
def update_employee(
    employee_id: str,
    body: EmployeeUpdate,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.update_employee(db, employee_id, body)


@router.delete("/employees/{employee_id}", status_code=204, tags=["Employees"], summary="Soft-delete employee")
def delete_employee(
    employee_id: str,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    svc.deactivate_employee(db, employee_id)
    return Response(status_code=204)


@router.get("/employees/{employee_id}/team", response_model=Page[EmployeeSummary], tags=["Employees"],
            summary="Direct reports of an employee")
def team(
    employee_id: str,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    include_left: bool = False,
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    require_owner_or_hr(user, employee_id)
    return svc.team_of(db, employee_id, page, size, include_left)


@router.get("/employees/{employee_id}/assignments", response_model=list[AssignmentOut], tags=["Employees"],
            summary="Role/department/manager history")
def assignments(
    employee_id: str,
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    require_owner_or_hr(user, employee_id)
    return svc.assignments_of(db, employee_id)


@router.get("/departments", response_model=list[DepartmentOut], tags=["Organisation"], summary="List departments")
def departments(
    _user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    return svc.list_departments(db)


@router.get("/departments/{department_id}", response_model=DepartmentOut, tags=["Organisation"],
            summary="Get department")
def department(
    department_id: str,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    return svc.get_department(db, department_id)


@router.get("/departments/{department_id}/employees", response_model=Page[EmployeeSummary], tags=["Organisation"],
            summary="Employees of a department")
def department_employees(
    department_id: str,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    return svc.department_employees(db, department_id, page, size)


@router.get("/roles", response_model=list[RoleOut], tags=["Organisation"], summary="List roles")
def roles(
    department_id: str | None = None,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    return svc.list_roles(db, department_id)
