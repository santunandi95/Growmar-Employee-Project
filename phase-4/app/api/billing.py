"""Clients, invoices, payments and receivables (Task 10)."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import not_found
from app.core.security import require_role
from app.models.billing import Client, Invoice
from app.services import billing_service as svc

router = APIRouter(
    tags=["Invoices & receivables"],
    dependencies=[Depends(require_role("ADMIN"))],
)


class ItemIn(BaseModel):
    description: str | None = None
    quantity: float | str = 1
    unit_price: float | str
    revenue_account: str


class InvoiceIn(BaseModel):
    client_id: str
    invoice_date: date
    items: list[ItemIn] = Field(min_length=1)
    po_number: str | None = None
    created_by: str | None = None


class PaymentIn(BaseModel):
    amount: float | str
    payment_date: date
    payment_mode: str = "NEFT"
    reference_no: str | None = None
    received_by: str | None = None


def invoice_dict(i: Invoice, with_items: bool = False) -> dict:
    d = {"invoice_id": i.invoice_id, "invoice_number": i.invoice_number, "client_id": i.client_id,
         "invoice_date": i.invoice_date.isoformat(), "due_date": i.due_date.isoformat(), "status": i.status,
         "subtotal": str(i.subtotal), "gst_rate_percent": str(i.gst_rate_percent), "gst_amount": str(i.gst_amount),
         "total_amount": str(i.total_amount), "amount_paid": str(i.amount_paid), "balance_due": str(i.balance_due),
         "ledger_entry_id": i.ledger_entry_id}
    if with_items:
        d["items"] = [{"line_no": it.line_no, "description": it.description, "quantity": str(it.quantity),
                       "unit_price": str(it.unit_price), "amount": str(it.amount),
                       "revenue_account": it.revenue_account} for it in i.items]
        d["payments"] = [{"payment_id": p.payment_id, "payment_date": p.payment_date.isoformat(),
                          "amount": str(p.amount), "ledger_entry_id": p.ledger_entry_id} for p in i.payments]
    return d


def _get(db: Session, invoice_id: str) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise not_found(f"Invoice {invoice_id}")
    return inv


@router.get("/clients", summary="Clients")
def clients(page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    q = select(Client).order_by(Client.client_id).offset((page - 1) * size).limit(size)
    return [{"client_id": c.client_id, "client_name": c.client_name, "client_type": c.client_type,
             "payment_terms_days": c.payment_terms_days} for c in db.scalars(q)]


@router.get("/invoices", summary="List invoices")
def list_invoices(status: str | None = None, client_id: str | None = None,
                  page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    q = select(Invoice).order_by(Invoice.invoice_date.desc(), Invoice.invoice_id.desc())
    if status:
        q = q.where(Invoice.status == status.upper())
    if client_id:
        q = q.where(Invoice.client_id == client_id)
    rows = list(db.scalars(q.offset((page - 1) * size).limit(size)))
    return {"items": [invoice_dict(i) for i in rows], "page": page, "size": size}


@router.post("/invoices", status_code=201, summary="Create a DRAFT invoice (posts nothing)")
def create_invoice(body: InvoiceIn, db: Session = Depends(get_db)):
    inv = svc.create_invoice(db, client_id=body.client_id, invoice_date=body.invoice_date,
                             items=[i.model_dump() for i in body.items], po_number=body.po_number,
                             created_by=body.created_by)
    db.commit()
    return invoice_dict(inv, True)


@router.get("/invoices/{invoice_id}", summary="One invoice with items and payments")
def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    return invoice_dict(_get(db, invoice_id), True)


@router.post("/invoices/{invoice_id}/send", summary="Send: DRAFT -> SENT and post to the ledger")
def send(invoice_id: str, db: Session = Depends(get_db)):
    _get(db, invoice_id)
    inv = svc.send_invoice(db, invoice_id)
    db.commit()
    return invoice_dict(inv, True)


@router.post("/invoices/{invoice_id}/payments", status_code=201, summary="Record a payment")
def pay(invoice_id: str, body: PaymentIn, db: Session = Depends(get_db)):
    _get(db, invoice_id)
    p = svc.record_payment(db, invoice_id, amount=body.amount, payment_date=body.payment_date,
                           payment_mode=body.payment_mode, reference_no=body.reference_no, received_by=body.received_by)
    db.commit()
    return {"payment_id": p.payment_id, "amount": str(p.amount), "ledger_entry_id": p.ledger_entry_id,
            "invoice": invoice_dict(_get(db, invoice_id))}


@router.post("/invoices/{invoice_id}/cancel", summary="Cancel (a posted invoice is reversed, never edited)")
def cancel(invoice_id: str, db: Session = Depends(get_db)):
    _get(db, invoice_id)
    inv = svc.cancel_invoice(db, invoice_id)
    db.commit()
    return invoice_dict(inv)


@router.get("/receivables", summary="Who owes what (open invoices by client)")
def receivables(as_of: date | None = None, db: Session = Depends(get_db)):
    return svc.receivables(db, as_of)


@router.get("/reports/receivables-reconciliation", summary="Ledger 1100 versus open invoices")
def reconciliation(as_of: date | None = None, db: Session = Depends(get_db)):
    return svc.reconcile_receivables(db, as_of)
