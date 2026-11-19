"""Attendance and leave API endpoints — Task 6."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import require_role
from app.models.attendance import Attendance, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.services import attendance_service as svc

router = APIRouter(
    tags=["Attendance & Leave"],
    dependencies=[Depends(require_role("ADMIN", "HR", "EMPLOYEE"))],
)


def get_db():
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


# ─── Attendance ──────────────────────────────────────────────────────────────

@router.get("/attendance")
def list_attendance(
    employee_id: str | None = Query(None, description="Employee ID", examples=["EMP-0002"]),
    employee: str | None = Query(None, description="Alias for employee_id"),
    year: int | None = Query(None, description="Year", examples=[2026]),
    month: str | int | None = Query(None, description="Month (1-12 or YYYY-MM)", examples=["2026-09"]),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(100, ge=1, le=500, description="Items per page"),
    db: Session = Depends(get_db),
):
    """Return attendance records for one employee and month."""
    emp_id = employee_id or employee
    if not emp_id:
        raise HTTPException(status_code=422, detail="employee_id (or employee) is required")

    if isinstance(month, str) and "-" in month:
        yr, mo = (int(x) for x in month.split("-")[:2])
    else:
        if year is None or month is None:
            raise HTTPException(status_code=422, detail="year and month (or month=YYYY-MM) are required")
        yr, mo = int(year), int(month)

    start, end = svc._month_bounds(yr, mo)
    rows = db.scalars(
        select(Attendance).where(
            Attendance.employee_id == emp_id,
            Attendance.attendance_date >= start,
            Attendance.attendance_date <= end,
        ).order_by(Attendance.attendance_date)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return [
        {
            "attendance_id": r.attendance_id,
            "employee_id": r.employee_id,
            "attendance_date": r.attendance_date,
            "status": r.status,
            "data_quality_flag": r.data_quality_flag,
            "hours_worked": str(r.hours_worked) if r.hours_worked is not None else None,
            "overtime_hours": str(r.overtime_hours) if r.overtime_hours is not None else None,
            "late_flag": r.late_flag,
        }
        for r in rows
    ]


@router.post("/attendance", status_code=201)
def create_attendance(
    body: dict,
    db: Session = Depends(get_db),
):
    """Record a single attendance entry."""
    att_date = date.fromisoformat(str(body["attendance_date"]))
    att_id = body.get("attendance_id") or f"AT-{body['employee_id'][-4:]}-{att_date:%Y%m%d}"
    rec = Attendance(
        attendance_id=att_id,
        employee_id=body["employee_id"],
        attendance_date=att_date,
        weekday=body.get("weekday") or att_date.strftime("%A"),
        status=body.get("status", "PRESENT"),
        leave_type_code=body.get("leave_type_code"),
        check_in=body.get("check_in"),
        check_out=body.get("check_out"),
        hours_worked=Decimal(str(body["hours_worked"])) if body.get("hours_worked") is not None else None,
        overtime_hours=Decimal(str(body["overtime_hours"])) if body.get("overtime_hours") is not None else Decimal("0"),
        late_flag=body.get("late_flag", "N"),
        source=body.get("source", "API"),
        data_quality_flag=body.get("data_quality_flag"),
        department_id=body.get("department_id"),
    )
    db.add(rec)
    db.commit()
    return {
        "attendance_id": rec.attendance_id,
        "employee_id": rec.employee_id,
        "attendance_date": rec.attendance_date,
        "status": rec.status,
    }


@router.get("/attendance/summary")
def attendance_summary(
    employee_id: str | None = Query(None),
    employee: str | None = Query(None, description="Employee ID (e.g. EMP-0002)"),
    year: int | None = Query(None),
    month: str | int = Query(..., description="Month (1-12 with year, or YYYY-MM)"),
    db: Session = Depends(get_db),
):
    """Return monthly attendance summary for one employee."""
    emp_id = employee_id or employee
    if not emp_id:
        raise HTTPException(status_code=422, detail="employee_id (or employee) is required")

    if isinstance(month, str) and "-" in month:
        s = svc.monthly_summary(emp_id, month, db)
    else:
        if year is None:
            raise HTTPException(status_code=422, detail="year is required when month is 1-12")
        s = svc.monthly_summary(emp_id, int(year), int(month), db)

    return {
        "employee_id": s.employee_id,
        "year": s.year,
        "month": s.month,
        "days_present": s.days_present,
        "days_wfh": s.days_wfh,
        "days_worked": s.days_worked,
        "days_absent_lop": s.days_absent,
        "days_paid_leave": s.days_paid_leave,
        "days_unpaid_leave": s.days_unpaid_leave,
        "half_days_unpaid": s.half_days_unpaid,
        "late_arrivals": s.late_arrivals,
        "missing_checkouts": s.missing_checkouts,
        "overtime_hours": str(s.overtime_hours),
        "lop_days": str(s.lop_days),
        "total_records": s.total_records,
    }


# ─── Holidays ────────────────────────────────────────────────────────────────

@router.get("/holidays")
@router.get("/attendance/holidays")
def list_holidays(
    year: int | None = Query(None, description="Filter by year"),
    db: Session = Depends(get_db),
):
    q = select(Holiday).order_by(Holiday.holiday_date)
    if year:
        q = q.where(
            Holiday.holiday_date >= date(year, 1, 1),
            Holiday.holiday_date <= date(year, 12, 31),
        )
    rows = db.scalars(q).all()
    return [
        {
            "holiday_date": r.holiday_date,
            "holiday_name": r.holiday_name,
            "holiday_type": r.holiday_type,
            "weekday": r.weekday,
        }
        for r in rows
    ]


# ─── Leave Types & Balances ──────────────────────────────────────────────────

@router.get("/leave/types")
@router.get("/attendance/leave/types")
def list_leave_types(db: Session = Depends(get_db)):
    rows = db.scalars(select(LeaveType)).all()
    return [
        {
            "leave_type_code": r.leave_type_code,
            "leave_type_name": r.leave_type_name,
            "pay_type": r.pay_type,
            "annual_quota_days": r.annual_quota_days,
            "carry_forward_allowed": r.carry_forward_allowed,
            "max_carry_forward_days": r.max_carry_forward_days,
        }
        for r in rows
    ]


@router.get("/leave/balance")
@router.get("/attendance/leave/balance")
def leave_balance(
    employee_id: str | None = Query(None),
    employee: str | None = Query(None),
    financial_year: str = Query("FY2026-27", description="e.g. FY2026-27"),
    db: Session = Depends(get_db),
):
    emp_id = employee_id or employee
    if not emp_id:
        raise HTTPException(status_code=422, detail="employee_id (or employee) is required")
    bal = db.get(LeaveBalance, (emp_id, financial_year))
    if not bal:
        raise HTTPException(status_code=404, detail="Leave balance not found")
    return {
        "employee_id": bal.employee_id,
        "financial_year": bal.financial_year,
        "as_of_date": bal.as_of_date,
        "cl_entitlement": bal.cl_entitlement,
        "cl_used": bal.cl_used,
        "cl_balance": bal.cl_balance,
        "sl_entitlement": bal.sl_entitlement,
        "sl_used": bal.sl_used,
        "sl_balance": bal.sl_balance,
        "el_used_fy": bal.el_used_fy,
        "el_balance": str(bal.el_balance) if bal.el_balance is not None else None,
        "pending_days": bal.pending_days,
    }


# ─── Leave Requests ──────────────────────────────────────────────────────────

@router.get("/leave/requests")
@router.get("/attendance/leave/requests")
def list_leave_requests(
    employee_id: str | None = Query(None, examples=["EMP-0002"]),
    employee: str | None = Query(None),
    status: str | None = Query(None, examples=["approved"]),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(100, ge=1, le=500, description="Items per page"),
    db: Session = Depends(get_db),
):
    emp_id = employee_id or employee
    q = select(LeaveRequest)
    if emp_id:
        q = q.where(LeaveRequest.employee_id == emp_id)
    if status:
        q = q.where(LeaveRequest.status == status)
    rows = db.scalars(q.order_by(LeaveRequest.start_date.desc()).offset((page - 1) * size).limit(size)).all()
    return [
        {
            "leave_request_id": r.leave_request_id,
            "employee_id": r.employee_id,
            "leave_type_code": r.leave_type_code,
            "start_date": r.start_date,
            "end_date": r.end_date,
            "days": r.days,
            "status": r.status,
            "applied_on": r.applied_on,
            "approver_id": r.approver_id,
            "decided_on": r.decided_on,
        }
        for r in rows
    ]


@router.post("/leave/requests", status_code=201)
@router.post("/attendance/leave/requests", status_code=201)
def create_leave_request(
    body: dict,
    db: Session = Depends(get_db),
):
    """Apply for leave. Body: leave_request_id, employee_id, leave_type_code, start_date, end_date, reason."""
    try:
        req = svc.apply_leave(
            db,
            leave_request_id=body.get("leave_request_id") or f"LR-{body['employee_id']}-{body['start_date']}",
            employee_id=body["employee_id"],
            leave_type_code=body["leave_type_code"],
            start_date=date.fromisoformat(body["start_date"]),
            end_date=date.fromisoformat(body["end_date"]),
            reason=body.get("reason"),
            convert_to_lop_if_insufficient=bool(body.get("convert_to_lop_if_insufficient", False)),
        )
        db.commit()
        return {
            "leave_request_id": req.leave_request_id,
            "status": req.status,
            "days": req.days,
            "leave_type_code": req.leave_type_code,
        }
    except svc.LeaveError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/leave/requests/{leave_request_id}/approve")
@router.post("/attendance/leave/requests/{leave_request_id}/approve")
def approve_leave(
    leave_request_id: str,
    body: dict,
    db: Session = Depends(get_db),
):
    try:
        req = svc.approve_leave(db, leave_request_id, approver_id=body["approver_id"])
        db.commit()
        return {"leave_request_id": req.leave_request_id, "status": req.status}
    except svc.LeaveError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/leave/requests/{leave_request_id}/reject")
@router.post("/attendance/leave/requests/{leave_request_id}/reject")
def reject_leave(
    leave_request_id: str,
    body: dict,
    db: Session = Depends(get_db),
):
    try:
        req = svc.reject_leave(db, leave_request_id, approver_id=body["approver_id"])
        db.commit()
        return {"leave_request_id": req.leave_request_id, "status": req.status}
    except svc.LeaveError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/leave/requests/{leave_request_id}/cancel")
@router.post("/attendance/leave/requests/{leave_request_id}/cancel")
def cancel_leave(
    leave_request_id: str,
    db: Session = Depends(get_db),
):
    try:
        req = svc.cancel_leave(db, leave_request_id)
        db.commit()
        return {"leave_request_id": req.leave_request_id, "status": req.status}
    except svc.LeaveError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
