"""Attendance and leave business logic — Task 6.

Rules (documented in README Assumptions):
- MISSING_CHECKOUT rows keep their recorded attendance status (PRESENT/WFH/HALF_DAY_UNPAID)
  and default missing hours_worked to 8.00 hours (or if status itself is 'MISSING_CHECKOUT',
  treat as full-day PRESENT).
- LOP days = ABSENT_LOP + UNPAID_LEAVE + 0.5 × HALF_DAY_UNPAID rows in that month.
- Weekends (Sat/Sun) and company holidays are excluded from leave day-counting.
- Leave state flow: pending -> approved / rejected / cancelled.
- Approving leave deducts from LeaveBalance (CL, SL, EL); cancelling an approved request
  restores the balance; insufficient balance is rejected (or converted to LOP when requested).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attendance import Attendance, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.models.hr import Employee


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    return start, end


def _parse_year_month(
    year_or_month: int | str,
    month: int | Session | None = None,
    db: Session | None = None,
) -> tuple[int, int, Session]:
    """Support both (emp, year, month, db) and (emp, 'YYYY-MM', db)."""
    if isinstance(year_or_month, str):
        parts = year_or_month.strip().split("-")
        yr, mo = int(parts[0]), int(parts[1])
        session = month if isinstance(month, Session) else db
        if session is None:
            raise ValueError("Database session 'db' is required.")
        return yr, mo, session
    if not isinstance(month, int) or db is None:
        raise ValueError("Expected (employee_id, year, month, db) or (employee_id, 'YYYY-MM', db).")
    return int(year_or_month), int(month), db


def financial_year_for(d: date) -> str:
    """Return Indian financial year code (e.g. 'FY2026-27') for a given date."""
    if d.month >= 4:
        return f"FY{d.year}-{str(d.year + 1)[-2:]}"
    return f"FY{d.year - 1}-{str(d.year)[-2:]}"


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
    if end < start:
        return 0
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
    days_present: int       # PRESENT rows (including status='MISSING_CHECKOUT')
    days_wfh: int           # WFH rows
    days_absent: int        # ABSENT_LOP rows
    days_paid_leave: int    # PAID_LEAVE rows
    days_unpaid_leave: int  # UNPAID_LEAVE rows
    half_days_unpaid: int   # HALF_DAY_UNPAID rows
    late_arrivals: int      # late_flag == 'Y'
    overtime_hours: Decimal
    lop_days: Decimal       # = absent_lop + unpaid_leave + 0.5 * half_day_unpaid
    total_records: int
    missing_checkouts: int = 0

    @property
    def days_worked(self) -> int:
        """Total days worked (in-office present + work from home)."""
        return self.days_present + self.days_wfh


def monthly_summary(
    employee_id: str,
    year: int | str,
    month: int | Session | None = None,
    db: Session | None = None,
) -> MonthlySummary:
    """Return attendance summary for one employee for one calendar month.

    Accepts either:
      monthly_summary(employee_id, 2026, 9, db)
      monthly_summary(employee_id, "2026-09", db)
    """
    yr, mo, session = _parse_year_month(year, month, db)
    start, end = _month_bounds(yr, mo)

    rows = session.scalars(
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
    missing_checkouts = 0
    overtime_total = Decimal("0")

    for r in rows:
        status = (r.status or "").strip()
        if r.data_quality_flag == "MISSING_CHECKOUT" or status == "MISSING_CHECKOUT":
            missing_checkouts += 1

        # If status itself was 'MISSING_CHECKOUT' or empty, treat as PRESENT;
        # otherwise preserve the recorded status (PRESENT, WFH, HALF_DAY_UNPAID, etc.)
        effective = "PRESENT" if status in ("", "MISSING_CHECKOUT") else status

        if effective == "PRESENT":
            days_present += 1
        elif effective == "WFH":
            days_wfh += 1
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
        year=yr,
        month=mo,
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
        missing_checkouts=missing_checkouts,
    )


def count_unpaid_days(
    employee_id: str,
    year: int | str,
    month: int | Session | None = None,
    db: Session | None = None,
) -> Decimal:
    """Return LOP days used in payroll: ABSENT_LOP + UNPAID_LEAVE + 0.5 × HALF_DAY_UNPAID."""
    s = monthly_summary(employee_id, year, month, db)
    return s.lop_days


# ──────────────────────────────────────────────────────────────────────────────
# Leave state flow & balance updates
# ──────────────────────────────────────────────────────────────────────────────

class LeaveError(Exception):
    pass


def _find_balance(db: Session, employee_id: str, start_date: date) -> LeaveBalance | None:
    fy = financial_year_for(start_date)
    bal = db.get(LeaveBalance, (employee_id, fy))
    if bal is not None:
        return bal
    return db.scalars(
        select(LeaveBalance)
        .where(LeaveBalance.employee_id == employee_id)
        .order_by(LeaveBalance.as_of_date.desc())
    ).first()


def _available_for_type(bal: LeaveBalance, code: str) -> Decimal | None:
    code = code.upper()
    if code == "CL":
        return Decimal(str(bal.cl_balance or 0))
    if code == "SL":
        return Decimal(str(bal.sl_balance or 0))
    if code == "EL":
        return Decimal(str(bal.el_balance or 0))
    return None


def _deduct_balance(bal: LeaveBalance, code: str, days: int) -> None:
    code = code.upper()
    if code == "CL":
        bal.cl_used = (bal.cl_used or 0) + days
        bal.cl_balance = (bal.cl_balance or 0) - days
    elif code == "SL":
        bal.sl_used = (bal.sl_used or 0) + days
        bal.sl_balance = (bal.sl_balance or 0) - days
    elif code == "EL":
        bal.el_used_fy = (bal.el_used_fy or 0) + days
        bal.el_balance = Decimal(str(bal.el_balance or 0)) - Decimal(days)


def _restore_balance(bal: LeaveBalance, code: str, days: int) -> None:
    code = code.upper()
    if code == "CL":
        bal.cl_used = max(0, (bal.cl_used or 0) - days)
        bal.cl_balance = (bal.cl_balance or 0) + days
    elif code == "SL":
        bal.sl_used = max(0, (bal.sl_used or 0) - days)
        bal.sl_balance = (bal.sl_balance or 0) + days
    elif code == "EL":
        bal.el_used_fy = max(0, (bal.el_used_fy or 0) - days)
        bal.el_balance = Decimal(str(bal.el_balance or 0)) + Decimal(days)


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
    convert_to_lop_if_insufficient: bool = False,
) -> LeaveRequest:
    """Create a new leave request in 'pending' state.

    - Skips weekends and holidays when counting working days.
    - Rejects overlapping active leave requests.
    - Checks LeaveBalance (if present for the employee): rejects when balance < days
      (or converts to LOP if convert_to_lop_if_insufficient=True).
    """
    if end_date < start_date:
        raise LeaveError("end_date cannot be before start_date.")

    holidays = get_holidays(db, start_date, end_date)
    days = working_days_in_range(start_date, end_date, holidays)
    if days <= 0:
        raise LeaveError("No working days in the requested leave range (weekends/holidays excluded).")

    # Check overlapping pending/approved requests for the same employee
    existing = db.scalars(
        select(LeaveRequest).where(
            LeaveRequest.employee_id == employee_id,
            func.lower(LeaveRequest.status).in_(["pending", "approved"]),
            LeaveRequest.start_date <= end_date,
            LeaveRequest.end_date >= start_date,
        )
    ).first()
    if existing is not None:
        raise LeaveError(
            f"Overlapping leave request {existing.leave_request_id} already exists "
            f"({existing.start_date} to {existing.end_date})."
        )

    effective_code = leave_type_code.upper()
    bal = _find_balance(db, employee_id, start_date)
    if bal is not None:
        avail = _available_for_type(bal, effective_code)
        if avail is not None and avail < Decimal(days):
            if convert_to_lop_if_insufficient and db.get(LeaveType, "LOP") is not None:
                effective_code = "LOP"
            else:
                raise LeaveError(
                    f"Insufficient {effective_code} balance: requested {days} days, available {avail}."
                )
        bal.pending_days = (bal.pending_days or 0) + days

    req = LeaveRequest(
        leave_request_id=leave_request_id,
        employee_id=employee_id,
        leave_type_code=effective_code,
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


def approve_leave(
    db: Session,
    leave_request_id: str,
    approver_id: str,
    decided_on: date | None = None,
) -> LeaveRequest:
    """Approve a pending leave request and deduct from the employee's LeaveBalance."""
    req = _get_request_or_raise(db, leave_request_id)
    if (req.status or "").lower() != "pending":
        raise LeaveError(f"Cannot approve request in status '{req.status}'.")
    if req.employee_id == approver_id:
        raise LeaveError("Approver cannot be the same as the requester.")

    bal = _find_balance(db, req.employee_id, req.start_date)
    if bal is not None:
        avail = _available_for_type(bal, req.leave_type_code)
        if avail is not None and avail < Decimal(req.days):
            raise LeaveError(
                f"Insufficient {req.leave_type_code} balance: need {req.days}, available {avail}."
            )
        _deduct_balance(bal, req.leave_type_code, req.days)
        bal.pending_days = max(0, (bal.pending_days or 0) - req.days)

    req.status = "approved"
    req.approver_id = approver_id
    req.decided_on = decided_on or date.today()
    db.flush()
    return req


