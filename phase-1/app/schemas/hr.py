from datetime import date
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

from app.core.config import get_settings

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int
    pages: int


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    department_id: str
    department_name: str
    cost_center: str
    description: str | None = None
    is_active: bool


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    role_id: str
    department_id: str
    role_title: str
    level: int
    grade: str | None = None
    overtime_eligible: str
    band_year: int | None = None


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    employee_id: str
    first_name: str
    last_name: str
    full_name: str
    work_email: str
    gender: str | None = None
    date_of_birth: date | None = None
    hire_date: date
    exit_date: date | None = None
    employment_status: str
    employment_type: str | None = None
    department_id: str
    role_id: str
    manager_id: str | None = None
    work_location: str | None = None
    work_mode: str | None = None
    highest_education: str | None = None
    prior_experience_years: Decimal | None = None
    career_gap_months: int | None = None
    commute_distance_km: Decimal | None = None
    pf_applicable: str | None = None
    esi_applicable: str | None = None
    notice_period_days: int | None = None
    resignation_date: date | None = None
    exit_type: str | None = None
    exit_reason: str | None = None
    is_active: bool


class EmployeeSummary(BaseModel):
    """List shape: no sensitive fields (date of birth, gender, education, commute...)."""

    model_config = ConfigDict(from_attributes=True)
    employee_id: str
    first_name: str
    last_name: str
    full_name: str
    work_email: str
    hire_date: date
    exit_date: date | None = None
    employment_status: str
    employment_type: str | None = None
    department_id: str
    role_id: str
    manager_id: str | None = None
    work_location: str | None = None
    work_mode: str | None = None
    is_active: bool


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    assignment_id: str
    employee_id: str
    effective_from: date
    effective_to: date | None = None
    department_id: str
    role_id: str
    job_level: int | None = None
    manager_id: str | None = None
    change_reason: str | None = None


def _check_hire_date(v: date | None) -> date | None:
    if v is not None and v > get_settings().demo_today:
        raise ValueError("hire_date cannot be after today")
    return v


def _check_name(v: str | None) -> str | None:
    if v is not None:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
    return v


class EmployeeCreate(BaseModel):
    first_name: str
    last_name: str
    work_email: EmailStr
    hire_date: date
    department_id: str
    role_id: str
    manager_id: str | None = None
    employment_status: str = "Active"
    employment_type: str | None = "Permanent"
    gender: str | None = None
    date_of_birth: date | None = None
    work_location: str | None = None
    work_mode: str | None = None
    pf_applicable: str | None = None
    esi_applicable: str | None = None

    _names = field_validator("first_name", "last_name")(_check_name)
    _hire = field_validator("hire_date")(_check_hire_date)


class EmployeeUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    work_email: EmailStr | None = None
    hire_date: date | None = None
    exit_date: date | None = None
    department_id: str | None = None
    role_id: str | None = None
    manager_id: str | None = None
    employment_status: str | None = None
    employment_type: str | None = None
    work_location: str | None = None
    work_mode: str | None = None

    _names = field_validator("first_name", "last_name")(_check_name)
    _hire = field_validator("hire_date")(_check_hire_date)
