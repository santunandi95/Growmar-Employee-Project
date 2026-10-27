"""Payroll API endpoints — Task 7."""
from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.payroll import PayrollAdjustment, PayrollItem, PayrollRun
from app.services.payroll_engine import calculate_employee_month

router = APIRouter(prefix="/payroll", tags=["Payroll"])


def get_db():
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


@router.get("/runs")
def list_runs(db: Session = Depends(get_db)):
    runs = db.scalars(select(PayrollRun).order_by(PayrollRun.period_start)).all()
    return [
        {
            "run_id": r.run_id,
            "period_start": r.period_start,
            "period_end": r.period_end,
            "status": r.status,
            "employees_paid": r.employees_paid,
            "total_gross": str(r.total_gross) if r.total_gross else None,
            "total_net": str(r.total_net) if r.total_net else None,
        }
        for r in runs
    ]


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    return {
        "run_id": run.run_id,
        "period_start": run.period_start,
        "period_end": run.period_end,
        "pay_date": run.pay_date,
        "status": run.status,
        "employees_paid": run.employees_paid,
        "total_gross": str(run.total_gross) if run.total_gross else None,
        "total_deductions": str(run.total_deductions) if run.total_deductions else None,
        "total_net": str(run.total_net) if run.total_net else None,
        "total_employer_cost": str(run.total_employer_cost) if run.total_employer_cost else None,
        "calculation_version": run.calculation_version,
    }


@router.get("/runs/{run_id}/items")
def get_run_items(run_id: str, db: Session = Depends(get_db)):
    items = db.scalars(
        select(PayrollItem).where(PayrollItem.run_id == run_id).order_by(PayrollItem.employee_id)
    ).all()
    return [_item_dict(i) for i in items]


@router.get("/items/{employee_id}")
def get_employee_items(
    employee_id: str,
    run_id: str | None = Query(None),
    db: Session = Depends(get_db),
):
    q = select(PayrollItem).where(PayrollItem.employee_id == employee_id)
    if run_id:
        q = q.where(PayrollItem.run_id == run_id)
    items = db.scalars(q.order_by(PayrollItem.period_start)).all()
    return [_item_dict(i) for i in items]


@router.post("/calculate")
def calculate_dry_run(
    body: dict,
    db: Session = Depends(get_db),
):
    """Dry-run payroll for one employee for one month. Does NOT save to DB.

    Body: { "employee_id": "EMP-0001", "month": "2026-09", "run_id": "PR-2026-09" }
    """
    try:
        month_start = date.fromisoformat(body["month"] + "-01")
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid month format: {exc}")

    result = calculate_employee_month(
        employee_id=body["employee_id"],
        run_id=body.get("run_id", "DRY-RUN"),
        month_start=month_start,
        db=db,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Employee not employed in this month")

    return {k: str(v) if hasattr(v, "quantize") else v for k, v in result.__dict__.items()}


def _item_dict(i: PayrollItem) -> dict:
    def s(v):
        return str(v) if v is not None and hasattr(v, "quantize") else v
    return {
        "payroll_item_id": i.payroll_item_id,
        "run_id": i.run_id,
        "employee_id": i.employee_id,
        "period_start": i.period_start,
        "period_end": i.period_end,
        "calendar_days": i.calendar_days,
        "days_employed": i.days_employed,
        "lop_days": s(i.lop_days),
        "payable_days": s(i.payable_days),
        "monthly_fixed_gross": s(i.monthly_fixed_gross),
        "earned_fixed_pay": s(i.earned_fixed_pay),
        "overtime_pay": s(i.overtime_pay),
        "variable_pay": s(i.variable_pay),
        "gross_pay": s(i.gross_pay),
        "pf_employee": s(i.pf_employee),
        "esi_employee": s(i.esi_employee),
        "professional_tax": s(i.professional_tax),
        "tds": s(i.tds),
        "total_deductions": s(i.total_deductions),
        "net_pay": s(i.net_pay),
        "employer_cost": s(i.employer_cost),
        "calculation_note": i.calculation_note,
    }
