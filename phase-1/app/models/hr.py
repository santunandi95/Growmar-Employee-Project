from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true", default=True)


class Department(TimestampMixin, Base):
    __tablename__ = "departments"

    department_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    department_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    cost_center: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    employees = relationship("Employee", back_populates="department")


class Role(TimestampMixin, Base):
    __tablename__ = "roles"

    role_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"), nullable=False, index=True)
    role_title: Mapped[str] = mapped_column(String(150), nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(100))
    band_min_annual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    band_mid_annual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    band_max_annual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    overtime_eligible: Mapped[str] = mapped_column(String(1), nullable=False, default="N")
    band_year: Mapped[int | None] = mapped_column(Integer)


class Employee(TimestampMixin, Base):
    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("work_email", name="uq_employees_work_email"),
        CheckConstraint("exit_date IS NULL OR exit_date >= hire_date", name="ck_employees_exit_after_hire"),
        Index("ix_employees_full_name", "full_name"),
    )

    employee_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    work_email: Mapped[str] = mapped_column(String(200), nullable=False)
    gender: Mapped[str | None] = mapped_column(String(20))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    hire_date: Mapped[date] = mapped_column(Date, nullable=False)
    exit_date: Mapped[date | None] = mapped_column(Date)
    employment_status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    employment_type: Mapped[str | None] = mapped_column(String(30))
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"), nullable=False, index=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.role_id"), nullable=False, index=True)
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.employee_id"), index=True)
    work_location: Mapped[str | None] = mapped_column(String(100))
    work_mode: Mapped[str | None] = mapped_column(String(30))
    highest_education: Mapped[str | None] = mapped_column(String(100))
    prior_experience_years: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    career_gap_months: Mapped[int | None] = mapped_column(Integer)
    commute_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    pf_applicable: Mapped[str | None] = mapped_column(String(1))
    esi_applicable: Mapped[str | None] = mapped_column(String(1))
    notice_period_days: Mapped[int | None] = mapped_column(Integer)
    resignation_date: Mapped[date | None] = mapped_column(Date)
    exit_type: Mapped[str | None] = mapped_column(String(50))
    exit_reason: Mapped[str | None] = mapped_column(String(100))

    department = relationship("Department", back_populates="employees")
    role = relationship("Role")
    manager = relationship("Employee", remote_side=[employee_id], back_populates="reports")
    reports = relationship("Employee", back_populates="manager")


class EmployeeAssignment(TimestampMixin, Base):
    __tablename__ = "employee_assignments"
    __table_args__ = (
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_assignment_dates"),
    )

    assignment_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False, index=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"), nullable=False)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.role_id"), nullable=False)
    job_level: Mapped[int | None] = mapped_column(Integer)
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.employee_id"))
    change_reason: Mapped[str | None] = mapped_column(String(100))


class User(TimestampMixin, Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(100))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_login_at: Mapped[date | None] = mapped_column(Date)
