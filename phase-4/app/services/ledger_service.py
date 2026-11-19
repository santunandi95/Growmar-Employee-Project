"""Double-entry ledger rules (Task 9).

In plain words:
* Every entry has at least two lines. Each line moves money into an account (DEBIT) or out of it (CREDIT).
* Total debits must equal total credits to the paisa, otherwise the entry is refused (nothing is saved).
* A posted entry is never edited or deleted. A mistake is fixed with a REVERSAL: a new entry with debit and
  credit swapped, linked to the original. History stays complete.
* `account_balance(account, date)` adds up all lines up to that date, signed by the account's normal side.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.hr import Department
from app.models.ledger import Account, JournalEntry, JournalLine, LedgerError
from app.models.payroll import PayrollRun

ZERO = Decimal("0.00")


def money(v) -> Decimal:
    """Any number-like value -> Decimal with 2 places (round half up). Never goes through float."""
    if v is None or v == "":
        return ZERO
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def financial_year_label(d: date) -> str:
    """Indian financial year starting 1 April: 2025-06-30 -> '2025-26'."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def _next_number(db: Session, model, column, prefix: str, width: int = 6) -> int:
    last = db.scalar(select(func.max(column)).where(column.like(f"{prefix}%")))
    return int(last[len(prefix):]) + 1 if last else 1


# ──────────────────────────────────────────────────────────────────────────────
# Create (post) an entry
# ──────────────────────────────────────────────────────────────────────────────

def validate_lines(db: Session, lines: list[dict]) -> list[dict]:
    """Return cleaned lines or raise LedgerError with a clear message. Saves nothing."""
    if not lines or len(lines) < 2:
        raise LedgerError("An entry needs at least two lines (one debit side and one credit side).")

    accounts = {a.account_code: a for a in db.scalars(select(Account))}
    departments = set(db.scalars(select(Department.department_id)))
    clean: list[dict] = []
    for n, raw in enumerate(lines, start=1):
        code = str(raw.get("account_code", "")).strip()
        acct = accounts.get(code)
        if acct is None:
            raise LedgerError(f"Line {n}: account {code or '(missing)'} does not exist in the chart of accounts.")
        if acct.is_active != "Y":
            raise LedgerError(f"Line {n}: account {code} ({acct.account_name}) is not active.")
        if acct.is_group == "Y":
            raise LedgerError(f"Line {n}: account {code} ({acct.account_name}) is a group; post to a detail account.")
        debit, credit = money(raw.get("debit")), money(raw.get("credit"))
        if debit < 0 or credit < 0:
            raise LedgerError(f"Line {n}: amounts cannot be negative.")
        if debit > 0 and credit > 0:
            raise LedgerError(f"Line {n}: a line has either a debit or a credit, not both.")
        if debit == 0 and credit == 0:
            raise LedgerError(f"Line {n}: a line must have a debit or a credit amount above zero.")
        cc = raw.get("cost_center_department_id") or None
        if cc is not None and cc not in departments:
            raise LedgerError(f"Line {n}: cost centre {cc} is not a known department.")
        clean.append({
            "account_code": code, "debit": debit, "credit": credit,
            "cost_center_department_id": cc, "line_description": raw.get("line_description"),
        })

    total_debit = sum((l["debit"] for l in clean), ZERO)
    total_credit = sum((l["credit"] for l in clean), ZERO)
    if total_debit != total_credit:
        diff = abs(total_debit - total_credit)
        raise LedgerError(
            f"Entry is not balanced: total debits {total_debit} are not equal to total credits {total_credit} "
            f"(difference {diff}). Nothing was saved."
        )
    return clean


