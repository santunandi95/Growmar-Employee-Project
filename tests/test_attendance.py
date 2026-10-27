"""Tests for Task 6: Attendance and leave service.

Hand-count verification for 3 employees + leave state flow tests.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.models.attendance import Attendance, Holiday, LeaveRequest, LeaveType, LeaveBalance
from app.services import attendance_service as svc


# ──────────────────────────────────────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def leave_setup(org, db):
    """Seed leave types, balances, and attendance for 3 test employees."""
    db.add_all([
        LeaveType(leave_type_code="CL", leave_type_name="Casual Leave", pay_type="Paid",
                  annual_quota_days=12, carry_forward_allowed="N"),
        LeaveType(leave_type_code="SL", leave_type_name="Sick Leave", pay_type="Paid",
                  annual_quota_days=12, carry_forward_allowed="N"),
        LeaveType(leave_type_code="EL", leave_type_name="Earned Leave", pay_type="Paid",
                  annual_quota_days=15, carry_forward_allowed="Y", max_carry_forward_days=30),
        LeaveType(leave_type_code="LOP", leave_type_name="Loss of Pay", pay_type="Unpaid",
                  annual_quota_days=0, carry_forward_allowed="N"),
    ])
    db.flush()

    # Attendance for EMP-0001 in April 2025 (30 calendar days)
    # 20 PRESENT, 5 WFH, 2 ABSENT_LOP, 1 PAID_LEAVE, 1 UNPAID_LEAVE, 1 HALF_DAY_UNPAID
    records = []
    day = date(2025, 4, 1)
    statuses = (
        ["PRESENT"] * 10
        + ["WFH"] * 5
        + ["PRESENT"] * 5
        + ["ABSENT_LOP"] * 2
        + ["PAID_LEAVE"]
        + ["UNPAID_LEAVE"]
        + ["HALF_DAY_UNPAID"]
        + ["PRESENT"] * 5  # exactly 30 days for April
    )
    for i, st in enumerate(statuses):
        records.append(Attendance(
            attendance_id=f"AT-T1-{i:04d}",
            employee_id="EMP-0001",
            attendance_date=date(2025, 4, i + 1),
            status=st,
            overtime_hours=Decimal("0.5") if st == "PRESENT" else Decimal("0"),
        ))

    # EMP-0002: all PRESENT (22 days) — straightforward case
    for i in range(22):
        records.append(Attendance(
            attendance_id=f"AT-T2-{i:04d}",
            employee_id="EMP-0002",
            attendance_date=date(2025, 4, i + 1),
            status="PRESENT",
        ))

    # EMP-0003: 2 HALF_DAY_UNPAID, rest WFH
    for i in range(20):
        records.append(Attendance(
            attendance_id=f"AT-T3-{i:04d}",
            employee_id="EMP-0003",
            attendance_date=date(2025, 4, i + 1),
            status="HALF_DAY_UNPAID" if i < 2 else "WFH",
        ))

    db.add_all(records)
    db.commit()
    return db


# ──────────────────────────────────────────────────────────────────────────────
# Task 6 – Hand-count tests
# ──────────────────────────────────────────────────────────────────────────────

class TestMonthlySummaryHandCount:
    """Hand-count verification for 3 employees."""

    def test_emp0001_absent_lop_count(self, leave_setup, db):
        s = svc.monthly_summary("EMP-0001", 2025, 4, db)
        assert s.days_absent == 2, "EMP-0001 should have 2 ABSENT_LOP days"

    def test_emp0001_lop_includes_half_day(self, leave_setup, db):
        s = svc.monthly_summary("EMP-0001", 2025, 4, db)
        # lop = 2 (ABSENT_LOP) + 1 (UNPAID) + 0.5 (HALF_DAY)
        assert s.lop_days == Decimal("3.5"), f"Expected 3.5 LOP days, got {s.lop_days}"

    def test_emp0001_paid_leave(self, leave_setup, db):
        s = svc.monthly_summary("EMP-0001", 2025, 4, db)
        assert s.days_paid_leave == 1

    def test_emp0001_wfh_count(self, leave_setup, db):
        s = svc.monthly_summary("EMP-0001", 2025, 4, db)
        assert s.days_wfh == 5

    def test_emp0002_all_present_no_lop(self, leave_setup, db):
        """EMP-0002: all PRESENT → lop_days = 0."""
        s = svc.monthly_summary("EMP-0002", 2025, 4, db)
        assert s.days_absent == 0
        assert s.lop_days == Decimal("0")

    def test_emp0003_half_days_unpaid(self, leave_setup, db):
        """EMP-0003: 2 HALF_DAY_UNPAID → lop = 1.0."""
        s = svc.monthly_summary("EMP-0003", 2025, 4, db)
        assert s.half_days_unpaid == 2
        assert s.lop_days == Decimal("1.0")


class TestCountUnpaidDays:
    def test_count_unpaid_matches_lop(self, leave_setup, db):
        lop = svc.count_unpaid_days("EMP-0001", 2025, 4, db)
        assert lop == Decimal("3.5")

    def test_no_records_returns_zero(self, org, db):
        lop = svc.count_unpaid_days("EMP-0001", 2024, 1, db)
        assert lop == Decimal("0")


# ──────────────────────────────────────────────────────────────────────────────
# Task 6 – Leave state flow
# ──────────────────────────────────────────────────────────────────────────────

class TestLeaveStateFlow:
    def _seed_leave_type(self, db):
        lt = db.get(LeaveType, "CL")
        if not lt:
            db.add(LeaveType(leave_type_code="CL", leave_type_name="Casual Leave",
                             pay_type="Paid", annual_quota_days=12))
            db.flush()

    def test_apply_leave_creates_pending(self, org, db):
        self._seed_leave_type(db)
        req = svc.apply_leave(
            db,
            leave_request_id="LR-TEST-001",
            employee_id="EMP-0001",
            leave_type_code="CL",
            start_date=date(2026, 5, 5),
            end_date=date(2026, 5, 6),
            reason="Personal work",
        )
        assert req.status == "pending"
        assert req.days == 2

    def test_approve_leave_changes_status(self, org, db):
        self._seed_leave_type(db)
        req = svc.apply_leave(
            db,
            leave_request_id="LR-TEST-002",
            employee_id="EMP-0001",
            leave_type_code="CL",
            start_date=date(2026, 5, 5),
            end_date=date(2026, 5, 5),
        )
        approved = svc.approve_leave(db, "LR-TEST-002", approver_id="EMP-0002")
        assert approved.status == "approved"
        assert approved.approver_id == "EMP-0002"

    def test_reject_leave(self, org, db):
        self._seed_leave_type(db)
        svc.apply_leave(db, leave_request_id="LR-TEST-003", employee_id="EMP-0001",
                        leave_type_code="CL", start_date=date(2026, 5, 8), end_date=date(2026, 5, 8))
        req = svc.reject_leave(db, "LR-TEST-003", approver_id="EMP-0002")
        assert req.status == "rejected"

    def test_cancel_leave(self, org, db):
        self._seed_leave_type(db)
        svc.apply_leave(db, leave_request_id="LR-TEST-004", employee_id="EMP-0001",
                        leave_type_code="CL", start_date=date(2026, 5, 6), end_date=date(2026, 5, 6))
        req = svc.cancel_leave(db, "LR-TEST-004")
        assert req.status == "cancelled"

    def test_self_approval_raises(self, org, db):
        self._seed_leave_type(db)
        svc.apply_leave(db, leave_request_id="LR-TEST-005", employee_id="EMP-0001",
                        leave_type_code="CL", start_date=date(2026, 5, 12), end_date=date(2026, 5, 12))
        with pytest.raises(svc.LeaveError, match="Approver cannot be the same"):
            svc.approve_leave(db, "LR-TEST-005", approver_id="EMP-0001")

    def test_double_approve_raises(self, org, db):
        self._seed_leave_type(db)
        svc.apply_leave(db, leave_request_id="LR-TEST-006", employee_id="EMP-0001",
                        leave_type_code="CL", start_date=date(2026, 5, 15), end_date=date(2026, 5, 15))
        svc.approve_leave(db, "LR-TEST-006", approver_id="EMP-0002")
        with pytest.raises(svc.LeaveError):
            svc.approve_leave(db, "LR-TEST-006", approver_id="EMP-0002")


# ──────────────────────────────────────────────────────────────────────────────
# Working-day logic
# ──────────────────────────────────────────────────────────────────────────────

class TestWorkingDays:
    def test_weekends_excluded(self):
        # 2025-04-05 (Sat) to 2025-04-06 (Sun) → 0 working days
        days = svc.working_days_in_range(date(2025, 4, 5), date(2025, 4, 6), set())
        assert days == 0

    def test_full_week(self):
        # Mon to Fri: 5 days
        days = svc.working_days_in_range(date(2025, 4, 7), date(2025, 4, 11), set())
        assert days == 5

    def test_holiday_excluded(self):
        # Mon to Fri with one holiday on Wednesday
        days = svc.working_days_in_range(date(2025, 4, 7), date(2025, 4, 11), {date(2025, 4, 9)})
        assert days == 4
