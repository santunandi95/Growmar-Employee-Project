"""Tax and statutory rules stored as data (Task 14).

Rules are DATED: every row says from which date it applies (`effective_from`). The payroll engine picks the
latest rule set whose date is on or before the month being paid, so a change made for a new tax year never
alters the maths of an older month.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Integer, Numeric, String, Text, Date, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TaxSlab(Base):
    """One income band of a tax regime (sheet `tax_slabs`, 14 rows). `income_to` empty = no upper limit."""

    __tablename__ = "tax_slabs"

    slab_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    regime: Mapped[str] = mapped_column(String(10), nullable=False, default="NEW")
    financial_year: Mapped[str] = mapped_column(String(12), nullable=False)
    income_from: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    income_to: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class TaxParameter(Base):
    """Single tax numbers: standard_deduction, rebate_threshold_taxable, health_education_cess_percent.

    The sheet has no date column, so rows get the start of the data (2025-04-01) and a new dated row can
    be added later for a later year.
    """

    __tablename__ = "tax_parameters"

    parameter: Mapped[str] = mapped_column(String(60), primary_key=True)
    effective_from: Mapped[date] = mapped_column(
        Date, primary_key=True, server_default=text("'2025-04-01'")
    )
    value: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class StatutoryRate(Base):
    """PF, ESI, professional tax and overtime numbers (sheet `statutory_rates`, 11 rows)."""

    __tablename__ = "statutory_rates"

    parameter: Mapped[str] = mapped_column(String(60), primary_key=True)
    effective_from: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(Text)


class TaxRuleChange(Base):
    """Audit trail: who changed which rule, from what to what, and when (rule changes are never silent)."""

    __tablename__ = "tax_rule_changes"

    change_id: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "postgresql"),
                                           primary_key=True, autoincrement=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False,
                                                 default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    changed_by: Mapped[str | None] = mapped_column(String(20))
    table_name: Mapped[str] = mapped_column(String(30), nullable=False)
    rule_key: Mapped[str] = mapped_column(String(60), nullable=False)
    field: Mapped[str] = mapped_column(String(30), nullable=False)
    old_value: Mapped[str | None] = mapped_column(String(40))
    new_value: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
