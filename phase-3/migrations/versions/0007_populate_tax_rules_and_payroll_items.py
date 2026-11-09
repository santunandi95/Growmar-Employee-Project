"""Populate empty tax rule tables and persist historical payroll_items (Tasks 14-15 fix)

Revision ID: 0007
Revises: 0006

Revision 0006 dropped and recreated `tax_slabs`, `tax_parameters`, and `statutory_rates` without re-inserting
the rule rows, leaving existing databases with 0 rows in all three tables. In addition, historical payroll runs
(`PR-2025-04`..`PR-2026-09`) had no persisted rows in `payroll_items`.

This migration is strictly additive and non-destructive:
1. Inserts any missing rows into `tax_slabs` (14 rows), `tax_parameters` (3 rows), and `statutory_rates` (11 rows)
   using `ON CONFLICT DO NOTHING`.
2. If `payroll_runs` contains the 18 historical runs and `payroll_items` has no rows for them, calculates and
   persists the payroll items for each run using `calculate_employee_month()` (using the database-backed tax rules).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    from app.models.hr import Employee
    from app.models.payroll import PayrollItem, PayrollRun
    from app.models.tax import StatutoryRate, TaxParameter, TaxSlab
    from app.services.payroll_engine import calculate_employee_month
    from scripts.common import convert, load_sheet

    for name, model in (
        ("tax_slabs", TaxSlab),
        ("tax_parameters", TaxParameter),
        ("statutory_rates", StatutoryRate),
    ):
        table = model.__table__
        rows = convert(load_sheet(name), table)
        if rows:
            bind.execute(pg_insert(table).on_conflict_do_nothing(), rows)

    # Only populate historical payroll_items if payroll_runs exist and payroll_items is empty for those runs
    run_count = bind.scalar(text("SELECT count(*) FROM payroll_runs")) or 0
    item_count = bind.scalar(text("SELECT count(*) FROM payroll_items")) or 0
    if run_count > 0 and item_count == 0:
        session = Session(bind=bind)
        runs = session.scalars(select(PayrollRun).order_by(PayrollRun.period_start)).all()
        emp_ids = session.scalars(select(Employee.employee_id).order_by(Employee.employee_id)).all()
        pi_table = PayrollItem.__table__
        seq = 1
        batch: list[dict] = []
        for run in runs:
            for emp_id in emp_ids:
                if emp_id and run.period_end:
                    res = calculate_employee_month(emp_id, run.run_id, run.period_start, session)
                    if res is None or res.days_employed <= 0:
                        continue
                    batch.append({
                        "payroll_item_id": f"PI-{seq:06d}",
                        "run_id": run.run_id,
                        "employee_id": res.employee_id,
                        "period_start": res.period_start,
                        "period_end": res.period_end,
                        "department_id": res.department_id,
                        "role_id": res.role_id,
                        "calendar_days": res.calendar_days,
                        "days_employed": res.days_employed,
                        "lop_days": res.lop_days,
                        "payable_days": res.payable_days,
                        "monthly_fixed_gross": res.monthly_fixed_gross,
                        "basic": res.basic,
                        "hra": res.hra,
                        "conveyance": res.conveyance,
                        "medical": res.medical,
                        "special_allowance": res.special_allowance,
                        "earned_fixed_pay": res.earned_fixed_pay,
                        "overtime_hours_paid": res.overtime_hours_paid,
                        "overtime_pay": res.overtime_pay,
                        "variable_pay": res.variable_pay,
                        "variable_pay_type": res.variable_pay_type,
                        "gross_pay": res.gross_pay,
                        "pf_employee": res.pf_employee,
                        "esi_employee": res.esi_employee,
                        "professional_tax": res.professional_tax,
                        "tds": res.tds,
                        "other_deductions": res.other_deductions,
                        "total_deductions": res.total_deductions,
                        "net_pay": res.net_pay,
                        "pf_employer": res.pf_employer,
                        "esi_employer": res.esi_employer,
                        "employer_cost": res.employer_cost,
                        "calculation_note": res.calculation_note,
                    })
                    seq += 1
        if batch:
            for i in range(0, len(batch), 2000):
                bind.execute(pg_insert(pi_table).on_conflict_do_nothing(), batch[i:i + 2000])


def downgrade() -> None:
    # Safe no-op downgrade: preserve existing business data
    pass
