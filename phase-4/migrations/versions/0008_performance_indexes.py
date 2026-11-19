"""Add composite indexes for attendance, payroll_items, and journal_lines performance (Task 18)

Revision ID: 0008
Revises: 0007

Adds targeted B-tree composite indexes identified via EXPLAIN ANALYZE:
1. `ix_attendance_dept_status_date` on `attendance (department_id, status, attendance_date)`
2. `ix_payroll_items_dept_period` on `payroll_items (department_id, period_start)`
3. `ix_journal_lines_cc_account` on `journal_lines (cost_center_department_id, account_code)`
4. `ix_journal_entries_period` on `journal_entries (posting_period)`
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_attendance_dept_status_date",
        "attendance",
        ["department_id", "status", "attendance_date"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_payroll_items_dept_period",
        "payroll_items",
        ["department_id", "period_start"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_journal_lines_cc_account",
        "journal_lines",
        ["cost_center_department_id", "account_code"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_journal_entries_period",
        "journal_entries",
        ["posting_period"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_journal_entries_period", table_name="journal_entries", if_exists=True)
    op.drop_index("ix_journal_lines_cc_account", table_name="journal_lines", if_exists=True)
    op.drop_index("ix_payroll_items_dept_period", table_name="payroll_items", if_exists=True)
    op.drop_index("ix_attendance_dept_status_date", table_name="attendance", if_exists=True)
