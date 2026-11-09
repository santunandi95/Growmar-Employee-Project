"""Payroll API endpoints — Task 7."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.hr import Employee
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
            "total_gross": str(r.total_gross) if r.total_gross is not None else None,
            "total_deductions": str(r.total_deductions) if r.total_deductions is not None else None,
            "total_net": str(r.total_net) if r.total_net is not None else None,
            "total_employer_cost": str(r.total_employer_cost) if r.total_employer_cost is not None else None,
            "idempotency_key": r.idempotency_key,
        }
        for r in runs
    ]


@router.post("/runs")
def create_or_get_run(
    body: dict,
    db: Session = Depends(get_db),
):
    """Idempotently execute or return a payroll run for a month (e.g. {'month': '2026-09'}).

    Idempotency key: payroll:YYYY-MM:ZNT. Asking again returns the existing run.
    """
    month_str = body.get("month")
    if not month_str or "-" not in str(month_str):
        raise HTTPException(status_code=422, detail="Body must include 'month' in 'YYYY-MM' format.")

    yr, mo = (int(x) for x in str(month_str).split("-")[:2])
    period_start = date(yr, mo, 1)
    period_end = date(yr, mo, calendar.monthrange(yr, mo)[1])
    run_id = body.get("run_id") or f"PR-{yr:04d}-{mo:02d}"
    idem_key = f"payroll:{yr:04d}-{mo:02d}:ZNT"

    existing = db.scalars(
        select(PayrollRun).where(
            (PayrollRun.run_id == run_id) | (PayrollRun.idempotency_key == idem_key)
        )
    ).first()
    if existing is not None:
        return get_run(existing.run_id, db)

    run = PayrollRun(
        run_id=run_id,
        period_start=period_start,
        period_end=period_end,
        status="DRAFT",
        run_by=body.get("run_by", "U-0099"),
        created_at=datetime.now(timezone.utc),
        idempotency_key=idem_key,
        calculation_version="payroll-engine-1.0",
    )
    db.add(run)
    db.flush()

    emp_ids = db.scalars(select(Employee.employee_id).order_by(Employee.employee_id)).all()
    total_gross = Decimal("0.00")
    total_ded = Decimal("0.00")
    total_net = Decimal("0.00")
    total_emp_contrib = Decimal("0.00")
    total_emp_cost = Decimal("0.00")
    paid_count = 0

    for idx, emp_id in enumerate(emp_ids, start=1):
        res = calculate_employee_month(emp_id, run_id, period_start, db)
        if res is None or res.days_employed <= 0:
            continue
        paid_count += 1
        total_gross += res.gross_pay
        total_ded += res.total_deductions
        total_net += res.net_pay
        total_emp_contrib += res.pf_employer + res.esi_employer
        total_emp_cost += res.employer_cost

        db.add(PayrollItem(
            payroll_item_id=f"PI-{run_id}-{idx:04d}",
            run_id=run_id,
            employee_id=res.employee_id,
            period_start=res.period_start,
            period_end=res.period_end,
            department_id=res.department_id,
            role_id=res.role_id,
            calendar_days=res.calendar_days,
            days_employed=res.days_employed,
            lop_days=res.lop_days,
            payable_days=res.payable_days,
            monthly_fixed_gross=res.monthly_fixed_gross,
            basic=res.basic,
            hra=res.hra,
            conveyance=res.conveyance,
            medical=res.medical,
            special_allowance=res.special_allowance,
            earned_fixed_pay=res.earned_fixed_pay,
            overtime_hours_paid=res.overtime_hours_paid,
            overtime_pay=res.overtime_pay,
            variable_pay=res.variable_pay,
            variable_pay_type=res.variable_pay_type,
            gross_pay=res.gross_pay,
            pf_employee=res.pf_employee,
            esi_employee=res.esi_employee,
            professional_tax=res.professional_tax,
            tds=res.tds,
            other_deductions=res.other_deductions,
            total_deductions=res.total_deductions,
            net_pay=res.net_pay,
            pf_employer=res.pf_employer,
            esi_employer=res.esi_employer,
            employer_cost=res.employer_cost,
            calculation_note=res.calculation_note,
        ))

    run.employees_paid = paid_count
    run.total_gross = total_gross
    run.total_deductions = total_ded
    run.total_net = total_net
    run.total_employer_contributions = total_emp_contrib
    run.total_employer_cost = total_emp_cost
    db.commit()
    return get_run(run.run_id, db)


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
        "total_gross": str(run.total_gross) if run.total_gross is not None else None,
        "total_deductions": str(run.total_deductions) if run.total_deductions is not None else None,
        "total_net": str(run.total_net) if run.total_net is not None else None,
        "total_employer_contributions": str(run.total_employer_contributions) if run.total_employer_contributions is not None else None,
        "total_employer_cost": str(run.total_employer_cost) if run.total_employer_cost is not None else None,
        "idempotency_key": run.idempotency_key,
        "calculation_version": run.calculation_version,
    }


@router.post("/runs/{run_id}/approve")
def approve_run(
    run_id: str,
    body: dict | None = None,
    db: Session = Depends(get_db),
):
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    body = body or {}
    run.status = body.get("status", "APPROVED")
    run.approved_by = body.get("approved_by", "U-0099")
    run.approved_at = datetime.now(timezone.utc)
    db.commit()
    return get_run(run_id, db)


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


@router.get("/adjustments")
def list_adjustments(
    run_id: str | None = Query(None),
    employee_id: str | None = Query(None),
    db: Session = Depends(get_db),
):
    q = select(PayrollAdjustment)
    if run_id:
        q = q.where(PayrollAdjustment.run_id == run_id)
    if employee_id:
        q = q.where(PayrollAdjustment.employee_id == employee_id)
    rows = db.scalars(q.order_by(PayrollAdjustment.run_id, PayrollAdjustment.employee_id)).all()
    return [
        {
            "id": r.id,
            "run_id": r.run_id,
            "employee_id": r.employee_id,
            "variable_pay": str(r.variable_pay),
            "variable_pay_type": r.variable_pay_type,
            "other_deductions": str(r.other_deductions),
        }
        for r in rows
    ]


@router.post("/adjustments", status_code=201)
def create_adjustment(
    body: dict,
    db: Session = Depends(get_db),
):
    adj = PayrollAdjustment(
        run_id=body["run_id"],
        employee_id=body["employee_id"],
        variable_pay=Decimal(str(body.get("variable_pay", "0"))),
        variable_pay_type=body.get("variable_pay_type"),
        other_deductions=Decimal(str(body.get("other_deductions", "0"))),
    )
    db.add(adj)
    db.commit()
    return {
        "id": adj.id,
        "run_id": adj.run_id,
        "employee_id": adj.employee_id,
        "variable_pay": str(adj.variable_pay),
        "variable_pay_type": adj.variable_pay_type,
        "other_deductions": str(adj.other_deductions),
    }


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
        run_id=body.get("run_id", f"PR-{body['month']}"),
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
        "department_id": i.department_id,
        "role_id": i.role_id,
        "calendar_days": i.calendar_days,
        "days_employed": i.days_employed,
        "lop_days": s(i.lop_days),
        "payable_days": s(i.payable_days),
        "monthly_fixed_gross": s(i.monthly_fixed_gross),
        "basic": s(i.basic),
        "hra": s(i.hra),
        "conveyance": s(i.conveyance),
        "medical": s(i.medical),
        "special_allowance": s(i.special_allowance),
        "earned_fixed_pay": s(i.earned_fixed_pay),
        "overtime_hours_paid": s(i.overtime_hours_paid),
        "overtime_pay": s(i.overtime_pay),
        "variable_pay": s(i.variable_pay),
        "variable_pay_type": i.variable_pay_type,
        "gross_pay": s(i.gross_pay),
        "pf_employee": s(i.pf_employee),
        "esi_employee": s(i.esi_employee),
        "professional_tax": s(i.professional_tax),
        "tds": s(i.tds),
        "other_deductions": s(i.other_deductions),
        "total_deductions": s(i.total_deductions),
        "net_pay": s(i.net_pay),
        "pf_employer": s(i.pf_employer),
        "esi_employer": s(i.esi_employer),
        "employer_cost": s(i.employer_cost),
        "calculation_note": i.calculation_note,
    }