def create_journal_entry(
    db: Session,
    *,
    entry_date: date,
    description: str,
    lines: list[dict],
    source_type: str = "MANUAL",
    source_id: str | None = None,
    created_by: str | None = None,
    reverses_entry_id: str | None = None,
    reversal_of_source_id: str | None = None,
) -> JournalEntry:
    """Post a balanced entry. All lines are saved together (one savepoint): all or nothing.

    The caller commits the surrounding transaction.
    """
    if not description or not description.strip():
        raise LedgerError("An entry needs a description.")
    clean = validate_lines(db, lines)
    total = sum((l["debit"] for l in clean), ZERO)

    # one writer at a time while numbers are handed out
    db.execute(text("SELECT pg_advisory_xact_lock(7001)"))
    entry_no = _next_number(db, JournalEntry, JournalEntry.entry_id, "JE-")
    line_no = _next_number(db, JournalLine, JournalLine.line_id, "JL-")

    with db.begin_nested():  # savepoint: if anything fails below, no half-saved entry remains
        entry = JournalEntry(
            entry_id=f"JE-{entry_no:06d}",
            entry_date=entry_date,
            posting_period=entry_date.strftime("%Y-%m"),
            financial_year=financial_year_label(entry_date),
            description=description.strip(),
            source_type=source_type,
            source_id=source_id,
            status="POSTED",
            total_debit=total,
            total_credit=total,
            reverses_entry_id=reverses_entry_id,
            reversal_of_source_id=reversal_of_source_id,
            created_by=created_by,
            created_at=datetime.now().replace(microsecond=0),
        )
        db.add(entry)
        db.flush()
        for i, l in enumerate(clean, start=1):
            db.add(JournalLine(line_id=f"JL-{line_no + i - 1:06d}", entry_id=entry.entry_id, line_no=i, **l))
        db.flush()
    db.refresh(entry)
    try:
        from app.services.financial_reports import clear_report_cache
        clear_report_cache()
    except Exception:
        pass
    return entry


# ──────────────────────────────────────────────────────────────────────────────
# Corrections: reverse, never edit
# ──────────────────────────────────────────────────────────────────────────────

def reverse_entry(db: Session, entry_id: str, *, entry_date: date | None = None,
                  created_by: str | None = None, reason: str | None = None) -> JournalEntry:
    """Post the opposite of an entry (debits and credits swapped) and link it to the original."""
    original = db.get(JournalEntry, entry_id)
    if original is None:
        raise LedgerError(f"Journal entry {entry_id} not found.")
    if original.reverses_entry_id:
        raise LedgerError(f"{entry_id} is itself a reversal; reverse the original entry instead.")
    already = db.scalar(select(JournalEntry.entry_id).where(JournalEntry.reverses_entry_id == entry_id))
    if already:
        raise LedgerError(f"{entry_id} has already been reversed by {already}.")

    swapped = [
        {
            "account_code": l.account_code, "debit": l.credit, "credit": l.debit,
            "cost_center_department_id": l.cost_center_department_id,
            "line_description": f"Reversal: {l.line_description or ''}".strip(),
        }
        for l in original.lines
    ]
    text_reason = f" ({reason})" if reason else ""
    return create_journal_entry(
        db,
        entry_date=entry_date or get_settings().demo_today,
        description=f"Reversal of {entry_id}: {original.description}{text_reason}",
        lines=swapped,
        source_type="REVERSAL",
        source_id=original.source_id,
        created_by=created_by,
        reverses_entry_id=entry_id,
        reversal_of_source_id=original.source_id,
    )


def is_reversed(db: Session, entry_id: str) -> bool:
    return db.scalar(select(JournalEntry.entry_id).where(JournalEntry.reverses_entry_id == entry_id)) is not None


# ──────────────────────────────────────────────────────────────────────────────
# Reading the books
# ──────────────────────────────────────────────────────────────────────────────

def _descendants(accounts: Iterable[Account], code: str) -> list[str]:
    children = defaultdict(list)
    for a in accounts:
        if a.parent_code:
            children[a.parent_code].append(a.account_code)
    out, stack = [], [code]
    while stack:
        c = stack.pop()
        out.append(c)
        stack.extend(children.get(c, []))
    return out


def account_balance(db: Session, account_code: str, as_of: date | None = None) -> Decimal:
    """Balance on a date, shown on the account's normal side (a credit-normal account with more credits is positive).

    A group account (e.g. 1000 Assets) returns the total of everything below it.
    """
    accounts = list(db.scalars(select(Account)))
    acct = next((a for a in accounts if a.account_code == account_code), None)
    if acct is None:
        raise LedgerError(f"Account {account_code} does not exist.")
    codes = _descendants(accounts, account_code)
    q = (
        select(func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.entry_id == JournalLine.entry_id)
        .where(JournalLine.account_code.in_(codes))
    )
    if as_of is not None:
        q = q.where(JournalEntry.entry_date <= as_of)
    debit, credit = db.execute(q).one()
    debit, credit = money(debit), money(credit)
    return debit - credit if acct.normal_balance == "DEBIT" else credit - debit


