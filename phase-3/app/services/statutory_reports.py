"""Monthly statutory reports: PF, ESI and TDS (Task 14).

The reports read the SAVED payroll_items of one run, so they show what was actually paid, whatever the rules
say today. Each report carries a reconciliation block that proves its totals against (a) the payroll items
summed straight from the database and (b) the ledger entry the run posted (accounts 2110 / 2120 / 2130).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.models.hr import Employee
from app.models.ledger import JournalEntry, JournalLine
from app.models.payroll import PayrollItem, PayrollRun

ZERO = Decimal("0.00")
KINDS = ("pf", "esi", "tds")
LEDGER_ACCOUNT = {"pf": "2110", "esi": "2120", "tds": "2130"}


def _m(v) -> Decimal:
    return Decimal(str(v if v is not None else 0)).quantize(Decimal("0.01"))


def _run_for_month(db: Session, month: str) -> PayrollRun:
    y, mth = (int(x) for x in month.split("-"))
    run = db.scalars(select(PayrollRun).where(PayrollRun.period_start == date(y, mth, 1))).first()
    if run is None:
        raise not_found(f"Payroll run for {month}")
    return run


def _ledger_credit(db: Session, run_id: str, account: str) -> Decimal | None:
    entry = db.scalars(select(JournalEntry).where(
        JournalEntry.source_type == "PAYROLL_RUN", JournalEntry.source_id == run_id
    ).order_by(JournalEntry.entry_id)).first()
    if entry is None:
        return None
    total = db.scalar(select(func.coalesce(func.sum(JournalLine.credit), 0)).where(
        JournalLine.entry_id == entry.entry_id, JournalLine.account_code == account))
    return _m(total)


def build_report(db: Session, kind: str, month: str, department_id: str | None = None) -> dict:
    run = _run_for_month(db, month)
    q = select(PayrollItem, Employee.full_name).join(Employee, Employee.employee_id == PayrollItem.employee_id,
                                                     isouter=True).where(PayrollItem.run_id == run.run_id)
    if department_id:
        q = q.where(PayrollItem.department_id == department_id)
    pairs = db.execute(q.order_by(PayrollItem.employee_id)).all()
    source = "saved payroll_items"
    if not pairs:
        # The run has no saved items (e.g. history loaded straight from the sheet): rebuild the month with the
        # payroll engine, which reproduces the official figures. Flagged in the output.
        from app.services.ledger_service import compute_run_results
        names = dict(db.execute(select(Employee.employee_id, Employee.full_name)).all())
        results = compute_run_results(db, run)
        pairs = [(r, names.get(r.employee_id)) for r in results
                 if not department_id or r.department_id == department_id]
        source = "recalculated by payroll engine (no saved items)"

    rows: list[dict] = []
    for item, name in pairs:
        if kind == "pf":
            if _m(item.pf_employee) == 0 and _m(item.pf_employer) == 0:
                continue
            rows.append({"employee_id": item.employee_id, "name": name, "department_id": item.department_id,
                         "basic_earned": str(_m(item.basic)), "employee_pf": str(_m(item.pf_employee)),
                         "employer_pf": str(_m(item.pf_employer)),
                         "total_pf": str(_m(item.pf_employee) + _m(item.pf_employer))})
        elif kind == "esi":
            if _m(item.esi_employee) == 0 and _m(item.esi_employer) == 0:
                continue
            rows.append({"employee_id": item.employee_id, "name": name, "department_id": item.department_id,
                         "gross_pay": str(_m(item.gross_pay)), "employee_esi": str(_m(item.esi_employee)),
                         "employer_esi": str(_m(item.esi_employer)),
                         "total_esi": str(_m(item.esi_employee) + _m(item.esi_employer))})
        else:
            if _m(item.tds) == 0:
                continue
            rows.append({"employee_id": item.employee_id, "name": name, "department_id": item.department_id,
                         "gross_pay": str(_m(item.gross_pay)), "variable_pay": str(_m(item.variable_pay)),
                         "tds": str(_m(item.tds))})

    totals = {}
    for col in {"pf": ("basic_earned", "employee_pf", "employer_pf", "total_pf"),
                "esi": ("gross_pay", "employee_esi", "employer_esi", "total_esi"),
                "tds": ("gross_pay", "variable_pay", "tds")}[kind]:
        totals[col] = str(sum((Decimal(r[col]) for r in rows), ZERO))

    # Reconciliation: independent SQL sums over the same run (department filter applied the same way).
    cols = {"pf": (PayrollItem.pf_employee, PayrollItem.pf_employer),
            "esi": (PayrollItem.esi_employee, PayrollItem.esi_employer),
            "tds": (PayrollItem.tds,)}[kind]
    sums = select(*[func.coalesce(func.sum(c), 0) for c in cols]).where(PayrollItem.run_id == run.run_id)
    if department_id:
        sums = sums.where(PayrollItem.department_id == department_id)
    if source.startswith("saved"):
        payroll_sum = sum((_m(v) for v in db.execute(sums).one()), ZERO)
    else:
        fields = {"pf": ("pf_employee", "pf_employer"), "esi": ("esi_employee", "esi_employer"), "tds": ("tds",)}[kind]
        payroll_sum = sum((_m(getattr(r, f)) for r, _ in pairs for f in fields), ZERO)
    report_sum = Decimal(totals["total_pf"] if kind == "pf" else totals["total_esi"] if kind == "esi" else totals["tds"])
    recon = {"report_total": str(report_sum), "payroll_items_sum": str(payroll_sum),
             "matches_payroll": report_sum == payroll_sum}
    if not department_id:
        led = _ledger_credit(db, run.run_id, LEDGER_ACCOUNT[kind])
        recon["ledger_account"] = LEDGER_ACCOUNT[kind]
        recon["ledger_credit"] = None if led is None else str(led)
        recon["matches_ledger"] = None if led is None else led == report_sum

    return {"report": kind.upper(), "month": month, "run_id": run.run_id, "run_status": run.status,
            "source": source,
            "department_id": department_id, "employees": len(rows), "rows": rows, "totals": totals,
            "reconciliation": recon}