def reject_leave(
    db: Session,
    leave_request_id: str,
    approver_id: str,
    decided_on: date | None = None,
) -> LeaveRequest:
    """Reject a pending leave request and release pending days."""
    req = _get_request_or_raise(db, leave_request_id)
    if (req.status or "").lower() != "pending":
        raise LeaveError(f"Cannot reject request in status '{req.status}'.")
    if req.employee_id == approver_id:
        raise LeaveError("Approver cannot be the same as the requester.")

    bal = _find_balance(db, req.employee_id, req.start_date)
    if bal is not None:
        bal.pending_days = max(0, (bal.pending_days or 0) - req.days)

    req.status = "rejected"
    req.approver_id = approver_id
    req.decided_on = decided_on or date.today()
    db.flush()
    return req


def cancel_leave(db: Session, leave_request_id: str) -> LeaveRequest:
    """Cancel a pending or approved leave request; restores balance if it was approved."""
    req = _get_request_or_raise(db, leave_request_id)
    prev_status = (req.status or "").lower()
    if prev_status not in ("pending", "approved"):
        raise LeaveError(f"Cannot cancel request in status '{req.status}'.")

    bal = _find_balance(db, req.employee_id, req.start_date)
    if bal is not None:
        if prev_status == "approved":
            _restore_balance(bal, req.leave_type_code, req.days)
        elif prev_status == "pending":
            bal.pending_days = max(0, (bal.pending_days or 0) - req.days)

    req.status = "cancelled"
    db.flush()
    return req
