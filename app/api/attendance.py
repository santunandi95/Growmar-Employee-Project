"""Attendance and leave API endpoints — Task 6."""
from __future__ import annotations

from datetime import date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.attendance import Attendance, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.services import attendance_service as svc

router = APIRouter(prefix="/attendance", tags=["Attendance & Leave"])


def get_db():
    with SessionLocal() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


# ─── Attendance ──────────────────────────────────────────────────────────────

@router.get("")
def list_attendance(
    employee_id: str = Query(..., description="Employee ID"),
    year: int = Query(..., description="Year"),
    month: int = Query(..., ge=1, le=12, description="Month (1-12)"),
    db: Session = Depends(get_db),
):
    """Return all attendance records for one employee and month."""
    from app.services.attendance_service import _month_bounds
    start, end = _month_bounds(year, month)
    rows = db.scalars(
        select(Attendance).where(
            Attendance.employee_id == employee_id,
            Attendance.attendance_date >= start,
            Attendance.attendance_date <= end,
        ).order_by(Attendance.attendance_date)
    ).all()
    return [
        {
            "attendance_id": r.attendance_id,
            "employee_id": r.employee_id,
            "attendance_date": r.attendance_date,
            "status": r.status,
            "data_quality_flag": r.data_quality_flag,
            "hours_worked": str(r.hours_worked) if r.hours_worked else None,
            "overtime_hours": str(r.overtime_hours) if r.overtime_hours else None,
            "late_flag": r.late_flag,
        }
        for r in rows
    ]


@router.get("/summary")
def attendance_summary(
    employee_id: str = Query(...),
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
):
    """Return monthly attendance summary for one employee."""
    s = svc.monthly_summary(employee_id, year, month, db)
    return {
        "employee_id": s.employee_id,
        "year": s.year,
        "month": s.month,
        "days_present": s.days_present,
        "days_wfh": s.days_wfh,
        "days_absent_lop": s.days_absent,
        "days_paid_leave": s.days_paid_leave,
        "days_unpaid_leave": s.days_unpaid_leave,
        "half_days_unpaid": s.half_days_unpaid,
        "late_arrivals": s.late_arrivals,
        "overtime_hours": str(s.overtime_hours),
        "lop_days": str(s.lop_days),
        "total_records": s.total_records,
    }


# ─── Holidays ────────────────────────────────────────────────────────────────

@router.get("/holidays")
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


# ─── Leave Types ─────────────────────────────────────────────────────────────

@router.get("/leave/types")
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
def leave_balance(
    employee_id: str = Query(...),
    financial_year: str = Query(..., description="e.g. FY2026-27"),
    db: Session = Depends(get_db),
):
    bal = db.get(LeaveBalance, (employee_id, financial_year))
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
        "el_balance": str(bal.el_balance) if bal.el_balance else None,
        "pending_days": bal.pending_days,
    }


@router.get("/leave/requests")
def list_leave_requests(
    employee_id: str = Query(...),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
):
    q = select(LeaveRequest).where(LeaveRequest.employee_id == employee_id)
    if status:
        q = q.where(LeaveRequest.status == status)
    rows = db.scalars(q.order_by(LeaveRequest.start_date.desc())).all()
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


@router.post("/leave/requests")
def create_leave_request(
    body: dict,
    db: Session = Depends(get_db),
):
    """Apply for leave. Body: leave_request_id, employee_id, leave_type_code, start_date, end_date, reason."""
    try:
        req = svc.apply_leave(
            db,
            leave_request_id=body["leave_request_id"],
            employee_id=body["employee_id"],
            leave_type_code=body["leave_type_code"],
            start_date=date.fromisoformat(body["start_date"]),
            end_date=date.fromisoformat(body["end_date"]),
            reason=body.get("reason"),
        )
        db.commit()
        return {"leave_request_id": req.leave_request_id, "status": req.status, "days": req.days}
    except svc.LeaveError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/leave/requests/{leave_request_id}/approve")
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
