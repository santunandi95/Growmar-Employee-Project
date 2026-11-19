"""Payroll models — Task 7."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.hr import TimestampMixin


class PayrollRun(Base):
    """One row per payroll period (monthly)."""

    __tablename__ = "payroll_runs"
    __table_args__ = (Index("ix_payroll_runs_period", "period_start"),)

    run_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    pay_date: Mapped[date | None] = mapped_column(Date)
    employees_paid: Mapped[int | None] = mapped_column(Integer)
    total_gross: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    total_deductions: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    total_net: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    total_employer_contributions: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    total_employer_cost: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="DRAFT")
    run_by: Mapped[str | None] = mapped_column(String(20))
    approved_by: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    journal_entry_id: Mapped[str | None] = mapped_column(String(20))
    calculation_version: Mapped[str | None] = mapped_column(String(50))

    items = relationship("PayrollItem", back_populates="run")


class PayrollItem(Base):
    """One row per employee per payroll run — all computed fields."""

    __tablename__ = "payroll_items"
    __table_args__ = (
        Index("ix_payroll_items_run_emp", "run_id", "employee_id"),
        Index("ix_payroll_items_employee", "employee_id"),
        Index("ix_payroll_items_dept_period", "department_id", "period_start"),
    )

    payroll_item_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("payroll_runs.run_id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    department_id: Mapped[str | None] = mapped_column(String(10))
    role_id: Mapped[str | None] = mapped_column(String(10))
    calendar_days: Mapped[int | None] = mapped_column(Integer)
    days_employed: Mapped[int | None] = mapped_column(Integer)
    lop_days: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    payable_days: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    monthly_fixed_gross: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    basic: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    hra: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    conveyance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    medical: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    special_allowance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    earned_fixed_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    overtime_hours_paid: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    overtime_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    variable_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    variable_pay_type: Mapped[str | None] = mapped_column(String(50))
    gross_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    pf_employee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    esi_employee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    professional_tax: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    tds: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    other_deductions: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    total_deductions: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    net_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    pf_employer: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    esi_employer: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    employer_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    calculation_note: Mapped[str | None] = mapped_column(Text)

    run = relationship("PayrollRun", back_populates="items")
    employee = relationship("Employee")


class PayrollAdjustment(Base):
    """Variable pay and other one-off deductions per employee per run (sourced from answer-key)."""

    __tablename__ = "payroll_adjustments"
    __table_args__ = (
        Index("ix_payroll_adj_run_emp", "run_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("payroll_runs.run_id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    variable_pay: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    variable_pay_type: Mapped[str | None] = mapped_column(String(50))
    other_deductions: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
