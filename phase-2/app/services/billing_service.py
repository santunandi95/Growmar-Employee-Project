"""Invoices, payments and receivables (Task 10).

Posting rules (ledger):
  * Invoice SENT        : Dr 1100 receivable (total) / Cr revenue account(s) (subtotal) / Cr 2200 GST output
  * Payment received    : Dr 1001 bank / Cr 1100 receivable
  * DRAFT and CANCELLED invoices post nothing.
  * Cancelling a SENT invoice (no payments yet) posts a REVERSAL of its entry. The old entry is never edited.
Statuses: DRAFT -> SENT -> PARTIALLY_PAID -> PAID, SENT/PARTIALLY_PAID -> OVERDUE (past due date), -> CANCELLED.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.billing import OPEN_STATUSES, Client, Invoice, InvoiceItem, InvoicePayment
from app.models.ledger import LedgerError
from app.services.ledger_service import (
    ZERO, account_balance, create_journal_entry, financial_year_label, money, reverse_entry,
)

GST_DOMESTIC = Decimal("18")
RECEIVABLE, BANK, GST_OUTPUT = "1100", "1001", "2200"


def _next(db: Session, model, col, prefix: str) -> int:
    last = db.scalar(select(func.max(col)).where(col.like(f"{prefix}%")))
    return int(last[len(prefix):]) + 1 if last else 1


def _get_invoice(db: Session, invoice_id: str) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise LedgerError(f"Invoice {invoice_id} not found.")
    return inv


# ──────────────────────────────────────────────────────────────────────────────
# Create (DRAFT: no ledger entry)
# ──────────────────────────────────────────────────────────────────────────────

def create_invoice(db: Session, *, client_id: str, invoice_date: date, items: list[dict],
                   po_number: str | None = None, created_by: str | None = None) -> Invoice:
    client = db.get(Client, client_id)
    if client is None:
        raise LedgerError(f"Client {client_id} not found.")
    if not items:
        raise LedgerError("An invoice needs at least one item.")

    clean, subtotal = [], ZERO
    for n, it in enumerate(items, start=1):
        qty, price = Decimal(str(it.get("quantity", 1))), money(it.get("unit_price"))
        if qty <= 0 or price <= 0:
            raise LedgerError(f"Item {n}: quantity and unit price must be above zero.")
        amount = money(qty * price)
        clean.append({"description": it.get("description") or "Services", "quantity": qty,
                      "unit_price": price, "amount": amount, "revenue_account": str(it["revenue_account"])})
        subtotal += amount

    rate = GST_DOMESTIC if client.client_type == "DOMESTIC" else Decimal("0")  # export clients: no GST
    gst = money(subtotal * rate / 100)
    fy = financial_year_label(invoice_date)
    seq = _next(db, Invoice, Invoice.invoice_number, f"INV/{fy}/")  # fresh sequence every financial year
    inv_no = _next(db, Invoice, Invoice.invoice_id, "INV-")

    inv = Invoice(
        invoice_id=f"INV-{inv_no:05d}", invoice_number=f"INV/{fy}/{seq:04d}", client_id=client_id,
        invoice_date=invoice_date, due_date=invoice_date + timedelta(days=client.payment_terms_days),
        service_line_account=clean[0]["revenue_account"], currency="INR",
        subtotal=subtotal, gst_rate_percent=rate, gst_amount=gst, total_amount=subtotal + gst,
        amount_paid=ZERO, balance_due=subtotal + gst, status="DRAFT", po_number=po_number,
        carried_in_from_prior_period="N", created_by=created_by,
    )
    db.add(inv)
    db.flush()
    for i, c in enumerate(clean, start=1):
        db.add(InvoiceItem(invoice_item_id=f"II-{_next(db, InvoiceItem, InvoiceItem.invoice_item_id, 'II-'):06d}",
                           invoice_id=inv.invoice_id, line_no=i, **c))
        db.flush()
    db.refresh(inv)
    return inv


# ──────────────────────────────────────────────────────────────────────────────
# Send (first posting)
# ──────────────────────────────────────────────────────────────────────────────

def send_invoice(db: Session, invoice_id: str, created_by: str | None = None) -> Invoice:
    inv = _get_invoice(db, invoice_id)
    if inv.status != "DRAFT":
        raise LedgerError(f"Only a DRAFT invoice can be sent (this one is {inv.status}).")
    if inv.ledger_entry_id:
        raise LedgerError(f"Invoice {inv.invoice_number} is already posted to {inv.ledger_entry_id}.")

    revenue: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for it in inv.items:
        revenue[it.revenue_account] += money(it.amount)
    lines = [{"account_code": RECEIVABLE, "debit": inv.total_amount, "credit": ZERO,
              "line_description": f"Receivable {inv.invoice_number}"}]
    for acct in sorted(revenue):
        lines.append({"account_code": acct, "debit": ZERO, "credit": revenue[acct],
                      "line_description": f"Revenue {inv.invoice_number}"})
    if inv.gst_amount > 0:
        lines.append({"account_code": GST_OUTPUT, "debit": ZERO, "credit": inv.gst_amount,
                      "line_description": f"GST output {inv.invoice_number}"})

    entry = create_journal_entry(
        db, entry_date=inv.invoice_date, description=f"Invoice {inv.invoice_number} - {inv.client.client_name}",
        lines=lines, source_type="INVOICE", source_id=inv.invoice_id, created_by=created_by,
    )
    inv.ledger_entry_id = entry.entry_id
    inv.status = "SENT"
    db.flush()
    return inv


# ──────────────────────────────────────────────────────────────────────────────
# Payments
# ──────────────────────────────────────────────────────────────────────────────

def record_payment(db: Session, invoice_id: str, *, amount, payment_date: date, payment_mode: str = "NEFT",
                   reference_no: str | None = None, received_by: str | None = None) -> InvoicePayment:
    inv = _get_invoice(db, invoice_id)
    if inv.status not in OPEN_STATUSES:
        raise LedgerError(f"Invoice {inv.invoice_number} is {inv.status}: payments are accepted only on "
                          f"{', '.join(OPEN_STATUSES)} invoices.")
    amount = money(amount)
    if amount <= 0:
        raise LedgerError("Payment amount must be above zero.")
    if amount > inv.balance_due:
        raise LedgerError(f"Payment {amount} is more than the balance due {inv.balance_due}.")

    pay_no = _next(db, InvoicePayment, InvoicePayment.payment_id, "PAY-")
    payment_id = f"PAY-{pay_no:05d}"
    entry = create_journal_entry(
        db, entry_date=payment_date, description=f"Receipt {payment_id} for {inv.invoice_number}",
        lines=[{"account_code": BANK, "debit": amount, "credit": ZERO, "line_description": f"Receipt {payment_id}"},
               {"account_code": RECEIVABLE, "debit": ZERO, "credit": amount,
                "line_description": f"Settle {inv.invoice_number}"}],
        source_type="INVOICE_PAYMENT", source_id=payment_id, created_by=received_by,
    )
    pay = InvoicePayment(payment_id=payment_id, invoice_id=invoice_id, payment_date=payment_date, amount=amount,
                         payment_mode=payment_mode, reference_no=reference_no, received_by=received_by,
                         ledger_entry_id=entry.entry_id)
    db.add(pay)
    inv.amount_paid = money(inv.amount_paid) + amount
    inv.balance_due = money(inv.total_amount) - inv.amount_paid
    inv.last_payment_date = payment_date
    inv.status = "PAID" if inv.balance_due == 0 else "PARTIALLY_PAID"
    db.flush()
    return pay


# ──────────────────────────────────────────────────────────────────────────────
# Cancel
# ──────────────────────────────────────────────────────────────────────────────

def cancel_invoice(db: Session, invoice_id: str, created_by: str | None = None, reason: str | None = None) -> Invoice:
    """DRAFT: just cancel (nothing was posted). SENT/OVERDUE with no payment: post a reversal, then cancel.
    With payments: refused (a credit note / refund is needed first)."""
    inv = _get_invoice(db, invoice_id)
    if inv.status == "CANCELLED":
        raise LedgerError(f"Invoice {inv.invoice_number} is already cancelled.")
    if inv.status == "PAID" or money(inv.amount_paid) > 0:
        raise LedgerError(f"Invoice {inv.invoice_number} has payments; it cannot be cancelled. "
                          f"Refund the customer or issue a credit note instead.")
    if inv.ledger_entry_id:  # was posted -> reverse, never edit
        reverse_entry(db, inv.ledger_entry_id, created_by=created_by,
                      reason=reason or f"invoice {inv.invoice_number} cancelled")
    inv.status = "CANCELLED"
    inv.balance_due = ZERO
    db.flush()
    return inv


def refresh_overdue(db: Session, as_of: date | None = None) -> int:
    """Mark SENT / PARTIALLY_PAID invoices past their due date as OVERDUE (status only, nothing to post)."""
    as_of = as_of or get_settings().demo_today
    rows = db.scalars(select(Invoice).where(Invoice.status.in_(["SENT", "PARTIALLY_PAID"]),
                                            Invoice.due_date < as_of, Invoice.balance_due > 0)).all()
    for inv in rows:
        inv.status = "OVERDUE"
    db.flush()
    return len(rows)


# ──────────────────────────────────────────────────────────────────────────────
# Receivables list and reconciliation (check 3)
# ──────────────────────────────────────────────────────────────────────────────

def receivables(db: Session, as_of: date | None = None) -> dict:
    """Who owes what: open invoices grouped by client, biggest debt first."""
    as_of = as_of or get_settings().demo_today
    rows = db.execute(
        select(Invoice, Client).join(Client, Client.client_id == Invoice.client_id)
        .where(Invoice.status.in_(OPEN_STATUSES)).order_by(Client.client_id, Invoice.invoice_date)
    ).all()
    clients: dict[str, dict] = {}
    for inv, cl in rows:
        c = clients.setdefault(cl.client_id, {"client_id": cl.client_id, "client_name": cl.client_name,
                                             "open_invoices": 0, "total_due": ZERO, "overdue_due": ZERO, "invoices": []})
        due = money(inv.balance_due)
        days_over = max(0, (as_of - inv.due_date).days)
        c["open_invoices"] += 1
        c["total_due"] += due
        if days_over > 0:
            c["overdue_due"] += due
        c["invoices"].append({"invoice_id": inv.invoice_id, "invoice_number": inv.invoice_number,
                              "invoice_date": inv.invoice_date.isoformat(), "due_date": inv.due_date.isoformat(),
                              "status": inv.status, "total_amount": str(inv.total_amount),
                              "amount_paid": str(inv.amount_paid), "balance_due": str(due),
                              "days_overdue": days_over})
    out = sorted(clients.values(), key=lambda c: c["total_due"], reverse=True)
    grand = sum((c["total_due"] for c in out), ZERO)
    for c in out:
        c["total_due"], c["overdue_due"] = str(c["total_due"]), str(c["overdue_due"])
    return {"as_of": as_of.isoformat(), "clients": out, "total_receivable": str(grand)}


def reconcile_receivables(db: Session, as_of: date | None = None) -> dict:
    """Check 3: ledger account 1100 must equal the balances of the open invoices."""
    ledger = account_balance(db, RECEIVABLE, as_of)
    open_total = money(db.scalar(select(func.coalesce(func.sum(Invoice.balance_due), 0))
                                 .where(Invoice.status.in_(OPEN_STATUSES))))
    return {"as_of": (as_of or get_settings().demo_today).isoformat(), "ledger_1100": str(ledger),
            "open_invoices": str(open_total), "difference": str(ledger - open_total), "ok": ledger == open_total}
