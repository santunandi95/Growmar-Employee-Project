"""attendance, leave and payroll tables

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Drop old staging tables that were previously created as raw tables
    # (if they exist — safe to run even if already gone)
    op.execute("DROP TABLE IF EXISTS holidays CASCADE")
    op.execute("DROP TABLE IF EXISTS leave_types CASCADE")
    op.execute("DROP TABLE IF EXISTS leave_requests CASCADE")
    op.execute("DROP TABLE IF EXISTS leave_balances CASCADE")
    op.execute("DROP TABLE IF EXISTS attendance CASCADE")

    # holidays
    op.create_table(
        'holidays',
        sa.Column('holiday_date', sa.Date(), nullable=False),
        sa.Column('holiday_name', sa.String(length=200), nullable=False),
        sa.Column('holiday_type', sa.String(length=50), nullable=True),
        sa.Column('weekday', sa.String(length=15), nullable=True),
        sa.Column('falls_on_weekend', sa.String(length=1), nullable=True),
        sa.Column('calendar_note', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('holiday_date'),
    )

    # leave_types
    op.create_table(
        'leave_types',
        sa.Column('leave_type_code', sa.String(length=10), nullable=False),
        sa.Column('leave_type_name', sa.String(length=100), nullable=False),
        sa.Column('pay_type', sa.String(length=10), nullable=False),
        sa.Column('annual_quota_days', sa.Integer(), nullable=False),
        sa.Column('prorated_for_joiners', sa.String(length=1), nullable=True),
        sa.Column('carry_forward_allowed', sa.String(length=1), nullable=True),
        sa.Column('max_carry_forward_days', sa.Integer(), nullable=True),
        sa.Column('policy_note', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('leave_type_code'),
    )

    # leave_requests
    op.create_table(
        'leave_requests',
        sa.Column('leave_request_id', sa.String(length=20), nullable=False),
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('leave_type_code', sa.String(length=10), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('applied_on', sa.Date(), nullable=True),
        sa.Column('approver_id', sa.String(length=20), nullable=True),
        sa.Column('decided_on', sa.Date(), nullable=True),
        sa.CheckConstraint('end_date >= start_date', name='ck_leave_request_dates'),
        sa.ForeignKeyConstraint(['approver_id'], ['employees.employee_id'], ),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.employee_id'], ),
        sa.ForeignKeyConstraint(['leave_type_code'], ['leave_types.leave_type_code'], ),
        sa.PrimaryKeyConstraint('leave_request_id'),
    )
    op.create_index('ix_leave_requests_employee', 'leave_requests', ['employee_id'])
    op.create_index('ix_leave_requests_status', 'leave_requests', ['status'])

    # leave_balances
    op.create_table(
        'leave_balances',
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('financial_year', sa.String(length=15), nullable=False),
        sa.Column('cl_entitlement', sa.Integer(), nullable=True),
        sa.Column('cl_used', sa.Integer(), nullable=True),
        sa.Column('cl_balance', sa.Integer(), nullable=True),
        sa.Column('sl_entitlement', sa.Integer(), nullable=True),
        sa.Column('sl_used', sa.Integer(), nullable=True),
        sa.Column('sl_balance', sa.Integer(), nullable=True),
        sa.Column('el_used_fy', sa.Integer(), nullable=True),
        sa.Column('el_balance', sa.Numeric(8, 2), nullable=True),
        sa.Column('pending_days', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.employee_id'], ),
        sa.PrimaryKeyConstraint('employee_id', 'financial_year'),
        sa.UniqueConstraint('employee_id', 'financial_year', name='uq_leave_balance_emp_fy'),
    )

    # attendance
    op.create_table(
        'attendance',
        sa.Column('attendance_id', sa.String(length=20), nullable=False),
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('attendance_date', sa.Date(), nullable=False),
        sa.Column('weekday', sa.String(length=15), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('leave_type_code', sa.String(length=10), nullable=True),
        sa.Column('check_in', sa.String(length=20), nullable=True),
        sa.Column('check_out', sa.String(length=20), nullable=True),
        sa.Column('hours_worked', sa.Numeric(6, 2), nullable=True),
        sa.Column('overtime_hours', sa.Numeric(6, 2), nullable=True),
        sa.Column('late_flag', sa.String(length=10), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=True),
        sa.Column('data_quality_flag', sa.String(length=30), nullable=True),
        sa.Column('department_id', sa.String(length=10), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.employee_id'], ),
        sa.PrimaryKeyConstraint('attendance_id'),
    )
    op.create_index('ix_attendance_employee_date', 'attendance', ['employee_id', 'attendance_date'])
    op.create_index('ix_attendance_date', 'attendance', ['attendance_date'])

    # payroll_runs
    op.create_table(
        'payroll_runs',
        sa.Column('run_id', sa.String(length=20), nullable=False),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('pay_date', sa.Date(), nullable=True),
        sa.Column('employees_paid', sa.Integer(), nullable=True),
        sa.Column('total_gross', sa.Numeric(16, 2), nullable=True),
        sa.Column('total_deductions', sa.Numeric(16, 2), nullable=True),
        sa.Column('total_net', sa.Numeric(16, 2), nullable=True),
        sa.Column('total_employer_contributions', sa.Numeric(16, 2), nullable=True),
        sa.Column('total_employer_cost', sa.Numeric(16, 2), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('run_by', sa.String(length=20), nullable=True),
        sa.Column('approved_by', sa.String(length=20), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('idempotency_key', sa.String(length=100), nullable=True),
        sa.Column('journal_entry_id', sa.String(length=20), nullable=True),
        sa.Column('calculation_version', sa.String(length=50), nullable=True),
        sa.PrimaryKeyConstraint('run_id'),
    )
    op.create_index('ix_payroll_runs_period', 'payroll_runs', ['period_start'])

    # payroll_items
    op.create_table(
        'payroll_items',
        sa.Column('payroll_item_id', sa.String(length=30), nullable=False),
        sa.Column('run_id', sa.String(length=20), nullable=False),
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('department_id', sa.String(length=10), nullable=True),
        sa.Column('role_id', sa.String(length=10), nullable=True),
        sa.Column('calendar_days', sa.Integer(), nullable=True),
        sa.Column('days_employed', sa.Integer(), nullable=True),
        sa.Column('lop_days', sa.Numeric(8, 2), nullable=True),
        sa.Column('payable_days', sa.Numeric(8, 2), nullable=True),
        sa.Column('monthly_fixed_gross', sa.Numeric(14, 2), nullable=True),
        sa.Column('basic', sa.Numeric(14, 2), nullable=True),
        sa.Column('hra', sa.Numeric(14, 2), nullable=True),
        sa.Column('conveyance', sa.Numeric(14, 2), nullable=True),
        sa.Column('medical', sa.Numeric(14, 2), nullable=True),
        sa.Column('special_allowance', sa.Numeric(14, 2), nullable=True),
        sa.Column('earned_fixed_pay', sa.Numeric(14, 2), nullable=True),
        sa.Column('overtime_hours_paid', sa.Numeric(8, 2), nullable=True),
        sa.Column('overtime_pay', sa.Numeric(14, 2), nullable=True),
        sa.Column('variable_pay', sa.Numeric(14, 2), nullable=True),
        sa.Column('variable_pay_type', sa.String(length=50), nullable=True),
        sa.Column('gross_pay', sa.Numeric(14, 2), nullable=True),
        sa.Column('pf_employee', sa.Numeric(14, 2), nullable=True),
        sa.Column('esi_employee', sa.Numeric(14, 2), nullable=True),
        sa.Column('professional_tax', sa.Numeric(14, 2), nullable=True),
        sa.Column('tds', sa.Numeric(14, 2), nullable=True),
        sa.Column('other_deductions', sa.Numeric(14, 2), nullable=True),
        sa.Column('total_deductions', sa.Numeric(14, 2), nullable=True),
        sa.Column('net_pay', sa.Numeric(14, 2), nullable=True),
        sa.Column('pf_employer', sa.Numeric(14, 2), nullable=True),
        sa.Column('esi_employer', sa.Numeric(14, 2), nullable=True),
        sa.Column('employer_cost', sa.Numeric(14, 2), nullable=True),
        sa.Column('calculation_note', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.employee_id'], ),
        sa.ForeignKeyConstraint(['run_id'], ['payroll_runs.run_id'], ),
        sa.PrimaryKeyConstraint('payroll_item_id'),
    )
    op.create_index('ix_payroll_items_run_emp', 'payroll_items', ['run_id', 'employee_id'])
    op.create_index('ix_payroll_items_employee', 'payroll_items', ['employee_id'])

    # payroll_adjustments
    op.create_table(
        'payroll_adjustments',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('run_id', sa.String(length=20), nullable=False),
        sa.Column('employee_id', sa.String(length=20), nullable=False),
        sa.Column('variable_pay', sa.Numeric(14, 2), nullable=False),
        sa.Column('variable_pay_type', sa.String(length=50), nullable=True),
        sa.Column('other_deductions', sa.Numeric(14, 2), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.employee_id'], ),
        sa.ForeignKeyConstraint(['run_id'], ['payroll_runs.run_id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_payroll_adj_run_emp', 'payroll_adjustments', ['run_id', 'employee_id'])


def downgrade() -> None:
    op.drop_table('payroll_adjustments')
    op.drop_index('ix_payroll_items_employee', table_name='payroll_items')
    op.drop_index('ix_payroll_items_run_emp', table_name='payroll_items')
    op.drop_table('payroll_items')
    op.drop_index('ix_payroll_runs_period', table_name='payroll_runs')
    op.drop_table('payroll_runs')
    op.drop_index('ix_attendance_date', table_name='attendance')
    op.drop_index('ix_attendance_employee_date', table_name='attendance')
    op.drop_table('attendance')
    op.drop_table('leave_balances')
    op.drop_index('ix_leave_requests_status', table_name='leave_requests')
    op.drop_index('ix_leave_requests_employee', table_name='leave_requests')
    op.drop_table('leave_requests')
    op.drop_table('leave_types')
    op.drop_table('holidays')