def trial_balance(db: Session, as_of: date | None = None) -> dict:
    """Every detail account with total debits and credits; the two grand totals must be equal."""
    q = (
        select(JournalLine.account_code, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
        .join(JournalEntry, JournalEntry.entry_id == JournalLine.entry_id)
        .group_by(JournalLine.account_code)
        .order_by(JournalLine.account_code)
    )
    if as_of is not None:
        q = q.where(JournalEntry.entry_date <= as_of)
    names = {a.account_code: a.account_name for a in db.scalars(select(Account))}
    rows = [
        {"account_code": c, "account_name": names.get(c), "debit": str(money(d)), "credit": str(money(cr))}
        for c, d, cr in db.execute(q)
    ]
    total_d = sum((Decimal(r["debit"]) for r in rows), ZERO)
    total_c = sum((Decimal(r["credit"]) for r in rows), ZERO)
    return {"as_of": as_of.isoformat() if as_of else None, "rows": rows,
            "total_debit": str(total_d), "total_credit": str(total_c), "balanced": total_d == total_c}


def entry_as_table(entry: JournalEntry, names: dict[str, str] | None = None) -> str:
    """Printable table of one entry (used as report evidence)."""
    names = names or {}
    out = [f"{entry.entry_id}  {entry.entry_date}  {entry.description}",
           f"{'#':>3}  {'Account':<34}{'CC':<5}{'Debit':>18}{'Credit':>18}", "-" * 80]
    for l in entry.lines:
        label = f"{l.account_code} {names.get(l.account_code, '')}"[:33]
        out.append(f"{l.line_no:>3}  {label:<34}{(l.cost_center_department_id or ''):<5}"
                   f"{l.debit:>18,.2f}{l.credit:>18,.2f}")
    out += ["-" * 80, f"{'TOTAL':<44}{entry.total_debit:>18,.2f}{entry.total_credit:>18,.2f}"]
    return "\n".join(out)


# ──────────────────────────────────────────────────────────────────────────────
# Payroll posting (first real use of the ledger)
# ──────────────────────────────────────────────────────────────────────────────

PAYROLL_DEBIT_ACCOUNTS = [  # (account, PayrollResult field)
    ("5001", "earned_fixed_pay"), ("5002", "overtime_pay"), ("5003", "variable_pay"),
    ("5004", "pf_employer"), ("5005", "esi_employer"),
]


def payroll_entry_lines(results: list) -> list[dict]:
    """Turn engine results into ledger lines.

    Debits (one line per department as cost centre, zero lines skipped):
        5001 earned fixed pay, 5002 overtime, 5003 variable pay, 5004 employer PF, 5005 employer ESI
    Credits: 2100 net pay, 2110 PF payable (employee + employer), 2120 ESI payable (employee + employer),
             2130 TDS, 2140 professional tax, 1300 loan recoveries (other deductions).
    """
    by_dept: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for r in results:
        for acct, field in PAYROLL_DEBIT_ACCOUNTS:
            by_dept[r.department_id][acct] += money(getattr(r, field))
        totals["2100"] += money(r.net_pay)
        totals["2110"] += money(r.pf_employee) + money(r.pf_employer)
        totals["2120"] += money(r.esi_employee) + money(r.esi_employer)
        totals["2130"] += money(r.tds)
        totals["2140"] += money(r.professional_tax)
        totals["1300"] += money(r.other_deductions)

    names = {"5001": "Salaries & Wages", "5002": "Overtime Expense", "5003": "Incentives & Bonus",
             "5004": "Employer PF Contribution", "5005": "Employer ESI Contribution"}
    lines: list[dict] = []
    for dept in sorted(by_dept):
        for acct, _ in PAYROLL_DEBIT_ACCOUNTS:
            amount = by_dept[dept][acct]
            if amount != 0:
                lines.append({"account_code": acct, "debit": amount, "credit": ZERO,
                              "cost_center_department_id": dept,
                              "line_description": f"{names[acct]} - {dept}"})
    credit_names = {"2100": "Net salary payable", "2110": "PF payable", "2120": "ESI payable",
                    "2130": "TDS payable", "2140": "Professional tax payable", "1300": "Loan recoveries"}
    for acct in ("2100", "2110", "2120", "2130", "2140", "1300"):
        if totals[acct] != 0:
            lines.append({"account_code": acct, "debit": ZERO, "credit": totals[acct],
                          "line_description": credit_names[acct]})
    return lines


def compute_run_results(db: Session, run: PayrollRun) -> list:
    """Run the payroll engine for everybody employed in the run's month."""
    from app.models.hr import Employee
    from app.services.payroll_engine import calculate_employee_month

    results = []
    for emp_id in db.scalars(select(Employee.employee_id).where(Employee.hire_date <= run.period_end)
                             .order_by(Employee.employee_id)):
        res = calculate_employee_month(emp_id, run.run_id, run.period_start, db)
        if res is not None and res.days_employed > 0:
            results.append(res)
    return results


def post_payroll_run(db: Session, run_id: str, created_by: str | None = None) -> tuple[JournalEntry, bool]:
    """Post one payroll run to the ledger. Returns (entry, created). Asking twice returns the same entry."""
    run = db.get(PayrollRun, run_id)
    if run is None:
        raise LedgerError(f"Payroll run {run_id} not found.")
    existing = db.scalars(
        select(JournalEntry).where(JournalEntry.source_type == "PAYROLL_RUN", JournalEntry.source_id == run_id)
        .order_by(JournalEntry.entry_id)
    ).first()
    if existing is not None and not is_reversed(db, existing.entry_id):
        return existing, False

    results = compute_run_results(db, run)
    if not results:
        raise LedgerError(f"Payroll run {run_id} has no employees to post.")
    entry = create_journal_entry(
        db,
        entry_date=run.period_end,
        description=f"Payroll posting {run_id}",
        lines=payroll_entry_lines(results),
        source_type="PAYROLL_RUN",
        source_id=run_id,
        created_by=created_by,
    )
    if not run.journal_entry_id:
        run.journal_entry_id = entry.entry_id
    return entry, True


def reverse_payroll_run(
    db: Session,
    run_id: str,
    *,
    reversed_by: str | None = None,
    reason: str | None = None,
) -> tuple[PayrollRun, JournalEntry]:
    """Cancel a posted payroll run and reverse its journal entry in one atomic savepoint (Task 12 Challenge)."""
    run = db.get(PayrollRun, run_id)
    if run is None:
        raise LedgerError(f"Payroll run {run_id} not found.")
    if run.status == "REVERSED":
        raise LedgerError(f"Payroll run {run_id} is already reversed.")

    je_id = run.journal_entry_id
    if not je_id:
        existing = db.scalars(
            select(JournalEntry)
            .where(JournalEntry.source_type == "PAYROLL_RUN", JournalEntry.source_id == run_id)
            .order_by(JournalEntry.entry_id.desc())
        ).first()
        if existing:
            je_id = existing.entry_id
    if not je_id:
        raise LedgerError(f"Payroll run {run_id} has no posted journal entry to reverse.")

    with db.begin_nested():
        rev = reverse_entry(
            db,
            je_id,
            entry_date=run.period_end,
            created_by=reversed_by,
            reason=reason or f"Payroll run {run_id} reversed",
        )
        run.status = "REVERSED"
        db.flush()
    return run, rev


def reconcile_payroll_ledger(db: Session, month: str | None = None) -> dict:
    """Check 2: Reconcile every payroll run (all 18 months or one month) against its PAYROLL_RUN ledger entry."""
    q = select(PayrollRun).order_by(PayrollRun.period_start)
    runs = [r for r in db.scalars(q) if r.status != "REVERSED"]
    if month:
        runs = [r for r in runs if r.period_start.strftime("%Y-%m") == month or r.run_id == f"PR-{month}"]

    rows: list[dict] = []
    max_diff = ZERO
    all_ok = True
    for r in runs:
        je = None
        if r.journal_entry_id:
            je = db.get(JournalEntry, r.journal_entry_id)
        if je is None:
            je = db.scalars(
                select(JournalEntry)
                .where(JournalEntry.source_type == "PAYROLL_RUN", JournalEntry.source_id == r.run_id)
                .order_by(JournalEntry.entry_id.desc())
            ).first()

        run_cost = money(r.total_employer_cost)
        ledger_dr = money(je.total_debit) if je else ZERO
        ledger_cr = money(je.total_credit) if je else ZERO
        diff = abs(run_cost - ledger_dr)
        if diff > max_diff:
            max_diff = diff
        row_ok = (je is not None) and (diff == ZERO) and (ledger_dr == ledger_cr)
        all_ok = all_ok and row_ok
        rows.append({
            "run_id": r.run_id,
            "month": r.period_start.strftime("%Y-%m"),
            "status": r.status,
            "employees_paid": r.employees_paid,
            "total_gross": str(money(r.total_gross)),
            "total_net": str(money(r.total_net)),
            "total_employer_cost": str(run_cost),
            "journal_entry_id": je.entry_id if je else None,
            "ledger_debit": str(ledger_dr),
            "ledger_credit": str(ledger_cr),
            "difference": str(run_cost - ledger_dr),
            "ok": row_ok,
        })
    return {
        "runs_checked": len(rows),
        "max_difference": str(max_diff),
        "ok": all_ok,
        "runs": rows,
    }

