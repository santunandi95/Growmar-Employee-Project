"""Attendance, holiday and leave models — Task 6."""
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
from app.models.hr import TimestampMixin


class Holiday(Base):
    """Company holiday calendar."""

    __tablename__ = "holidays"

    holiday_date: Mapped[date] = mapped_column(Date, primary_key=True)
    holiday_name: Mapped[str] = mapped_column(String(200), nullable=False)
    holiday_type: Mapped[str | None] = mapped_column(String(50))
    weekday: Mapped[str | None] = mapped_column(String(15))
    falls_on_weekend: Mapped[str | None] = mapped_column(String(1))
    calendar_note: Mapped[str | None] = mapped_column(Text)


class LeaveType(Base):
    """Master table of leave types (CL, SL, EL, ML, BL, LOP)."""

    __tablename__ = "leave_types"

    leave_type_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    leave_type_name: Mapped[str] = mapped_column(String(100), nullable=False)
    pay_type: Mapped[str] = mapped_column(String(10), nullable=False)  # Paid / Unpaid
    annual_quota_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prorated_for_joiners: Mapped[str | None] = mapped_column(String(1))
    carry_forward_allowed: Mapped[str | None] = mapped_column(String(1))
    max_carry_forward_days: Mapped[int | None] = mapped_column(Integer)
    policy_note: Mapped[str | None] = mapped_column(Text)


class LeaveRequest(Base):
    """One row per leave application; tracks state flow: pending → approved/rejected/cancelled."""

    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_leave_request_dates"),
        Index("ix_leave_requests_employee", "employee_id"),
        Index("ix_leave_requests_status", "status"),
    )

    leave_request_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    leave_type_code: Mapped[str] = mapped_column(ForeignKey("leave_types.leave_type_code"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending/approved/rejected/cancelled
    applied_on: Mapped[date | None] = mapped_column(Date)
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("employees.employee_id"))
    decided_on: Mapped[date | None] = mapped_column(Date)

    employee = relationship("Employee", foreign_keys=[employee_id])
    approver = relationship("Employee", foreign_keys=[approver_id])
    leave_type = relationship("LeaveType")


class LeaveBalance(Base):
    """Snapshot of leave balance as of a date for an employee."""

    __tablename__ = "leave_balances"
    __table_args__ = (
        UniqueConstraint("employee_id", "financial_year", name="uq_leave_balance_emp_fy"),
    )

    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    financial_year: Mapped[str] = mapped_column(String(15), primary_key=True)
    cl_entitlement: Mapped[int | None] = mapped_column(Integer)
    cl_used: Mapped[int | None] = mapped_column(Integer)
    cl_balance: Mapped[int | None] = mapped_column(Integer)
    sl_entitlement: Mapped[int | None] = mapped_column(Integer)
    sl_used: Mapped[int | None] = mapped_column(Integer)
    sl_balance: Mapped[int | None] = mapped_column(Integer)
    el_used_fy: Mapped[int | None] = mapped_column(Integer)
    el_balance: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    pending_days: Mapped[int | None] = mapped_column(Integer)

    employee = relationship("Employee")


class Attendance(Base):
    """Daily attendance record per employee."""

    __tablename__ = "attendance"
    __table_args__ = (
        Index("ix_attendance_employee_date", "employee_id", "attendance_date"),
        Index("ix_attendance_date", "attendance_date"),
        Index("ix_attendance_dept_status_date", "department_id", "status", "attendance_date"),
    )

    attendance_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False)
    weekday: Mapped[str | None] = mapped_column(String(15))
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    leave_type_code: Mapped[str | None] = mapped_column(String(10))
    check_in: Mapped[str | None] = mapped_column(String(20))
    check_out: Mapped[str | None] = mapped_column(String(20))
    hours_worked: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    overtime_hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    late_flag: Mapped[str | None] = mapped_column(String(10))
    source: Mapped[str | None] = mapped_column(String(30))
    data_quality_flag: Mapped[str | None] = mapped_column(String(30))
    department_id: Mapped[str | None] = mapped_column(String(10))

    employee = relationship("Employee")
