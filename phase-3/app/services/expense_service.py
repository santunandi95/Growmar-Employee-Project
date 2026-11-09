"""Vendors, expense bills, approval separation of duties, duplicate detection, and spend reports (Task 11).

Posting rules (ledger):
  * Bill SUBMITTED      : posts nothing (`ledger_entry_id = None`).
  * Bill APPROVED       : Dr expense category_account (amount_excl_gst, cost_center = department_id)
                          Dr 1200 GST Input Tax Credit (gst_amount, if > 0)
                          Cr 2001 Accounts Payable - Vendors (total_amount)
  * Bill PAID           : Dr 2001 Accounts Payable - Vendors (total_amount)
                          Cr 1001 Primary Bank Account (total_amount)
                          (Clears the payable only — expense is never counted twice.)
Controls:
  * Separation of duties: the person who submits a bill (`submitted_by`) can NEVER approve it (`approved_by`).
  * A bill cannot be paid before it is approved (`status in ('APPROVED', 'UNPAID')`).
  * Duplicate detector  : flags bills from the same vendor with the same `bill_reference`, or the same
                          `vendor_id` + `amount_excl_gst` within +/- 7 days of `expense_date`.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.billing import PAYABLE_EXPENSE_STATUSES, Expense, Vendor
from app.models.hr import Department
from app.models.ledger import Account, LedgerError
from app.services.ledger_service import ZERO, account_balance, create_journal_entry, money

PAYABLE_ACCOUNT = "2001"
GST_INPUT_ACCOUNT = "1200"
BANK_ACCOUNT = "1001"


def _next(db: Session, model, col, prefix: str) -> int:
    last = db.scalar(select(func.max(col)).where(col.like(f"{prefix}%")))
    return int(last[len(prefix):]) + 1 if last else 1


def _get_expense(db: Session, expense_id: str) -> Expense:
    exp = db.get(Expense, expense_id)
    if exp is None:
        raise LedgerError(f"Expense bill {expense_id} not found.")
    return exp


# ──────────────────────────────────────────────────────────────────────────────
# Duplicate Bill Detector (Task 11 Challenge)
# ──────────────────────────────────────────────────────────────────────────────

def find_duplicate_bills(
    db: Session,
    *,
    vendor_id: str,
    bill_reference: str,
    expense_date: date,
    amount_excl_gst,
    exclude_expense_id: str | None = None,
) -> list[dict]:
    """Return likely duplicate bills for a candidate expense submission.

    Rule 1 (Exact Reference): same vendor_id + same bill_reference (case-insensitive).
    Rule 2 (Fuzzy Amount/Date): same vendor_id + same amount_excl_gst within +/- 7 days.
    """
    amt = money(amount_excl_gst)
    ref_clean = bill_reference.strip().upper()
    window_start = expense_date - timedelta(days=7)
    window_end = expense_date + timedelta(days=7)

    q = select(Expense).where(
        Expense.vendor_id == vendor_id,
        Expense.status.notin_(["REJECTED", "CANCELLED"]),
    )
    if exclude_expense_id:
        q = q.where(Expense.expense_id != exclude_expense_id)

    matches: list[dict] = []
    for row in db.scalars(q):
        reasons: list[str] = []
        if (row.bill_reference or "").strip().upper() == ref_clean:
            reasons.append("same_bill_reference")
        if money(row.amount_excl_gst) == amt and window_start <= row.expense_date <= window_end:
            reasons.append("same_amount_within_7_days")
        if reasons:
            matches.append({
                "expense_id": row.expense_id,
                "vendor_id": row.vendor_id,
                "bill_reference": row.bill_reference,
                "expense_date": row.expense_date.isoformat(),
                "amount_excl_gst": str(money(row.amount_excl_gst)),
                "total_amount": str(money(row.total_amount)),
                "status": row.status,
                "reasons": reasons,
            })
    return matches


def scan_existing_duplicates(db: Session) -> list[dict]:
    """Scan all active expense bills in the database for potential duplicate pairs."""
    rows = list(
        db.scalars(
            select(Expense)
            .where(Expense.status.notin_(["REJECTED", "CANCELLED"]))
            .order_by(Expense.vendor_id, Expense.expense_date, Expense.expense_id)
        )
    )
    by_vendor: dict[str, list[Expense]] = defaultdict(list)
    for r in rows:
        by_vendor[r.vendor_id].append(r)

    pairs: list[dict] = []
    for vid, vrows in by_vendor.items():
        for i in range(len(vrows)):
            a = vrows[i]
            for j in range(i + 1, len(vrows)):
                b = vrows[j]
                reasons = []
                if (a.bill_reference or "").strip().upper() == (b.bill_reference or "").strip().upper():
                    reasons.append("same_bill_reference")
                if (
                    money(a.amount_excl_gst) == money(b.amount_excl_gst)
                    and abs((b.expense_date - a.expense_date).days) <= 7
                ):
                    reasons.append("same_amount_within_7_days")
                if reasons:
                    pairs.append({
                        "vendor_id": vid,
                        "first_expense_id": a.expense_id,
                        "second_expense_id": b.expense_id,
                        "bill_reference": b.bill_reference,
                        "amount_excl_gst": str(money(b.amount_excl_gst)),
                        "reasons": reasons,
                    })
    return pairs


# ──────────────────────────────────────────────────────────────────────────────
# Bill Workflow: SUBMITTED -> APPROVED -> PAID
# ──────────────────────────────────────────────────────────────────────────────

def submit_expense(
    db: Session,
    *,
    vendor_id: str,
    expense_date: date,
    category_account: str,
    bill_reference: str,
    description: str,
    department_id: str,
    amount_excl_gst,
    gst_rate_percent=18,
    submitted_by: str,
    allow_duplicate: bool = False,
) -> Expense:
    """Record a new vendor bill in SUBMITTED status (posts nothing until approved)."""
    vendor = db.get(Vendor, vendor_id)
    if vendor is None:
        raise LedgerError(f"Vendor {vendor_id} not found.")
    acct = db.get(Account, str(category_account))
    if acct is None or acct.is_group == "Y":
        raise LedgerError(f"Expense account {category_account} does not exist or is a group account.")
    if db.get(Department, department_id) is None:
        raise LedgerError(f"Department {department_id} not found.")
    if not bill_reference or not bill_reference.strip():
        raise LedgerError("Bill reference is required.")
    if not submitted_by or not submitted_by.strip():
        raise LedgerError("submitted_by is required to enforce separation of duties.")

    amt = money(amount_excl_gst)
    if amt <= 0:
        raise LedgerError("Expense amount_excl_gst must be above zero.")
    rate = Decimal(str(gst_rate_percent))
    if rate < 0:
        raise LedgerError("GST rate cannot be negative.")

    if not allow_duplicate:
        dups = find_duplicate_bills(
            db,
            vendor_id=vendor_id,
            bill_reference=bill_reference,
            expense_date=expense_date,
            amount_excl_gst=amt,
        )
        if dups:
            dup_ids = ", ".join(d["expense_id"] for d in dups)
            reasons = ", ".join(sorted({r for d in dups for r in d["reasons"]}))
            raise LedgerError(
                f"Duplicate bill detected against existing bill(s) {dup_ids} ({reasons}). "
                f"Pass allow_duplicate=true only if verified."
            )

    gst = money(amt * rate / 100)
    total = amt + gst
    exp_no = _next(db, Expense, Expense.expense_id, "EXP-")
    exp = Expense(
        expense_id=f"EXP-{exp_no:05d}",
        expense_date=expense_date,
        category_account=str(category_account),
        vendor_id=vendor_id,
        bill_reference=bill_reference.strip(),
        description=(description or "Vendor expense").strip(),
        department_id=department_id,
        amount_excl_gst=amt,
        gst_rate_percent=rate,
        gst_amount=gst,
        total_amount=total,
        due_date=expense_date + timedelta(days=vendor.payment_terms_days),
        paid_date=None,
        status="SUBMITTED",
        payment_mode=None,
        submitted_by=submitted_by.strip(),
        approved_by=None,
        ledger_entry_id=None,
        payment_ledger_entry_id=None,
    )
    db.add(exp)
    db.flush()
    db.refresh(exp)
    return exp


def approve_expense(db: Session, expense_id: str, *, approved_by: str) -> Expense:
    """Approve a SUBMITTED bill and post Dr Expense + Dr 1200 GST Input / Cr 2001 Accounts Payable.

    Enforces separation of duties: `approved_by` must never equal `submitted_by`.
    """
    exp = _get_expense(db, expense_id)
    if exp.status != "SUBMITTED":
        raise LedgerError(f"Only a SUBMITTED bill can be approved (current status: {exp.status}).")
    if not approved_by or not approved_by.strip():
        raise LedgerError("approved_by is required.")
    approver = approved_by.strip()
    if exp.submitted_by and exp.submitted_by.strip() == approver:
        raise LedgerError(
            f"Separation of duties violation: {approver} submitted bill {exp.expense_id} "
            f"and cannot also approve it."
        )

    lines = [
        {
            "account_code": exp.category_account,
            "debit": exp.amount_excl_gst,
            "credit": ZERO,
            "cost_center_department_id": exp.department_id,
            "line_description": exp.description,
        }
    ]
    if money(exp.gst_amount) > 0:
        lines.append({
            "account_code": GST_INPUT_ACCOUNT,
            "debit": exp.gst_amount,
            "credit": ZERO,
            "line_description": "GST input credit",
        })
    lines.append({
        "account_code": PAYABLE_ACCOUNT,
        "debit": ZERO,
        "credit": exp.total_amount,
        "line_description": f"Payable {exp.bill_reference}",
    })

    entry = create_journal_entry(
        db,
        entry_date=exp.expense_date,
        description=f"Expense bill {exp.bill_reference}",
        lines=lines,
        source_type="EXPENSE",
        source_id=exp.expense_id,
        created_by=approver,
    )
    exp.approved_by = approver
    exp.ledger_entry_id = entry.entry_id
    exp.status = "APPROVED"
    db.flush()
    return exp


def pay_expense(
    db: Session,
    expense_id: str,
    *,
    paid_date: date | None = None,
    payment_mode: str = "NEFT",
    paid_by: str | None = None,
) -> Expense:
    """Pay an APPROVED (or seeded UNPAID) bill: Dr 2001 Accounts Payable / Cr 1001 Bank.

    A bill cannot be paid before approval. Paying clears 2001 only and never double-counts the expense.
    """
    exp = _get_expense(db, expense_id)
    if exp.status not in PAYABLE_EXPENSE_STATUSES:
        raise LedgerError(
            f"Bill {exp.expense_id} cannot be paid because its status is {exp.status} "
            f"(must be APPROVED before payment)."
        )
    if exp.payment_ledger_entry_id:
        raise LedgerError(f"Bill {exp.expense_id} is already paid ({exp.payment_ledger_entry_id}).")

    pdate = paid_date or get_settings().demo_today
    entry = create_journal_entry(
        db,
        entry_date=pdate,
        description=f"Vendor payment {exp.bill_reference}",
        lines=[
            {
                "account_code": PAYABLE_ACCOUNT,
                "debit": exp.total_amount,
                "credit": ZERO,
                "line_description": "Payable cleared",
            },
            {
                "account_code": BANK_ACCOUNT,
                "debit": ZERO,
                "credit": exp.total_amount,
                "line_description": "Bank payment",
            },
        ],
        source_type="EXPENSE_PAYMENT",
        source_id=exp.expense_id,
        created_by=paid_by or exp.approved_by,
    )
    exp.paid_date = pdate
    exp.payment_mode = payment_mode
    exp.payment_ledger_entry_id = entry.entry_id
    exp.status = "PAID"
    db.flush()
    return exp


# ──────────────────────────────────────────────────────────────────────────────
# Spend Report & Payables Reconciliation (Check 4)
# ──────────────────────────────────────────────────────────────────────────────

def spend_report(db: Session, *, vendor_id: str | None = None, month: str | None = None) -> dict:
    """Spend report by month and by vendor for all approved/paid bills (`APPROVED`, `UNPAID`, `PAID`)."""
    q = (
        select(Expense, Vendor)
        .join(Vendor, Vendor.vendor_id == Expense.vendor_id)
        .where(Expense.status.in_(["APPROVED", "UNPAID", "PAID"]))
        .order_by(Expense.expense_date, Expense.expense_id)
    )
    if vendor_id:
        q = q.where(Expense.vendor_id == vendor_id)

    by_month: dict[str, dict[str, Decimal | int]] = defaultdict(
        lambda: {"bills": 0, "amount_excl_gst": ZERO, "gst_amount": ZERO, "total_amount": ZERO}
    )
    by_vendor: dict[str, dict] = {}
    by_vendor_month: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    grand_excl, grand_gst, grand_total = ZERO, ZERO, ZERO
    bill_count = 0

    for exp, ven in db.execute(q):
        ym = exp.expense_date.strftime("%Y-%m")
        if month and ym != month:
            continue
        excl = money(exp.amount_excl_gst)
        gst = money(exp.gst_amount)
        tot = money(exp.total_amount)

        m = by_month[ym]
        m["bills"] += 1
        m["amount_excl_gst"] += excl
        m["gst_amount"] += gst
        m["total_amount"] += tot

        v = by_vendor.setdefault(
            ven.vendor_id,
            {
                "vendor_id": ven.vendor_id,
                "vendor_name": ven.vendor_name,
                "bills": 0,
                "amount_excl_gst": ZERO,
                "gst_amount": ZERO,
                "total_amount": ZERO,
            },
        )
        v["bills"] += 1
        v["amount_excl_gst"] += excl
        v["gst_amount"] += gst
        v["total_amount"] += tot
        by_vendor_month[(ven.vendor_id, ym)] += tot

        grand_excl += excl
        grand_gst += gst
        grand_total += tot
        bill_count += 1

    monthly_rows = [
        {
            "month": ym,
            "bills": d["bills"],
            "amount_excl_gst": str(d["amount_excl_gst"]),
            "gst_amount": str(d["gst_amount"]),
            "total_amount": str(d["total_amount"]),
        }
        for ym, d in sorted(by_month.items())
    ]
    vendor_rows = sorted(by_vendor.values(), key=lambda r: r["total_amount"], reverse=True)
    for r in vendor_rows:
        r["amount_excl_gst"] = str(r["amount_excl_gst"])
        r["gst_amount"] = str(r["gst_amount"])
        r["total_amount"] = str(r["total_amount"])

    vendor_month_rows = [
        {"vendor_id": vid, "month": ym, "total_amount": str(tot)}
        for (vid, ym), tot in sorted(by_vendor_month.items())
    ]
    return {
        "bills": bill_count,
        "total_excl_gst": str(grand_excl),
        "total_gst": str(grand_gst),
        "grand_total": str(grand_total),
        "by_month": monthly_rows,
        "by_vendor": vendor_rows,
        "by_vendor_month": vendor_month_rows,
    }


def reconcile_payables(db: Session, as_of: date | None = None) -> dict:
    """Check 4: Ledger account 2001 (Accounts Payable) must equal unpaid approved expense bills."""
    ledger_2001 = account_balance(db, PAYABLE_ACCOUNT, as_of)
    unpaid_total = money(
        db.scalar(
            select(func.coalesce(func.sum(Expense.total_amount), 0)).where(
                Expense.status.in_(PAYABLE_EXPENSE_STATUSES)
            )
        )
    )
    unpaid_count = db.scalar(
        select(func.count(Expense.expense_id)).where(Expense.status.in_(PAYABLE_EXPENSE_STATUSES))
    ) or 0
    return {
        "as_of": (as_of or get_settings().demo_today).isoformat(),
        "ledger_2001": str(ledger_2001),
        "unpaid_expenses": str(unpaid_total),
        "unpaid_count": unpaid_count,
        "difference": str(ledger_2001 - unpaid_total),
        "ok": ledger_2001 == unpaid_total,
    }
