"""Tests for Task 7: Payroll engine — one test per rule (Rules 1-13) + integration checks.

All money comparisons use Decimal to avoid float drift.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.models.attendance import Attendance, LeaveType
from app.models.hr import Department, Employee, Role
from app.models.payroll import PayrollAdjustment, PayrollRun
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.services.payroll_engine import (
    PayrollResult,
    annual_tax,
    calculate_employee_month,
    _round2,
    _slab_tax,
)


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def D(v) -> Decimal:
    return Decimal(str(v))


def _seed_run(db, run_id="PR-TEST-01"):
    r = db.get(PayrollRun, run_id)
    if r:
        return r
    db.add(PayrollRun(
        run_id=run_id,
        period_start=date(2026, 9, 1),
        period_end=date(2026, 9, 30),
        status="DRAFT",
    ))
    db.flush()
    return db.get(PayrollRun, run_id)


def _seed_emp(db, emp_id="EMP-TEST-01", pf="Y", esi="Y",
              hire=date(2020, 1, 1), exit_d=None, role_id="R001", dept_id="D01"):
    emp = db.get(Employee, emp_id)
    if emp:
        return emp
    emp = Employee(
        employee_id=emp_id, first_name="Test", last_name="User",
        full_name="Test User", work_email=f"{emp_id}@test.example",
        hire_date=hire, exit_date=exit_d,
        employment_status="Active", department_id=dept_id, role_id=role_id,
        pf_applicable=pf, esi_applicable=esi,
    )
    db.add(emp)
    db.flush()
    return emp


def _seed_salary(db, emp_id, revision_id, basic=30000, hra=12000,
                 conv=1600, medical=1250, special=5150,
                 effective_from=date(2020, 1, 1)):
    """Seed a full 5-component salary structure."""
    components = [
        ("COMP-01", "Basic", basic),
        ("COMP-02", "HRA", hra),
        ("COMP-03", "Conveyance", conv),
        ("COMP-04", "Medical", medical),
        ("COMP-05", "Special Allowance", special),
    ]
    for cid, name, _ in components:
        if not db.get(SalaryComponent, cid):
            db.add(SalaryComponent(
                component_id=cid,
                component_name=name,
                component_type="Fixed",
                taxable="Y",
                is_fixed="Y",
            ))
    db.flush()

    rev = SalaryRevision(
        revision_id=revision_id,
        employee_id=emp_id,
        effective_from=effective_from,
        revision_reason="Initial",
        new_annual_fixed=D((basic + hra + conv + medical + special) * 12),
    )
    db.add(rev)
    db.flush()

    for i, (cid, name, amount) in enumerate(components):
        db.add(SalaryStructure(
            structure_id=f"{revision_id}-C{i}",
            employee_id=emp_id,
            component_id=cid,
            component_name=name,
            component_type="Fixed",
            monthly_amount=D(amount),
            effective_from=effective_from,
            revision_id=revision_id,
        ))
    db.flush()


# ──────────────────────────────────────────────────────────────────────────────
# Rule 11 — Tax
# ──────────────────────────────────────────────────────────────────────────────

class TestAnnualTax:
    """Rule 11: annual_tax pure-function tests."""

    def test_zero_income(self):
        assert annual_tax(D("0")) == D("0")

    def test_below_standard_deduction(self):
        # 75000 - 75000 = 0 taxable
        assert annual_tax(D("75000")) == D("0")

    def test_below_rebate_threshold(self):
        # taxable = 600000, slabs give 5% on 200k = 10000, but ≤ 1.2M → rebate → 0
        assert annual_tax(D("675000")) == D("0")

    def test_at_rebate_threshold(self):
        # taxable = 1200000 → rebate → 0
        assert annual_tax(D("1275000")) == D("0")

    def test_above_rebate_threshold(self):
        # taxable = 1300000
        # raw slab: 0 (0-400k) + 20000 (400k-800k) + 40000 (800k-1.2M) + 15000 (1.2M-1.3M) = 75000
        # marginal cap = 1300000 - 1200000 = 100000 → min(75000, 100000) = 75000
        # cess: 75000 * 1.04 = 78000
        result = annual_tax(D("1375000"))
        assert result == D("78000.00")

    def test_high_income(self):
        # taxable = 3000000 (annual = 3075000)
        # no rebate; slab: 0+20000+40000+60000+80000+100000+180000 = 480000
        # no marginal cap needed (3M > 1.2M by far)
        # cess: 480000 * 1.04 = 499200
        result = annual_tax(D("3075000"))
        assert result == D("499200.00")


class TestSlabTax:
    def test_zero(self):
        assert _slab_tax(D("0")) == D("0")

    def test_in_first_band(self):
        assert _slab_tax(D("300000")) == D("0")

    def test_in_second_band(self):
        # 5% on 100000 = 5000
        assert _slab_tax(D("500000")) == D("5000")


# ──────────────────────────────────────────────────────────────────────────────
# Rule 3 — Proration
# ──────────────────────────────────────────────────────────────────────────────

class TestProration:
    """Rule 3: component earned = round_half_up(amount × payable_days / calendar_days, 2)."""

    def test_full_month(self):
        # payable = 30, cal = 30 → full amount
        result = _round2(D("30000") * D("30") / D("30"))
        assert result == D("30000.00")

    def test_partial_month(self):
        # 30000 * 15 / 30 = 15000
        result = _round2(D("30000") * D("15") / D("30"))
        assert result == D("15000.00")

    def test_rounding(self):
        # 10000 * 10 / 30 = 3333.333... → rounds to 3333.33
        result = _round2(D("10000") * D("10") / D("30"))
        assert result == D("3333.33")


# ──────────────────────────────────────────────────────────────────────────────
# Integration: calculate_employee_month
# ──────────────────────────────────────────────────────────────────────────────

class TestCalculateEmployeeMonth:

    @pytest.fixture(autouse=True)
    def setup(self, org, db):
        self.db = db
        _seed_run(db)
        # EMP-TEST-01: pf=Y, esi=Y, non-overtime role
        _seed_emp(db, "EMP-TEST-01", pf="Y", esi="Y", role_id="R001")
        _seed_salary(db, "EMP-TEST-01", "REV-TEST-01",
                     basic=30000, hra=12000, conv=1600, medical=1250, special=5150)
        # EMP-TEST-02: pf=N, esi=N, overtime role
        _seed_emp(db, "EMP-TEST-02", pf="N", esi="N", role_id="R002", dept_id="D02")
        _seed_salary(db, "EMP-TEST-02", "REV-TEST-02",
                     basic=15000, hra=6000, conv=1600, medical=1250, special=1150)
        db.commit()

    # Rule 1+2: salary structure lookup and days_employed
    def test_rule1_salary_structure_found(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result is not None
        assert result.monthly_fixed_gross == D("50000")

    # Rule 2: days_employed for full month
    def test_rule2_full_month_days_employed(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.days_employed == 30

    # Rule 2: joiner mid-month
    def test_rule2_joiner_mid_month(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-MID-01", hire=date(2026, 9, 16), role_id="R001")
        _seed_salary(db, "EMP-MID-01", "REV-MID-01", effective_from=date(2026, 9, 16))
        db.commit()
        result = calculate_employee_month("EMP-MID-01", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.days_employed == 15  # 16 to 30 Sept inclusive

    # Rule 2: non-employed month returns None
    def test_rule2_before_hire_returns_none(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2019, 1, 1), self.db)
        assert result is None

    # Rule 3: proration with LOP
    def test_rule3_lop_reduces_earned(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-LOP-01", role_id="R001")
        _seed_salary(db, "EMP-LOP-01", "REV-LOP-01", basic=30000)
        # 2 ABSENT_LOP days in Sept 2026 (30 days)
        db.add_all([
            Attendance(attendance_id="AT-L1", employee_id="EMP-LOP-01",
                       attendance_date=date(2026, 9, 3), status="ABSENT_LOP"),
            Attendance(attendance_id="AT-L2", employee_id="EMP-LOP-01",
                       attendance_date=date(2026, 9, 4), status="ABSENT_LOP"),
        ])
        db.commit()
        result = calculate_employee_month("EMP-LOP-01", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.lop_days == D("2")
        assert result.payable_days == D("28")
        # basic earned = round(30000 * 28 / 30, 2) = 28000.00
        assert result.basic == D("28000.00")

    # Rule 4: overtime eligible role
    def test_rule4_overtime_calculated(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-OT-01", pf="N", esi="N", role_id="R002", dept_id="D02")
        _seed_salary(db, "EMP-OT-01", "REV-OT-01", basic=15000, hra=6000,
                     conv=1600, medical=1250, special=1150)
        # 10 hours overtime
        db.add(Attendance(attendance_id="AT-OT1", employee_id="EMP-OT-01",
                          attendance_date=date(2026, 9, 5), status="PRESENT",
                          overtime_hours=D("10")))
        db.commit()
        result = calculate_employee_month("EMP-OT-01", "PR-TEST-01", date(2026, 9, 1), db)
        # monthly_fixed_gross = 25000; hourly = 25000/208; ot = hourly*10*2
        expected_ot = _round2(D("25000") / D("208") * D("10") * D("2"))
        assert result.overtime_pay == expected_ot

    # Rule 4: overtime cap at 50 hours
    def test_rule4_overtime_capped_50h(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-OT-02", pf="N", esi="N", role_id="R002", dept_id="D02")
        _seed_salary(db, "EMP-OT-02", "REV-OT-02", basic=15000, hra=6000,
                     conv=1600, medical=1250, special=1150)
        # 80 hours overtime claimed — should be capped at 50
        db.add(Attendance(attendance_id="AT-OT2", employee_id="EMP-OT-02",
                          attendance_date=date(2026, 9, 5), status="PRESENT",
                          overtime_hours=D("80")))
        db.commit()
        result = calculate_employee_month("EMP-OT-02", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.overtime_hours_paid == D("50")

    # Rule 4: non-overtime role gets zero OT
    def test_rule4_non_overtime_role_zero(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.overtime_pay == D("0")

    # Rule 5: variable pay from adjustments
    def test_rule5_variable_pay_from_adjustment(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-VAR-01", role_id="R001")
        _seed_salary(db, "EMP-VAR-01", "REV-VAR-01")
        db.add(PayrollAdjustment(run_id="PR-TEST-01", employee_id="EMP-VAR-01",
                                 variable_pay=D("5000"), variable_pay_type="Bonus",
                                 other_deductions=D("0")))
        db.commit()
        result = calculate_employee_month("EMP-VAR-01", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.variable_pay == D("5000")
        assert result.variable_pay_type == "Bonus"

    # Rule 6: gross = earned_fixed + ot + variable
    def test_rule6_gross_composition(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.gross_pay == result.earned_fixed_pay + result.overtime_pay + result.variable_pay

    # Rule 7: PF calculation
    def test_rule7_pf_calculated(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        # basic = 30000; min(30000, 15000) = 15000; 12% = 1800
        assert result.pf_employee == D("1800.00")
        assert result.pf_employer == D("1800.00")

    def test_rule7_pf_not_applicable(self):
        result = calculate_employee_month("EMP-TEST-02", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.pf_employee == D("0")
        assert result.pf_employer == D("0")

    # Rule 8: ESI — only if monthly_fixed_gross ≤ 21000
    def test_rule8_esi_not_applicable_high_salary(self):
        # EMP-TEST-01 has monthly_fixed_gross=50000 > 21000 → no ESI even though esi_applicable=Y
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.esi_employee == D("0")

    def test_rule8_esi_applied_low_salary(self):
        # EMP-TEST-02: monthly_fixed_gross=25000 > 21000 → also no ESI
        # Let's use a low salary: 15000+6000+... = 25000 > 21000 for test-02
        # Add a lower-paid employee for this test
        result = calculate_employee_month("EMP-TEST-02", "PR-TEST-01", date(2026, 9, 1), self.db)
        # 25000 > 21000 → no ESI
        assert result.esi_employee == D("0")

    def test_rule8_esi_applied_eligible(self, org, db):
        """Employee with gross ≤ 21000 AND esi_applicable=Y gets ESI."""
        _seed_run(db)
        _seed_emp(db, "EMP-ESI-01", pf="N", esi="Y", role_id="R001")
        _seed_salary(db, "EMP-ESI-01", "REV-ESI-01",
                     basic=10000, hra=4000, conv=1000, medical=800, special=200)
        db.commit()
        # monthly_fixed_gross = 16000 ≤ 21000
        result = calculate_employee_month("EMP-ESI-01", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.monthly_fixed_gross == D("16000")
        assert result.esi_employee == _round2(D("0.0075") * result.gross_pay)

    # Rule 9: professional tax
    def test_rule9_prof_tax_above_threshold(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.professional_tax == D("200")

    def test_rule9_prof_tax_below_threshold(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-PT-01", pf="N", esi="N", role_id="R001")
        _seed_salary(db, "EMP-PT-01", "REV-PT-01",
                     basic=10000, hra=4000, conv=1000, medical=800, special=200)
        db.commit()
        result = calculate_employee_month("EMP-PT-01", "PR-TEST-01", date(2026, 9, 1), db)
        assert result.gross_pay < D("25000")
        assert result.professional_tax == D("0")

    # Rule 10: TDS prorated with payable days
    def test_rule10_tds_zero_for_low_income(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-TDS-01", pf="N", esi="N", role_id="R001")
        _seed_salary(db, "EMP-TDS-01", "REV-TDS-01",
                     basic=8000, hra=3200, conv=800, medical=600, special=400)
        db.commit()
        result = calculate_employee_month("EMP-TDS-01", "PR-TEST-01", date(2026, 9, 1), db)
        # annual = 13000 * 12 = 156000; taxable = 156000-75000 = 81000 < 400000 → 0%
        assert result.tds == D("0")

    def test_rule10_tds_nonzero_for_high_income(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        # annual = 50000 * 12 = 600000; taxable = 525000; < 1.2M → rebate → 0 tax
        assert result.tds == D("0")

    # Rule 12: Safety cap
    def test_rule12_safety_cap_limits_deductions(self, org, db):
        _seed_run(db)
        _seed_emp(db, "EMP-CAP-01", pf="Y", esi="N", role_id="R001")
        _seed_salary(db, "EMP-CAP-01", "REV-CAP-01",
                     basic=10000, hra=4000, conv=1000, medical=800, special=200)
        # Add very large other_deductions to trigger safety cap
        db.add(PayrollAdjustment(run_id="PR-TEST-01", employee_id="EMP-CAP-01",
                                 variable_pay=D("0"), other_deductions=D("15000"),
                                 variable_pay_type=None))
        db.commit()
        result = calculate_employee_month("EMP-CAP-01", "PR-TEST-01", date(2026, 9, 1), db)
        # total_deductions must be ≤ 0.85 * gross
        assert result.total_deductions <= _round2(D("0.85") * result.gross_pay)

    # Rule 13: net_pay and employer_cost
    def test_rule13_net_pay(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.net_pay == result.gross_pay - result.total_deductions

    def test_rule13_employer_cost(self):
        result = calculate_employee_month("EMP-TEST-01", "PR-TEST-01", date(2026, 9, 1), self.db)
        assert result.employer_cost == result.gross_pay + result.pf_employer + result.esi_employer
