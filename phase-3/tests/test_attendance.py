"""Tests for Task 6: Attendance and leave service.

Includes:
- Hand-count verification for 3 real employees from data/seed/csv/attendance.csv
- Synthetic edge-case hand-count verification
- Leave state flow: apply, approve, reject, cancel
- Leave balance deduction on approval, restoration on cancel, insufficient balance rejection
- Overlapping leave request rejection
- Weekend and holiday exclusion
- Attendance and leave API endpoints
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import pandas as pd
import pytest

from app.models.attendance import Attendance, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.models.hr import Employee
from app.services import attendance_service as svc
from scripts.common import ROOT, convert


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
# Task 6 – Hand-count tests (Synthetic + Real CSV)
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

    @pytest.mark.parametrize(
        "emp_id,present,wfh,paid_leave,absent_lop,late,ot,lop",
        [
            ("EMP-0002", 3, 18, 0, 0, 2, Decimal("0.00"), Decimal("0.0")),
            ("EMP-0013", 18, 1, 1, 1, 2, Decimal("0.00"), Decimal("1.0")),
            ("EMP-0092", 8, 1, 12, 0, 1, Decimal("8.00"), Decimal("0.0")),
        ],
    )
    def test_real_csv_three_employees_2026_09(
        self, org, db, emp_id, present, wfh, paid_leave, absent_lop, late, ot, lop
    ):
        """Verify monthly_summary against hand-counted rows from data/seed/csv/attendance.csv for 2026-09."""
        if not db.get(Employee, emp_id):
            db.add(Employee(
                employee_id=emp_id, first_name="Real", last_name=emp_id,
                full_name=f"Real {emp_id}", work_email=f"{emp_id.lower()}@znova-demo.example",
                hire_date=date(2020, 1, 1), employment_status="Active",
                department_id="D01", role_id="R001",
            ))
            db.flush()

        csv_path = ROOT / "data" / "seed" / "csv" / "attendance.csv"
        if not csv_path.exists():
            csv_path = ROOT / "exports" / "attendance.csv"
        df = pd.read_csv(csv_path)
        sub = df[(df["employee_id"] == emp_id) & (df["attendance_date"].str.startswith("2026-09"))].copy()
        sub["attendance_date"] = pd.to_datetime(sub["attendance_date"])
        sub["data_quality_flag"] = sub["data_quality_flag"].where(sub["data_quality_flag"].notna(), None)
        sub["leave_type_code"] = sub["leave_type_code"].where(sub["leave_type_code"].notna(), None)

        for r in convert(sub, Attendance.__table__):
            db.add(Attendance(**r))
        db.commit()

        s = svc.monthly_summary(emp_id, "2026-09", db)
        assert s.days_present == present
        assert s.days_wfh == wfh
        assert s.days_paid_leave == paid_leave
        assert s.days_absent == absent_lop
        assert s.late_arrivals == late
        assert s.overtime_hours == ot
        assert s.lop_days == lop
        assert s.total_records == 21


class TestCountUnpaidDays:
    def test_count_unpaid_matches_lop(self, leave_setup, db):
        lop = svc.count_unpaid_days("EMP-0001", 2025, 4, db)
        assert lop == Decimal("3.5")

    def test_no_records_returns_zero(self, org, db):
        lop = svc.count_unpaid_days("EMP-0001", 2024, 1, db)
        assert lop == Decimal("0")


# ──────────────────────────────────────────────────────────────────────────────
# Task 6 – Leave state flow & balance updates
# ──────────────────────────────────────────────────────────────────────────────

class TestLeaveStateFlow:
    def _seed_leave_type(self, db):
        for code, name, pay, quota in [
            ("CL", "Casual Leave", "Paid", 12),
            ("SL", "Sick Leave", "Paid", 12),
            ("EL", "Earned Leave", "Paid", 15),
            ("LOP", "Loss of Pay", "Unpaid", 0),
        ]:
            if not db.get(LeaveType, code):
                db.add(LeaveType(leave_type_code=code, leave_type_name=name,
                                 pay_type=pay, annual_quota_days=quota))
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

    def test_approve_leave_changes_status_and_deducts_balance(self, org, db):
        self._seed_leave_type(db)
        bal = LeaveBalance(
            employee_id="EMP-0001",
            as_of_date=date(2026, 9, 30),
            financial_year="FY2026-27",
            cl_entitlement=12, cl_used=2, cl_balance=10,
            sl_entitlement=12, sl_used=0, sl_balance=12,
            el_used_fy=0, el_balance=Decimal("15.0"),
            pending_days=0,
        )
        db.add(bal)
        db.flush()

        req = svc.apply_leave(
            db,
            leave_request_id="LR-TEST-002",
            employee_id="EMP-0001",
            leave_type_code="CL",
            start_date=date(2026, 5, 5),
            end_date=date(2026, 5, 6),  # 2 working days
        )
        assert bal.pending_days == 2

        approved = svc.approve_leave(db, "LR-TEST-002", approver_id="EMP-0002")
        assert approved.status == "approved"
        assert approved.approver_id == "EMP-0002"
        assert bal.cl_used == 4
        assert bal.cl_balance == 8
        assert bal.pending_days == 0

    def test_insufficient_balance_rejected(self, org, db):
        self._seed_leave_type(db)
        db.add(LeaveBalance(
            employee_id="EMP-0001",
            as_of_date=date(2026, 9, 30),
            financial_year="FY2026-27",
            cl_entitlement=12, cl_used=11, cl_balance=1,
            sl_entitlement=12, sl_used=0, sl_balance=12,
            el_used_fy=0, el_balance=Decimal("15.0"),
            pending_days=0,
        ))
        db.flush()

        with pytest.raises(svc.LeaveError, match="Insufficient CL balance"):
            svc.apply_leave(
                db,
                leave_request_id="LR-TEST-LOW",
                employee_id="EMP-0001",
                leave_type_code="CL",
                start_date=date(2026, 5, 5),
                end_date=date(2026, 5, 6),  # needs 2 days, has 1
            )

    def test_cancel_after_approval_restores_balance(self, org, db):
        self._seed_leave_type(db)
        bal = LeaveBalance(
            employee_id="EMP-0001",
            as_of_date=date(2026, 9, 30),
            financial_year="FY2026-27",
            cl_entitlement=12, cl_used=0, cl_balance=12,
            sl_entitlement=12, sl_used=0, sl_balance=12,
            el_used_fy=0, el_balance=Decimal("15.0"),
            pending_days=0,
        )
        db.add(bal)
        db.flush()

        svc.apply_leave(
            db, leave_request_id="LR-TEST-RESTORE", employee_id="EMP-0001",
            leave_type_code="CL", start_date=date(2026, 5, 5), end_date=date(2026, 5, 6),
        )
        svc.approve_leave(db, "LR-TEST-RESTORE", approver_id="EMP-0002")
        assert bal.cl_balance == 10
        assert bal.cl_used == 2

        svc.cancel_leave(db, "LR-TEST-RESTORE")
        assert bal.cl_balance == 12
        assert bal.cl_used == 0

    def test_overlapping_leave_request_rejected(self, org, db):
        self._seed_leave_type(db)
        svc.apply_leave(
            db, leave_request_id="LR-OV-1", employee_id="EMP-0001",
            leave_type_code="CL", start_date=date(2026, 5, 5), end_date=date(2026, 5, 7),
        )
        with pytest.raises(svc.LeaveError, match="Overlapping leave request"):
            svc.apply_leave(
                db, leave_request_id="LR-OV-2", employee_id="EMP-0001",
                leave_type_code="CL", start_date=date(2026, 5, 6), end_date=date(2026, 5, 8),
            )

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
# Working-day logic & API endpoints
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

    def test_attendance_and_leave_api_routes(self, leave_setup, client, db):
        db.add(Holiday(holiday_date=date(2025, 4, 14), holiday_name="Tamil New Year", holiday_type="Regional"))
        db.commit()

        r1 = client.get("/api/v1/attendance/summary?employee=EMP-0001&month=2025-04")
        assert r1.status_code == 200
        assert r1.json()["lop_days"] == "3.5"

        r2 = client.get("/api/v1/holidays?year=2025")
        assert r2.status_code == 200
        assert len(r2.json()) == 1

        r3 = client.post("/api/v1/leave/requests", json={
            "leave_request_id": "LR-API-1",
            "employee_id": "EMP-0002",
            "leave_type_code": "CL",
            "start_date": "2025-04-14",  # Holiday!
            "end_date": "2025-04-15",    # 1 working day (14th is holiday)
            "reason": "Festival",
        })
        assert r3.status_code == 201
        assert r3.json()["days"] == 1
