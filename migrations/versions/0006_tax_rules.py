"""tax rules as data: tax_slabs, tax_parameters, statutory_rates, tax_rule_changes (Task 14)

Revision ID: 0006
Revises: 0005

Older databases may hold the three rule tables as untyped staging tables created by the first seed. They are
replaced by typed, dated tables here (the seed reloads the rows).
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for t in ("tax_slabs", "tax_parameters", "statutory_rates"):
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")

    tax_slabs = op.create_table(
        "tax_slabs",
        sa.Column("slab_id", sa.String(20), primary_key=True),
        sa.Column("regime", sa.String(10), nullable=False, server_default="NEW"),
        sa.Column("financial_year", sa.String(12), nullable=False),
        sa.Column("income_from", sa.Numeric(16, 2), nullable=False),
        sa.Column("income_to", sa.Numeric(16, 2)),
        sa.Column("rate_percent", sa.Numeric(7, 2), nullable=False),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("note", sa.Text),
        sa.CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="ck_slab_rate"),
        sa.CheckConstraint("income_to IS NULL OR income_to > income_from", name="ck_slab_range"),
    )
    op.create_index("ix_tax_slabs_effective", "tax_slabs", ["regime", "effective_from"])

    tax_parameters = op.create_table(
        "tax_parameters",
        sa.Column("parameter", sa.String(60), primary_key=True),
        sa.Column("effective_from", sa.Date, primary_key=True, server_default=sa.text("'2025-04-01'")),
        sa.Column("value", sa.Numeric(16, 2), nullable=False),
        sa.Column("note", sa.Text),
    )

    statutory_rates = op.create_table(
        "statutory_rates",
        sa.Column("parameter", sa.String(60), primary_key=True),
        sa.Column("effective_from", sa.Date, primary_key=True),
        sa.Column("value", sa.Numeric(16, 2), nullable=False),
        sa.Column("unit", sa.String(60)),
        sa.Column("note", sa.Text),
    )

    op.create_table(
        "tax_rule_changes",
        sa.Column("change_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("changed_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("changed_by", sa.String(20)),
        sa.Column("table_name", sa.String(30), nullable=False),
        sa.Column("rule_key", sa.String(60), nullable=False),
        sa.Column("field", sa.String(30), nullable=False),
        sa.Column("old_value", sa.String(40)),
        sa.Column("new_value", sa.String(40)),
        sa.Column("reason", sa.Text),
    )

    from scripts.common import convert, load_sheet

    for name, table in (
        ("tax_slabs", tax_slabs),
        ("tax_parameters", tax_parameters),
        ("statutory_rates", statutory_rates),
    ):
        rows = convert(load_sheet(name), table)
        if rows:
            op.bulk_insert(table, rows)


def downgrade() -> None:
    op.drop_table("tax_rule_changes")
    op.drop_table("statutory_rates")
    op.drop_table("tax_parameters")
    op.drop_table("tax_slabs")
