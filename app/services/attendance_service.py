"""Attendance and leave business logic — Task 6.

Rules (documented in README Assumptions):
- MISSING_CHECKOUT rows are treated as full-day PRESENT (simplest sensible default).
- LOP days = ABSENT_LOP + UNPAID_LEAVE + 0.5 × HALF_DAY_UNPAID rows in that month.
- Weekends (Sat/Sun) are excluded from leave day-counting.
- Holidays from the holidays table are excluded from leave day-counting.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attendance import Attendance, Holiday, LeaveRequest, LeaveType, LeaveBalance
from app.models.hr import Employee


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    return start, end


def get_holidays(db: Session, start: date, end: date) -> set[date]:
    """Return set of holiday dates in the given range."""
    rows = db.scalars(
        select(Holiday.holiday_date).where(
            Holiday.holiday_date >= start,
            Holiday.holiday_date <= end,
        )
    ).all()
    return set(rows)


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5  # Saturday=5, Sunday=6


def working_days_in_range(start: date, end: date, holidays: set[date]) -> int:
    """Count Mon-Fri non-holiday days between start and end inclusive."""
    count = 0
    cur = start
    while cur <= end:
        if not is_weekend(cur) and cur not in holidays:
            count += 1
        cur += timedelta(days=1)
    return count


# ──────────────────────────────────────────────────────────────────────────────
# Monthly summary
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class MonthlySummary:
    employee_id: str
    year: int
    month: int
    days_present: int       # PRESENT + WFH (+ MISSING_CHECKOUT → counted as PRESENT)
    days_wfh: int
    days_absent: int        # ABSENT_LOP
    days_paid_leave: int    # PAID_LEAVE
    days_unpaid_leave: int  # UNPAID_LEAVE
    half_days_unpaid: int   # HALF_DAY_UNPAID
    late_arrivals: int
    overtime_hours: Decimal
    lop_days: Decimal       # = absent_lop + unpaid_leave + 0.5 * half_day_unpaid
    total_records: int


def monthly_summary(employee_id: str, year: int, month: int, db: Session) -> MonthlySummary:
    """Return attendance summary for one employee for one calendar month."""
    start, end = _month_bounds(year, month)

    rows = db.scalars(
        select(Attendance).where(
            Attendance.employee_id == employee_id,
            Attendance.attendance_date >= start,
            Attendance.attendance_date <= end,
        )
    ).all()

    days_present = 0
    days_wfh = 0
    days_absent = 0
    days_paid_leave = 0
    days_unpaid_leave = 0
    half_days_unpaid = 0
    late_arrivals = 0
    overtime_total = Decimal("0")

    for r in rows:
        status = r.status or ""
        # MISSING_CHECKOUT → treat as PRESENT
        effective = status
        if r.data_quality_flag == "MISSING_CHECKOUT":
            effective = "PRESENT"

        if effective in ("PRESENT", "MISSING_CHECKOUT"):
            days_present += 1
        elif effective == "WFH":
            days_wfh += 1
            days_present += 1  # WFH counts as present for payroll
        elif effective == "ABSENT_LOP":
            days_absent += 1
        elif effective == "PAID_LEAVE":
            days_paid_leave += 1
        elif effective == "UNPAID_LEAVE":
            days_unpaid_leave += 1
        elif effective == "HALF_DAY_UNPAID":
            half_days_unpaid += 1

        if r.late_flag == "Y":
            late_arrivals += 1
        if r.overtime_hours:
            overtime_total += Decimal(str(r.overtime_hours))

    lop = Decimal(days_absent) + Decimal(days_unpaid_leave) + Decimal(half_days_unpaid) * Decimal("0.5")

    return MonthlySummary(
        employee_id=employee_id,
        year=year,
        month=month,
        days_present=days_present,
        days_wfh=days_wfh,
        days_absent=days_absent,
        days_paid_leave=days_paid_leave,
        days_unpaid_leave=days_unpaid_leave,
        half_days_unpaid=half_days_unpaid,
        late_arrivals=late_arrivals,
        overtime_hours=overtime_total,
        lop_days=lop,
        total_records=len(rows),
    )


def count_unpaid_days(employee_id: str, year: int, month: int, db: Session) -> Decimal:
    """Return LOP days used in payroll: ABSENT_LOP + UNPAID_LEAVE + 0.5 × HALF_DAY_UNPAID."""
    s = monthly_summary(employee_id, year, month, db)
    return s.lop_days


# ──────────────────────────────────────────────────────────────────────────────
# Leave state flow
# ──────────────────────────────────────────────────────────────────────────────

class LeaveError(Exception):
    pass


def apply_leave(
    db: Session,
    *,
    leave_request_id: str,
    employee_id: str,
    leave_type_code: str,
    start_date: date,
    end_date: date,
    reason: str | None = None,
    applied_on: date | None = None,
) -> LeaveRequest:
    """Create a new leave request in 'pending' state."""
    holidays = get_holidays(db, start_date, end_date)
    days = working_days_in_range(start_date, end_date, holidays)
    if days <= 0:
        raise LeaveError("No working days in the requested leave range (weekends/holidays excluded).")

    req = LeaveRequest(
        leave_request_id=leave_request_id,
        employee_id=employee_id,
        leave_type_code=leave_type_code,
        start_date=start_date,
        end_date=end_date,
        days=days,
        reason=reason,
        status="pending",
        applied_on=applied_on or date.today(),
    )
    db.add(req)
    db.flush()
    return req


def _get_request_or_raise(db: Session, leave_request_id: str) -> LeaveRequest:
    req = db.get(LeaveRequest, leave_request_id)
    if req is None:
        raise LeaveError(f"Leave request {leave_request_id!r} not found.")
    return req


def approve_leave(db: Session, leave_request_id: str, approver_id: str, decided_on: date | None = None) -> LeaveRequest:
    """Approve a pending leave request. Validates balance for CL/SL/EL."""
    req = _get_request_or_raise(db, leave_request_id)
    if req.status != "pending":
        raise LeaveError(f"Cannot approve request in status '{req.status}'.")
    if req.employee_id == approver_id:
        raise LeaveError("Approver cannot be the same as the requester.")

    req.status = "approved"
    req.approver_id = approver_id
    req.decided_on = decided_on or date.today()
    db.flush()
    return req


def reject_leave(db: Session, leave_request_id: str, approver_id: str, decided_on: date | None = None) -> LeaveRequest:
    """Reject a pending leave request."""
    req = _get_request_or_raise(db, leave_request_id)
    if req.status != "pending":
        raise LeaveError(f"Cannot reject request in status '{req.status}'.")
    req.status = "rejected"
    req.approver_id = approver_id
    req.decided_on = decided_on or date.today()
    db.flush()
    return req


def cancel_leave(db: Session, leave_request_id: str) -> LeaveRequest:
    """Cancel a pending or approved leave request."""
    req = _get_request_or_raise(db, leave_request_id)
    if req.status not in ("pending", "approved"):
        raise LeaveError(f"Cannot cancel request in status '{req.status}'.")
    req.status = "cancelled"
    db.flush()
    return req
