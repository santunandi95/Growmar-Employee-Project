"""vendors and expenses tables (Task 11)

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vendors",
        sa.Column("vendor_id", sa.String(10), primary_key=True),
        sa.Column("vendor_name", sa.String(200), nullable=False),
        sa.Column("primary_expense_account", sa.String(10), sa.ForeignKey("chart_of_accounts.account_code")),
        sa.Column("payment_terms_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("city", sa.String(100)),
        sa.Column("gst_registration", sa.String(40)),
        sa.Column("is_active", sa.String(1), nullable=False, server_default="Y"),
    )

    op.create_table(
        "expenses",
        sa.Column("expense_id", sa.String(20), primary_key=True),
        sa.Column("expense_date", sa.Date, nullable=False),
        sa.Column("category_account", sa.String(10), sa.ForeignKey("chart_of_accounts.account_code"), nullable=False),
        sa.Column("vendor_id", sa.String(10), sa.ForeignKey("vendors.vendor_id"), nullable=False),
        sa.Column("bill_reference", sa.String(40), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("department_id", sa.String(10), sa.ForeignKey("departments.department_id"), nullable=False),
        sa.Column("amount_excl_gst", sa.Numeric(16, 2), nullable=False),
        sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=False, server_default="18"),
        sa.Column("gst_amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("paid_date", sa.Date),
        sa.Column("status", sa.String(20), nullable=False, server_default="SUBMITTED"),
        sa.Column("payment_mode", sa.String(20)),
        sa.Column("submitted_by", sa.String(20)),
        sa.Column("approved_by", sa.String(20)),
        sa.Column("ledger_entry_id", sa.String(20), sa.ForeignKey("journal_entries.entry_id")),
        sa.Column("payment_ledger_entry_id", sa.String(20), sa.ForeignKey("journal_entries.entry_id")),
        sa.CheckConstraint(
            "amount_excl_gst >= 0 AND gst_amount >= 0 AND total_amount >= 0",
            name="ck_expense_amounts",
        ),
    )
    op.create_index("ix_expenses_vendor", "expenses", ["vendor_id"])
    op.create_index("ix_expenses_status", "expenses", ["status"])
    op.create_index("ix_expenses_date", "expenses", ["expense_date"])


def downgrade() -> None:
    op.drop_table("expenses")
    op.drop_table("vendors")
