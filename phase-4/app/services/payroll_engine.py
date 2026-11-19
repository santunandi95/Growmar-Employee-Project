"""Payroll calculation engine â€” Task 7.

Rules (all money uses Decimal with ROUND_HALF_UP, never float):

1.  Fixed components from salary_structures valid on the first day of the month
    (for joiners: hire_date if hire_date > month_start, else month_start).
2.  days_employed = (min(exit_date, month_end) - max(hire_date, month_start)).days + 1
    (clamped to [0, calendar_days])
    lop_days from attendance; payable_days = max(0, days_employed - lop_days)
3.  Each component earned = round_half_up(monthly_amount Ã— payable_days / calendar_days, 2)
    earned_fixed_pay = sum of 5 rounded components
4.  Overtime: roles with overtime_eligible='Y' only; hours = min(50, total OT hours in month)
    overtime_pay = round(hours Ã— (monthly_fixed_gross / 208) Ã— 2, 2)
5.  variable_pay and other_deductions from payroll_adjustments table
6.  gross_pay = earned_fixed + overtime + variable
7.  PF (pf_applicable='Y' employees only):
      employee = employer = round(0.12 Ã— min(basic_earned, 15000), 2)
8.  ESI (esi_applicable='Y', monthly_fixed_gross â‰¤ 21000):
      employee = round(0.0075 Ã— gross, 2)
      employer = round(0.0325 Ã— gross, 2)
9.  Professional tax: 200 if gross â‰¥ 25000 else 0
10. TDS = round(annual_tax(monthly_fixed_gross Ã— 12) / 12 Ã— payable_days / calendar_days, 2)
         + variable_tds if variable_pay > 0 (variable_tds = round(annual_tax(variable_pay*12)/12, 2))
11. annual_tax(a): taxable = max(0, a - 75000)
      apply FY slabs (5%/10%/15%/20%/25%/30% above 4L bands)
      if taxable â‰¤ 1,200,000 â†’ tax = 0 (rebate); else apply marginal relief
      multiply by 1.04 (cess)
12. Safety cap: if total_deductions > 0.85 Ã— gross â†’ loan_recovery = 0 (set other_deductions = 0)
      TDS = max(0, round(0.85 Ã— gross, 2) - (pf_emp + esi_emp + prof_tax))
13. net_pay = gross - total_deductions
    employer_cost = gross + pf_employer + esi_employer
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.attendance import Attendance
from app.models.hr import Employee, EmployeeAssignment, Role
from app.models.payroll import PayrollAdjustment
from app.models.salary import SalaryStructure
from app.services.attendance_service import count_unpaid_days
from app.services.tax_rules import DEFAULT_RULES, TaxRules, annual_tax as _annual_tax, load_rules, slab_tax

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Constants (sourced from statutory_rates sheet)
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

# Defaults only: the live numbers come from the tax_slabs / tax_parameters / statutory_rates tables via
# app.services.tax_rules.load_rules(). These aliases keep older imports working.
PF_RATE = DEFAULT_RULES.pf_employee_rate
PF_WAGE_CEILING = DEFAULT_RULES.pf_wage_ceiling
ESI_EMPLOYEE_RATE = DEFAULT_RULES.esi_employee_rate
ESI_EMPLOYER_RATE = DEFAULT_RULES.esi_employer_rate
ESI_WAGE_LIMIT = DEFAULT_RULES.esi_wage_limit
PT_AMOUNT = DEFAULT_RULES.pt_amount
PT_THRESHOLD = DEFAULT_RULES.pt_threshold
OT_MULTIPLIER = DEFAULT_RULES.ot_multiplier
OT_MONTHLY_CAP = DEFAULT_RULES.ot_monthly_cap_hours
WORKING_HOURS = DEFAULT_RULES.working_hours
STANDARD_DEDUCTION = DEFAULT_RULES.standard_deduction
REBATE_THRESHOLD = DEFAULT_RULES.rebate_threshold
CESS_RATE = DEFAULT_RULES.cess_rate
SAFETY_CAP = Decimal("0.85")  # business safety rule (Rule 12), not a statutory rate: stays in code


def _D(v) -> Decimal:
    return Decimal(str(v))


def _round2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Tax helper (Rule 11): thin wrappers over the data-driven tax_rules module
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _slab_tax(taxable_income: Decimal, slabs=None) -> Decimal:
    """Raw slab tax before cess (no rebate logic). Defaults to the built-in slabs."""
    return slab_tax(taxable_income, DEFAULT_RULES.slabs if slabs is None else slabs)


def annual_tax(annual_gross: Decimal, rules: TaxRules | None = None, exact: bool = False) -> Decimal:
    """Annual income tax with rebate, marginal relief and cess (Rule 11), using `rules` (default: built-in)."""
    return _annual_tax(annual_gross, rules or DEFAULT_RULES, exact=exact)


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Payroll result dataclass
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class PayrollResult:
    employee_id: str
    run_id: str
    period_start: date
    period_end: date
    department_id: str | None = None
    role_id: str | None = None
    calendar_days: int = 0
    days_employed: int = 0
    lop_days: Decimal = field(default_factory=Decimal)
    payable_days: Decimal = field(default_factory=Decimal)
    monthly_fixed_gross: Decimal = field(default_factory=Decimal)
    basic: Decimal = field(default_factory=Decimal)
    hra: Decimal = field(default_factory=Decimal)
    conveyance: Decimal = field(default_factory=Decimal)
    medical: Decimal = field(default_factory=Decimal)
    special_allowance: Decimal = field(default_factory=Decimal)
    earned_fixed_pay: Decimal = field(default_factory=Decimal)
    overtime_hours_paid: Decimal = field(default_factory=Decimal)
    overtime_pay: Decimal = field(default_factory=Decimal)
    variable_pay: Decimal = field(default_factory=Decimal)
    variable_pay_type: str | None = None
    gross_pay: Decimal = field(default_factory=Decimal)
    pf_employee: Decimal = field(default_factory=Decimal)
    esi_employee: Decimal = field(default_factory=Decimal)
    professional_tax: Decimal = field(default_factory=Decimal)
    tds: Decimal = field(default_factory=Decimal)
    other_deductions: Decimal = field(default_factory=Decimal)
    total_deductions: Decimal = field(default_factory=Decimal)
    net_pay: Decimal = field(default_factory=Decimal)
    pf_employer: Decimal = field(default_factory=Decimal)
    esi_employer: Decimal = field(default_factory=Decimal)
    employer_cost: Decimal = field(default_factory=Decimal)
    calculation_note: str = ""


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Main calculation
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def calculate_employee_month(
    employee_id: str,
    run_id: str,
    month_start: date,
    db: Session,
) -> PayrollResult | None:
    """Calculate full payroll for one employee for one month.

    Returns None if the employee was not employed at all during this month.
    """
    month_end = date(month_start.year, month_start.month,
                     calendar.monthrange(month_start.year, month_start.month)[1])
    cal_days = _D(month_end.day)
    rules = load_rules(db, month_start)  # dated rules from the tax tables (never hard-coded numbers)

    # â”€â”€ Employee record â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    emp: Employee | None = db.get(Employee, employee_id)
    if emp is None:
        return None

    hire = emp.hire_date
    exit_d = emp.exit_date  # None if still active

    # Check if employed at all this month
    emp_start = max(hire, month_start)
    emp_end = min(exit_d, month_end) if exit_d else month_end
    if emp_start > month_end or emp_end < month_start:
        return None

    days_employed = (emp_end - emp_start).days + 1
    days_employed = max(0, min(days_employed, int(cal_days)))

    # â”€â”€ Salary structure valid on first payable day â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    # Use hire_date if joiner mid-month, else month_start
    structure_date = emp_start  # first day actually employed in this month

    # â”€â”€ Role & Department from assignment on structure date â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    asgn = db.scalars(
        select(EmployeeAssignment).where(
            EmployeeAssignment.employee_id == employee_id,
            EmployeeAssignment.effective_from <= structure_date,
            (EmployeeAssignment.effective_to == None) | (EmployeeAssignment.effective_to >= structure_date),
        ).order_by(EmployeeAssignment.effective_from.desc())
    ).first()
    eff_role_id = asgn.role_id if (asgn and asgn.role_id) else emp.role_id
    eff_dept_id = asgn.department_id if (asgn and asgn.department_id) else emp.department_id

    role: Role | None = db.get(Role, eff_role_id) if eff_role_id else None
    overtime_eligible = (role.overtime_eligible == "Y") if role else False

    structures = db.scalars(
        select(SalaryStructure).where(
            SalaryStructure.employee_id == employee_id,
            SalaryStructure.effective_from <= structure_date,
            (SalaryStructure.effective_to == None) | (SalaryStructure.effective_to >= structure_date),
        )
    ).all()

    component_map: dict[str, Decimal] = {}
    for s in structures:
        key = (s.component_name or "").strip().upper().replace(" ", "_")
        component_map[key] = _D(s.monthly_amount)

    basic_m = Decimal("0")
    hra_m = Decimal("0")
    conv_m = Decimal("0")
    med_m = Decimal("0")
    special_m = Decimal("0")

    for s in structures:
        key = (s.component_name or "").strip().upper().replace(" ", "_")
        amt = _D(s.monthly_amount)
        if "BASIC" in key:
            basic_m += amt
        elif "HRA" in key or "HOUSE_RENT" in key:
            hra_m += amt
        elif "CONVEY" in key:
            conv_m += amt
        elif "MEDIC" in key:
            med_m += amt
        else:
            special_m += amt

    monthly_fixed_gross = basic_m + hra_m + conv_m + med_m + special_m

    # â”€â”€ LOP days from attendance (Rule 2) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    lop_days = count_unpaid_days(employee_id, month_start.year, month_start.month, db)
    payable_days = max(Decimal("0"), _D(days_employed) - lop_days)

    # â”€â”€ Earned components (Rule 3) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def prorate(monthly: Decimal) -> Decimal:
        if cal_days == 0:
            return Decimal("0")
        return _round2(monthly * payable_days / cal_days)

    basic_e = prorate(basic_m)
    hra_e = prorate(hra_m)
    conv_e = prorate(conv_m)
    med_e = prorate(med_m)
    special_e = prorate(special_m)
    earned_fixed = basic_e + hra_e + conv_e + med_e + special_e

    # â”€â”€ Overtime (Rule 4) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    ot_hours = Decimal("0")
    ot_pay = Decimal("0")
    if overtime_eligible:
        rows = db.scalars(
            select(Attendance).where(
                Attendance.employee_id == employee_id,
                Attendance.attendance_date >= month_start,
                Attendance.attendance_date <= month_end,
            )
        ).all()
        total_ot = sum((Decimal(str(r.overtime_hours)) for r in rows if r.overtime_hours), Decimal("0"))
        ot_hours = min(rules.ot_monthly_cap_hours, total_ot)
        if ot_hours > 0 and rules.working_hours > 0:
            hourly = monthly_fixed_gross / rules.working_hours
            ot_pay = _round2(ot_hours * hourly * rules.ot_multiplier)

    # â”€â”€ Variable pay / other deductions (Rule 5) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    adj = db.scalars(
        select(PayrollAdjustment).where(
            PayrollAdjustment.run_id == run_id,
            PayrollAdjustment.employee_id == employee_id,
        )
    ).first()

    variable_pay = _D(adj.variable_pay) if adj else Decimal("0")
    variable_pay_type = adj.variable_pay_type if adj else None
    other_deductions = _D(adj.other_deductions) if adj else Decimal("0")

    # â”€â”€ Gross pay (Rule 6) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    gross_pay = earned_fixed + ot_pay + variable_pay

    # â”€â”€ PF (Rule 7) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    pf_emp = Decimal("0")
    pf_employer = Decimal("0")
    if emp.pf_applicable == "Y":
        pf_base = min(basic_e, rules.pf_wage_ceiling)
        pf_emp = _round2(rules.pf_employee_rate * pf_base)
        pf_employer = _round2(rules.pf_employer_rate * pf_base)

    # â”€â”€ ESI (Rule 8) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    esi_emp = Decimal("0")
    esi_employer = Decimal("0")
    is_permanent = (emp.employment_type == "Permanent") or (emp.employment_type is None and emp.esi_applicable == "Y")
    if is_permanent and monthly_fixed_gross <= rules.esi_wage_limit:
        esi_emp = _round2(rules.esi_employee_rate * gross_pay)
        esi_employer = _round2(rules.esi_employer_rate * gross_pay)

    # â”€â”€ Professional tax (Rule 9) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    prof_tax = rules.pt_amount if gross_pay >= rules.pt_threshold else Decimal("0")

    # â”€â”€ TDS (Rule 10) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    annual_fixed = monthly_fixed_gross * 12
    annual_fixed_tax = annual_tax(annual_fixed, rules, exact=True)
    monthly_tds = _round2(annual_fixed_tax / 12 * payable_days / cal_days) if cal_days > 0 else Decimal("0")

    variable_tds = Decimal("0")
    if variable_pay > 0:
        variable_tds = _round2(annual_tax(annual_fixed + variable_pay, rules, exact=True) - annual_fixed_tax)

    tds = monthly_tds + variable_tds

    # â”€â”€ Safety cap (Rule 12) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    total_before_cap = pf_emp + esi_emp + prof_tax + tds + other_deductions
    if total_before_cap > SAFETY_CAP * gross_pay:
        other_deductions = Decimal("0")
        max_total = _round2(SAFETY_CAP * gross_pay)
        tds = max(Decimal("0"), max_total - (pf_emp + esi_emp + prof_tax))

    # â”€â”€ Totals (Rule 13) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    total_deductions = pf_emp + esi_emp + prof_tax + tds + other_deductions
    net_pay = gross_pay - total_deductions
    employer_cost = gross_pay + pf_employer + esi_employer

    note = "safety-cap-applied" if total_before_cap > SAFETY_CAP * gross_pay else ""

    return PayrollResult(
        employee_id=employee_id,
        run_id=run_id,
        period_start=month_start,
        period_end=month_end,
        department_id=eff_dept_id,
        role_id=eff_role_id,
        calendar_days=int(cal_days),
        days_employed=days_employed,
        lop_days=lop_days,
        payable_days=payable_days,
        monthly_fixed_gross=monthly_fixed_gross,
        basic=basic_e,
        hra=hra_e,
        conveyance=conv_e,
        medical=med_e,
        special_allowance=special_e,
        earned_fixed_pay=earned_fixed,
        overtime_hours_paid=ot_hours,
        overtime_pay=ot_pay,
        variable_pay=variable_pay,
        variable_pay_type=variable_pay_type,
        gross_pay=gross_pay,
        pf_employee=pf_emp,
        esi_employee=esi_emp,
        professional_tax=prof_tax,
        tds=tds,
        other_deductions=other_deductions,
        total_deductions=total_deductions,
        net_pay=net_pay,
        pf_employer=pf_employer,
        esi_employer=esi_employer,
        employer_cost=employer_cost,
        calculation_note=note,
    )
