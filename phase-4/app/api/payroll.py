"""Payroll API endpoints — Tasks 7 & 12 (run lifecycle, auto-posting to ledger, idempotency, reversal)."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.errors import AppError
from app.core.security import CurrentUser, require_role
from app.models.hr import Employee
from app.models.ledger import LedgerError
from app.models.payroll import PayrollAdjustment, PayrollItem, PayrollRun
from app.services import job_service
from app.services.ledger_service import post_payroll_run, reverse_payroll_run
from app.services.payroll_engine import calculate_employee_month

router = APIRouter(prefix="/payroll", tags=["Payroll"])


def get_db():
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


def _process_run_items(db: Session, run: PayrollRun) -> PayrollRun:
    """Execute Task 7 payroll engine for every active employee in run's month and populate payroll_items."""
    db.execute(delete(PayrollItem).where(PayrollItem.run_id == run.run_id))
    db.flush()

    emp_ids = db.scalars(select(Employee.employee_id).order_by(Employee.employee_id)).all()
    total_gross = Decimal("0.00")
    total_ded = Decimal("0.00")
    total_net = Decimal("0.00")
    total_emp_contrib = Decimal("0.00")
    total_emp_cost = Decimal("0.00")
    paid_count = 0

    for idx, emp_id in enumerate(emp_ids, start=1):
        res = calculate_employee_month(emp_id, run.run_id, run.period_start, db)
        if res is None or res.days_employed <= 0:
            continue
        paid_count += 1
        total_gross += res.gross_pay
        total_ded += res.total_deductions
        total_net += res.net_pay
        total_emp_contrib += res.pf_employer + res.esi_employer
        total_emp_cost += res.employer_cost

        db.add(PayrollItem(
            payroll_item_id=f"PI-{run.run_id}-{idx:04d}",
            run_id=run.run_id,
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
    if run.status == "DRAFT":
        run.status = "PROCESSED"
    db.flush()
    return run


@router.get("/runs")
def list_runs(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(50, ge=1, le=200, description="Items per page"),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    runs = db.scalars(
        select(PayrollRun).order_by(PayrollRun.period_start).offset((page - 1) * size).limit(size)
    ).all()
    return [get_run_dict(r) for r in runs]


@router.post("/runs")
def create_or_get_run(
    body: dict,
    user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    """Idempotently create or return a payroll run for a month (e.g. {'month': '2026-09'}).

    Idempotency key: payroll:YYYY-MM:ZNT. Asking again returns the existing run without duplicating items.
    """
    month_str = body.get("month")
    if not month_str or "-" not in str(month_str):
        raise HTTPException(status_code=422, detail="Body must include 'month' in 'YYYY-MM' format.")

    yr, mo = (int(x) for x in str(month_str).split("-")[:2])
    period_start = date(yr, mo, 1)
    period_end = date(yr, mo, calendar.monthrange(yr, mo)[1])
    run_id = body.get("run_id") or f"PR-{yr:04d}-{mo:02d}"
    idem_key = body.get("idempotency_key") or f"payroll:{yr:04d}-{mo:02d}:ZNT"

    existing = db.scalars(
        select(PayrollRun).where(
            (PayrollRun.run_id == run_id) | (PayrollRun.idempotency_key == idem_key)
        )
    ).first()
    if existing is not None and existing.status != "REVERSED":
        out = get_run_dict(existing)
        out["created"] = False
        return out

    initial_status = body.get("status", "DRAFT")
    run = PayrollRun(
        run_id=run_id,
        period_start=period_start,
        period_end=period_end,
        status=initial_status,
        run_by=body.get("run_by", user.user_id),
        created_at=datetime.now(timezone.utc),
        idempotency_key=idem_key,
        calculation_version="payroll-engine-1.0",
    )
    db.add(run)
    db.flush()

    if body.get("process", True):
        _process_run_items(db, run)
    db.commit()
    out = get_run_dict(run)
    out["created"] = True
    return out


@router.post("/runs/{run_id}/process")
def process_run(
    run_id: str,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    """Process a DRAFT payroll run: calculate every employee's month and transition DRAFT -> PROCESSED."""
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    if run.status in ("APPROVED", "PAID"):
        return get_run_dict(run)
    _process_run_items(db, run)
    run.status = "PROCESSED"
    db.commit()
    return get_run_dict(run)


@router.get("/runs/{run_id}")
def get_run(
    run_id: str,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    return get_run_dict(run)


@router.post("/runs/{run_id}/approve")
def approve_run(
    run_id: str,
    body: dict | None = None,
    user: CurrentUser = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    """Approve a payroll run and post its journal entry in one atomic savepoint (idempotent).

    If posting fails halfway through, the savepoint rolls back both the ledger entry and the run status change.
    """
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    if run.status == "REVERSED":
        raise AppError(409, "CONFLICT", f"Payroll run {run_id} was reversed and cannot be approved.")

    body = body or {}
    approver = body.get("approved_by", user.user_id)

    try:
        with db.begin_nested():  # atomic savepoint: run approval + ledger posting succeed or roll back together
            if run.employees_paid is None or run.total_gross is None:
                _process_run_items(db, run)
            entry, post_created = post_payroll_run(db, run_id, created_by=approver)
            if body.get("simulate_failure"):
                raise LedgerError("Simulated mid-run ledger failure: rolling back run approval and journal entry.")
            run.journal_entry_id = entry.entry_id
            run.status = body.get("status", "APPROVED")
            run.approved_by = approver
            if run.approved_at is None:
                run.approved_at = datetime.now(timezone.utc)
            if not run.idempotency_key:
                run.idempotency_key = f"payroll:{run.period_start:%Y-%m}:ZNT"
            db.flush()
    except LedgerError:
        db.rollback()
        raise

    db.commit()
    out = get_run_dict(run)
    out["post_created"] = post_created
    return out


@router.post("/runs/{run_id}/pay")
def mark_run_paid(
    run_id: str,
    body: dict | None = None,
    _user: CurrentUser = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    """Transition an APPROVED payroll run to PAID."""
    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Payroll run not found")
    if run.status not in ("APPROVED", "PAID"):
        raise AppError(422, "VALIDATION_ERROR", f"Payroll run {run_id} must be APPROVED before marking PAID.")
    body = body or {}
    if body.get("pay_date"):
        run.pay_date = date.fromisoformat(str(body["pay_date"]))
    elif run.pay_date is None:
        run.pay_date = run.period_end
    run.status = "PAID"
    db.commit()
    return get_run_dict(run)


@router.post("/runs/{run_id}/reverse")
def reverse_run(
    run_id: str,
    body: dict | None = None,
    user: CurrentUser = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    """Cancel a posted payroll run and reverse its ledger journal entry (Task 12 Challenge)."""
    if not db.get(PayrollRun, run_id):
        raise HTTPException(status_code=404, detail="Payroll run not found")
    body = body or {}
    run, rev_entry = reverse_payroll_run(
        db,
        run_id,
        reversed_by=body.get("reversed_by", user.user_id),
        reason=body.get("reason"),
    )
    db.commit()
    out = get_run_dict(run)
    out["reversal_entry_id"] = rev_entry.entry_id
    return out


@router.get("/runs/{run_id}/items")
def get_run_items(
    run_id: str,
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(500, ge=1, le=1000, description="Items per page"),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    items = db.scalars(
        select(PayrollItem)
        .where(PayrollItem.run_id == run_id)
        .order_by(PayrollItem.employee_id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return [_item_dict(i) for i in items]


@router.get("/items/{employee_id}")
def get_employee_items(
    employee_id: str,
    run_id: str | None = Query(None),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(100, ge=1, le=500, description="Items per page"),
    user: CurrentUser = Depends(require_role("ADMIN", "HR", "EMPLOYEE")),
    db: Session = Depends(get_db),
):
    if user.role == "EMPLOYEE" and user.employee_id != employee_id:
        raise AppError(403, "FORBIDDEN", "Employees may only view their own payroll items")
    q = select(PayrollItem).where(PayrollItem.employee_id == employee_id)
    if run_id:
        q = q.where(PayrollItem.run_id == run_id)
    items = db.scalars(q.order_by(PayrollItem.period_start).offset((page - 1) * size).limit(size)).all()
    return [_item_dict(i) for i in items]


@router.get("/adjustments")
def list_adjustments(
    run_id: str | None = Query(None),
    employee_id: str | None = Query(None),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(200, ge=1, le=1000, description="Items per page"),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    q = select(PayrollAdjustment)
    if run_id:
        q = q.where(PayrollAdjustment.run_id == run_id)
    if employee_id:
        q = q.where(PayrollAdjustment.employee_id == employee_id)
    rows = db.scalars(
        q.order_by(PayrollAdjustment.run_id, PayrollAdjustment.employee_id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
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
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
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
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    """Dry-run payroll for one employee for one month. Does NOT save to DB."""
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


@router.post(
    "/jobs/bulk-run",
    status_code=202,
    summary="Task 16: Enqueue the 18-month bulk payroll run as a background job",
)
@router.post("/jobs", status_code=202, include_in_schema=False)
def start_bulk_payroll_job(
    body: dict | None = None,
    user: CurrentUser = Depends(require_role("ADMIN", "HR")),
):
    """Launch the 18-month historical payroll run (`2025-04` to `2026-09`) in the background queue."""
    body = body or {}
    months = body.get("months")
    if months is not None:
        if not isinstance(months, list) or not months or not all(isinstance(m, str) and "-" in m for m in months):
            raise HTTPException(status_code=422, detail="'months' must be a non-empty list of 'YYYY-MM' strings.")
    sync = bool(body.get("sync", False))
    return job_service.enqueue_18_month_payroll_job(
        months=months,
        requested_by=user.user_id,
        sync=sync,
    )


@router.get(
    "/jobs",
    summary="Task 16: List background payroll jobs",
)
def list_payroll_jobs(
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
):
    return job_service.list_jobs()


@router.get(
    "/jobs/{job_id}",
    summary="Task 16: Poll real-time progress of a background 18-month payroll job",
)
@router.get("/jobs/{job_id}/progress", include_in_schema=False)
def get_payroll_job_progress(
    job_id: str,
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
):
    return job_service.get_job(job_id)


def get_run_dict(run: PayrollRun) -> dict:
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
        "run_by": run.run_by,
        "approved_by": run.approved_by,
        "idempotency_key": run.idempotency_key,
        "journal_entry_id": run.journal_entry_id,
        "calculation_version": run.calculation_version,
    }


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
