from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.hr import TimestampMixin


class SalaryComponent(TimestampMixin, Base):
    __tablename__ = "salary_components"

    component_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    component_name: Mapped[str] = mapped_column(String(100), nullable=False)
    component_type: Mapped[str] = mapped_column(String(30), nullable=False)
    taxable: Mapped[str | None] = mapped_column(String(1))
    calculation_rule: Mapped[str | None] = mapped_column(Text)
    is_fixed: Mapped[str | None] = mapped_column(String(1))


class SalaryRevision(TimestampMixin, Base):
    __tablename__ = "salary_revisions"
    __table_args__ = (Index("ix_salary_revisions_employee_from", "employee_id", "effective_from"),)

    revision_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    revision_reason: Mapped[str] = mapped_column(String(100), nullable=False)
    previous_annual_fixed: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))  # empty for joining pay
    new_annual_fixed: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    pct_change: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))  # empty for joining pay
    role_id_after: Mapped[str | None] = mapped_column(ForeignKey("roles.role_id"))
    approved_by: Mapped[str | None] = mapped_column(String(20))  # empty for joining pay


class SalaryStructure(TimestampMixin, Base):
    """One row per component per revision, valid from effective_from to effective_to (inclusive)."""

    __tablename__ = "salary_structures"
    __table_args__ = (
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from - 1", name="ck_structure_dates"),
        CheckConstraint("monthly_amount >= 0", name="ck_structure_amount"),
        Index("ix_salary_structures_employee_from", "employee_id", "effective_from"),
    )

    structure_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), nullable=False)
    component_id: Mapped[str] = mapped_column(ForeignKey("salary_components.component_id"), nullable=False)
    component_name: Mapped[str] = mapped_column(String(100), nullable=False)
    component_type: Mapped[str] = mapped_column(String(30), nullable=False)
    monthly_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)  # empty = still current; day before effective_from = superseded the same day
    revision_id: Mapped[str] = mapped_column(ForeignKey("salary_revisions.revision_id"), nullable=False)
