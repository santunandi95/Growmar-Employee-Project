"""ledger (chart of accounts, journal) and billing (clients, invoices, payments)

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

from app.models.ledger import IMMUTABLE_FUNCTION_SQL, immutable_trigger_sql

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'chart_of_accounts',
        sa.Column('account_code', sa.String(10), primary_key=True),
        sa.Column('account_name', sa.String(100), nullable=False),
        sa.Column('account_type', sa.String(20), nullable=False),
        sa.Column('normal_balance', sa.String(6), nullable=False),
        sa.Column('parent_code', sa.String(10), sa.ForeignKey('chart_of_accounts.account_code')),
        sa.Column('is_group', sa.String(1), nullable=False),
        sa.Column('statement', sa.String(30)),
        sa.Column('is_active', sa.String(1), nullable=False),
    )

    op.create_table(
        'journal_entries',
        sa.Column('entry_id', sa.String(20), primary_key=True),
        sa.Column('entry_date', sa.Date(), nullable=False),
        sa.Column('posting_period', sa.String(7), nullable=False),
        sa.Column('financial_year', sa.String(10), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('source_type', sa.String(30), nullable=False),
        sa.Column('source_id', sa.String(30)),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('total_debit', sa.Numeric(16, 2), nullable=False),
        sa.Column('total_credit', sa.Numeric(16, 2), nullable=False),
        sa.Column('reversal_of_source_id', sa.String(30)),
        sa.Column('reverses_entry_id', sa.String(20), sa.ForeignKey('journal_entries.entry_id')),
        sa.Column('created_by', sa.String(20)),
        sa.Column('created_at', sa.DateTime()),
        sa.CheckConstraint('total_debit = total_credit', name='ck_entry_balanced'),
    )
    op.create_index('ix_journal_entries_date', 'journal_entries', ['entry_date'])
    op.create_index('ix_journal_entries_source', 'journal_entries', ['source_type', 'source_id'])

    op.create_table(
        'journal_lines',
        sa.Column('line_id', sa.String(20), primary_key=True),
        sa.Column('entry_id', sa.String(20), sa.ForeignKey('journal_entries.entry_id'), nullable=False),
        sa.Column('line_no', sa.Integer(), nullable=False),
        sa.Column('account_code', sa.String(10), sa.ForeignKey('chart_of_accounts.account_code'), nullable=False),
        sa.Column('debit', sa.Numeric(16, 2), nullable=False),
        sa.Column('credit', sa.Numeric(16, 2), nullable=False),
        sa.Column('cost_center_department_id', sa.String(10), sa.ForeignKey('departments.department_id')),
        sa.Column('line_description', sa.Text()),
        sa.CheckConstraint('debit >= 0 AND credit >= 0', name='ck_line_non_negative'),
        sa.CheckConstraint('(debit = 0) OR (credit = 0)', name='ck_line_one_side'),
    )
    op.create_index('ix_journal_lines_entry', 'journal_lines', ['entry_id'])
    op.create_index('ix_journal_lines_account', 'journal_lines', ['account_code'])

    # Posted rows can never be changed or deleted, not even by a careless SQL statement.
    op.execute(IMMUTABLE_FUNCTION_SQL)
    op.execute(immutable_trigger_sql('journal_entries'))
    op.execute(immutable_trigger_sql('journal_lines'))

    op.create_table(
        'clients',
        sa.Column('client_id', sa.String(10), primary_key=True),
        sa.Column('client_name', sa.String(200), nullable=False),
        sa.Column('industry', sa.String(100)),
        sa.Column('city', sa.String(100)),
        sa.Column('state_or_region', sa.String(100)),
        sa.Column('country', sa.String(10)),
        sa.Column('client_type', sa.String(20), nullable=False),
        sa.Column('gst_registration', sa.String(30)),
        sa.Column('payment_terms_days', sa.Integer(), nullable=False),
        sa.Column('payment_behaviour', sa.String(30)),
        sa.Column('primary_service_line', sa.String(10)),
        sa.Column('contact_email', sa.String(200)),
        sa.Column('onboarded_on', sa.Date()),
        sa.Column('is_active', sa.String(1), nullable=False),
    )

    op.create_table(
        'invoices',
        sa.Column('invoice_id', sa.String(20), primary_key=True),
        sa.Column('invoice_number', sa.String(30), nullable=False, unique=True),
        sa.Column('client_id', sa.String(10), sa.ForeignKey('clients.client_id'), nullable=False),
        sa.Column('invoice_date', sa.Date(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('service_line_account', sa.String(10)),
        sa.Column('currency', sa.String(5), nullable=False),
        sa.Column('subtotal', sa.Numeric(16, 2), nullable=False),
        sa.Column('gst_rate_percent', sa.Numeric(5, 2), nullable=False),
        sa.Column('gst_amount', sa.Numeric(16, 2), nullable=False),
        sa.Column('total_amount', sa.Numeric(16, 2), nullable=False),
        sa.Column('amount_paid', sa.Numeric(16, 2), nullable=False),
        sa.Column('balance_due', sa.Numeric(16, 2), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('last_payment_date', sa.Date()),
        sa.Column('po_number', sa.String(30)),
        sa.Column('carried_in_from_prior_period', sa.String(1)),
        sa.Column('created_by', sa.String(20)),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('ledger_entry_id', sa.String(20), sa.ForeignKey('journal_entries.entry_id')),
        sa.CheckConstraint('amount_paid >= 0 AND balance_due >= 0', name='ck_invoice_amounts'),
    )
    op.create_index('ix_invoices_client', 'invoices', ['client_id'])
    op.create_index('ix_invoices_status', 'invoices', ['status'])

    op.create_table(
        'invoice_items',
        sa.Column('invoice_item_id', sa.String(20), primary_key=True),
        sa.Column('invoice_id', sa.String(20), sa.ForeignKey('invoices.invoice_id'), nullable=False),
        sa.Column('line_no', sa.Integer(), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('unit_price', sa.Numeric(16, 2), nullable=False),
        sa.Column('amount', sa.Numeric(16, 2), nullable=False),
        sa.Column('revenue_account', sa.String(10), sa.ForeignKey('chart_of_accounts.account_code'), nullable=False),
    )
    op.create_index('ix_invoice_items_invoice_id', 'invoice_items', ['invoice_id'])

    op.create_table(
        'invoice_payments',
        sa.Column('payment_id', sa.String(20), primary_key=True),
        sa.Column('invoice_id', sa.String(20), sa.ForeignKey('invoices.invoice_id'), nullable=False),
        sa.Column('payment_date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(16, 2), nullable=False),
        sa.Column('payment_mode', sa.String(20)),
        sa.Column('reference_no', sa.String(40)),
        sa.Column('received_by', sa.String(20)),
        sa.Column('ledger_entry_id', sa.String(20), sa.ForeignKey('journal_entries.entry_id')),
    )
    op.create_index('ix_invoice_payments_invoice_id', 'invoice_payments', ['invoice_id'])


def downgrade() -> None:
    op.drop_table('invoice_payments')
    op.drop_table('invoice_items')
    op.drop_table('invoices')
    op.drop_table('clients')
    op.drop_table('journal_lines')
    op.drop_table('journal_entries')
    op.execute('DROP FUNCTION IF EXISTS forbid_posted_change()')
    op.drop_table('chart_of_accounts')
