"""Payslip as data and as PDF (Task 8).

The figures are NOT copied from the answer key: they are calculated by the payroll engine
(`calculate_employee_month`) every time, so the PDF, the JSON and the books cannot disagree.
"""
from __future__ import annotations

import io
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.models.hr import Department, Employee, Role
from app.models.payroll import PayrollRun
from app.services.payroll_engine import PayrollResult, calculate_employee_month

COMPANY_NAME = "Zenith Nova Technologies Pvt Ltd"
FOOTER = "Computer generated. Sample values for training."
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

MONEY_FIELDS = [
    "monthly_fixed_gross", "basic", "hra", "conveyance", "medical", "special_allowance",
    "earned_fixed_pay", "overtime_pay", "variable_pay", "gross_pay", "pf_employee", "esi_employee",
    "professional_tax", "tds", "other_deductions", "total_deductions", "net_pay", "pf_employer",
    "esi_employer", "employer_cost",
]


def inr(value) -> str:
    """Indian digit grouping: 123456.5 -> '1,23,456.50' (last 3 digits, then groups of 2)."""
    d = Decimal(str(value if value is not None else 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    whole, frac = f"{abs(d):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{whole}.{frac}"


def _money(v) -> str:
    return f"{Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def _num(v) -> str:
    """Day / hour counts: 30.0 -> '30', 0.5 -> '0.5'."""
    d = Decimal(str(v)).normalize()
    return f"{d:f}"


def get_run_or_404(db: Session, run_id: str) -> PayrollRun:
    run = db.get(PayrollRun, run_id)
    if run is None:
        raise not_found(f"Payroll run {run_id}")
    return run


def build_payslip(db: Session, employee_id: str, run_id: str) -> dict:
    """Return one payslip as plain data. Field names match payroll_items (money as 2-decimal text)."""
    run = get_run_or_404(db, run_id)
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise not_found(f"Employee {employee_id}")
    res: PayrollResult | None = calculate_employee_month(employee_id, run_id, run.period_start, db)
    if res is None or res.days_employed <= 0:
        raise not_found(f"Payslip for {employee_id} in {run_id} (not employed in that month)")

    dept = db.get(Department, res.department_id) if res.department_id else None
    role = db.get(Role, res.role_id) if res.role_id else None

    data: dict = {
        "company": COMPANY_NAME,
        "run_id": run_id,
        "month": run.period_start.strftime("%Y-%m"),
        "period_start": res.period_start.isoformat(),
        "period_end": res.period_end.isoformat(),
        "employee_id": employee_id,
        "employee_name": emp.full_name,
        "department_id": res.department_id,
        "department": dept.department_name if dept else None,
        "role_id": res.role_id,
        "role": role.role_title if role else None,
        "work_location": emp.work_location,
        "hire_date": emp.hire_date.isoformat(),
        "calendar_days": res.calendar_days,
        "days_employed": res.days_employed,
        "lop_days": _num(res.lop_days),
        "payable_days": _num(res.payable_days),
        "overtime_hours_paid": _num(res.overtime_hours_paid),
        "variable_pay_type": res.variable_pay_type,
        "calculation_note": res.calculation_note,
        "footer": FOOTER,
    }
    for f in MONEY_FIELDS:
        data[f] = _money(getattr(res, f))
    return data


_env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=select_autoescape(["html"]))
_env.filters["inr"] = inr


def render_html(payslip: dict) -> str:
    return _env.get_template("payslip.html").render(p=payslip)


def render_pdf(payslip: dict) -> bytes:
    from weasyprint import HTML  # imported lazily: it loads native libraries

    return HTML(string=render_html(payslip)).write_pdf()


def pdf_filename(payslip: dict) -> str:
    return f"{payslip['employee_id']}_{payslip['month']}.pdf"


def build_batch_zip(db: Session, run_id: str, employee_ids: list[str]) -> tuple[bytes, list[str]]:
    """One ZIP of PDFs named <employee_id>_<YYYY-MM>.pdf. Employees not paid in the run are skipped."""
    buf = io.BytesIO()
    skipped: list[str] = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for eid in employee_ids:
            try:
                slip = build_payslip(db, eid, run_id)
            except Exception:  # not employed that month / unknown id: skip, report back
                skipped.append(eid)
                continue
            zf.writestr(pdf_filename(slip), render_pdf(slip))
    return buf.getvalue(), skipped
