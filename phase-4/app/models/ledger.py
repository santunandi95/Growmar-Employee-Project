"""Double-entry ledger models (Task 9).

Posted journal entries are immutable: an ORM guard below blocks UPDATE/DELETE, and a PostgreSQL
trigger (created together with the tables) blocks them at the database level too.
A mistake is corrected by posting a reversing entry (`reverses_entry_id`), never by editing.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DDL,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class LedgerError(Exception):
    """A rule of double-entry bookkeeping was broken (message is safe to show to the user)."""


class ImmutableEntryError(LedgerError):
    """Someone tried to edit or delete a posted entry."""


class Account(Base):
    """Chart of accounts (47 rows)."""

    __tablename__ = "chart_of_accounts"

    account_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    account_name: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)  # ASSET/LIABILITY/EQUITY/INCOME/EXPENSE
    normal_balance: Mapped[str] = mapped_column(String(6), nullable=False)  # DEBIT / CREDIT
    parent_code: Mapped[str | None] = mapped_column(String(10), ForeignKey("chart_of_accounts.account_code"))
    is_group: Mapped[str] = mapped_column(String(1), nullable=False, default="N")
    statement: Mapped[str | None] = mapped_column(String(30))
    is_active: Mapped[str] = mapped_column(String(1), nullable=False, default="Y")


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint("total_debit = total_credit", name="ck_entry_balanced"),
        Index("ix_journal_entries_date", "entry_date"),
        Index("ix_journal_entries_source", "source_type", "source_id"),
        Index("ix_journal_entries_period", "posting_period"),
    )

    entry_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    posting_period: Mapped[str] = mapped_column(String(7), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(10), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="POSTED")
    total_debit: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    total_credit: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    reversal_of_source_id: Mapped[str | None] = mapped_column(String(30))
    reverses_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.entry_id"))
    created_by: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime | None] = mapped_column(DateTime)

    lines = relationship("JournalLine", back_populates="entry", order_by="JournalLine.line_no")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0", name="ck_line_non_negative"),
        CheckConstraint("(debit = 0) OR (credit = 0)", name="ck_line_one_side"),
        Index("ix_journal_lines_entry", "entry_id"),
        Index("ix_journal_lines_account", "account_code"),
        Index("ix_journal_lines_cc_account", "cost_center_department_id", "account_code"),
    )

    line_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    entry_id: Mapped[str] = mapped_column(ForeignKey("journal_entries.entry_id"), nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    account_code: Mapped[str] = mapped_column(ForeignKey("chart_of_accounts.account_code"), nullable=False)
    debit: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    cost_center_department_id: Mapped[str | None] = mapped_column(ForeignKey("departments.department_id"))
    line_description: Mapped[str | None] = mapped_column(Text)

    entry = relationship("JournalEntry", back_populates="lines")


# ── Immutability, layer 1: ORM guard ─────────────────────────────────────────
def _refuse_change(mapper, connection, target):
    raise ImmutableEntryError(
        "Posted journal entries cannot be edited or deleted. Post a reversing entry instead "
        "(POST /ledger/journal-entries/{id}/reverse)."
    )


for _model in (JournalEntry, JournalLine):
    event.listen(_model, "before_update", _refuse_change)
    event.listen(_model, "before_delete", _refuse_change)

# ── Immutability, layer 2: database trigger (also created by migration 0004) ──
IMMUTABLE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION forbid_posted_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Posted journal rows are immutable: post a reversing entry instead';
END;
$$ LANGUAGE plpgsql;
"""


def immutable_trigger_sql(table: str) -> str:
    return (
        f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION forbid_posted_change();"
    )


for _model, _tbl in ((JournalEntry, "journal_entries"), (JournalLine, "journal_lines")):
    event.listen(_model.__table__, "after_create", DDL(IMMUTABLE_FUNCTION_SQL))
    event.listen(_model.__table__, "after_create", DDL(immutable_trigger_sql(_tbl)))
