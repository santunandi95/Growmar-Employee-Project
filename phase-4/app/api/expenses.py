"""Vendors, expense bills, approval workflow, duplicate check, and spend reports (Task 11)."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import not_found
from app.core.security import require_role
from app.models.billing import Expense, Vendor
from app.services import expense_service as svc

router = APIRouter(
    tags=["Vendors & expenses"],
    dependencies=[Depends(require_role("ADMIN"))],
)


class VendorIn(BaseModel):
    vendor_name: str
    primary_expense_account: str = "5101"
    payment_terms_days: int = 30
    city: str | None = None
    gst_registration: str | None = None


class ExpenseIn(BaseModel):
    vendor_id: str
    expense_date: date
    category_account: str
    bill_reference: str
    description: str
    department_id: str
    amount_excl_gst: float | str
    gst_rate_percent: float | str = 18
    submitted_by: str
    allow_duplicate: bool = False


class ApproveIn(BaseModel):
    approved_by: str


class PayExpenseIn(BaseModel):
    paid_date: date | None = None
    payment_mode: str = "NEFT"
    paid_by: str | None = None


def expense_dict(e: Expense) -> dict:
    return {
        "expense_id": e.expense_id,
        "expense_date": e.expense_date.isoformat(),
        "category_account": e.category_account,
        "vendor_id": e.vendor_id,
        "bill_reference": e.bill_reference,
        "description": e.description,
        "department_id": e.department_id,
        "amount_excl_gst": str(e.amount_excl_gst),
        "gst_rate_percent": str(e.gst_rate_percent),
        "gst_amount": str(e.gst_amount),
        "total_amount": str(e.total_amount),
        "due_date": e.due_date.isoformat(),
        "paid_date": e.paid_date.isoformat() if e.paid_date else None,
        "status": e.status,
        "payment_mode": e.payment_mode,
        "submitted_by": e.submitted_by,
        "approved_by": e.approved_by,
        "ledger_entry_id": e.ledger_entry_id,
        "payment_ledger_entry_id": e.payment_ledger_entry_id,
    }


@router.get("/vendors", summary="List vendors")
def list_vendors(page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    q = select(Vendor).order_by(Vendor.vendor_id).offset((page - 1) * size).limit(size)
    return [
        {
            "vendor_id": v.vendor_id,
            "vendor_name": v.vendor_name,
            "primary_expense_account": v.primary_expense_account,
            "payment_terms_days": v.payment_terms_days,
            "city": v.city,
            "gst_registration": v.gst_registration,
            "is_active": v.is_active,
        }
        for v in db.scalars(q)
    ]


@router.post("/vendors", status_code=201, summary="Create a vendor")
def create_vendor(body: VendorIn, db: Session = Depends(get_db)):
    vid = f"V-{svc._next(db, Vendor, Vendor.vendor_id, 'V-'):03d}"
    v = Vendor(
        vendor_id=vid,
        vendor_name=body.vendor_name.strip(),
        primary_expense_account=body.primary_expense_account,
        payment_terms_days=body.payment_terms_days,
        city=body.city,
        gst_registration=body.gst_registration,
        is_active="Y",
    )
    db.add(v)
    db.commit()
    return {
        "vendor_id": v.vendor_id,
        "vendor_name": v.vendor_name,
        "primary_expense_account": v.primary_expense_account,
        "payment_terms_days": v.payment_terms_days,
        "city": v.city,
        "gst_registration": v.gst_registration,
        "is_active": v.is_active,
    }


@router.get("/expenses", summary="List expense bills")
def list_expenses(
    status: str | None = None,
    vendor_id: str | None = None,
    department_id: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = select(Expense).order_by(Expense.expense_date.desc(), Expense.expense_id.desc())
    if status:
        q = q.where(Expense.status == status.upper())
    if vendor_id:
        q = q.where(Expense.vendor_id == vendor_id)
    if department_id:
        q = q.where(Expense.department_id == department_id)
    rows = list(db.scalars(q.offset((page - 1) * size).limit(size)))
    return {"items": [expense_dict(r) for r in rows], "page": page, "size": size}


@router.post("/expenses", status_code=201, summary="Submit a vendor bill (status=SUBMITTED, posts nothing)")
def create_expense(body: ExpenseIn, db: Session = Depends(get_db)):
    exp = svc.submit_expense(
        db,
        vendor_id=body.vendor_id,
        expense_date=body.expense_date,
        category_account=body.category_account,
        bill_reference=body.bill_reference,
        description=body.description,
        department_id=body.department_id,
        amount_excl_gst=body.amount_excl_gst,
        gst_rate_percent=body.gst_rate_percent,
        submitted_by=body.submitted_by,
        allow_duplicate=body.allow_duplicate,
    )
    db.commit()
    return expense_dict(exp)


@router.get("/expenses/spend-report", summary="Spend report by month and vendor")
def get_spend_report(
    vendor_id: str | None = None,
    month: str | None = None,
    db: Session = Depends(get_db),
):
    return svc.spend_report(db, vendor_id=vendor_id, month=month)


@router.get("/expenses/duplicates", summary="Scan expense bills for likely duplicates")
def get_duplicates(db: Session = Depends(get_db)):
    pairs = svc.scan_existing_duplicates(db)
    return {"count": len(pairs), "duplicates": pairs}


@router.get("/expenses/{expense_id}", summary="Get one expense bill")
def get_expense(expense_id: str, db: Session = Depends(get_db)):
    exp = db.get(Expense, expense_id)
    if exp is None:
        raise not_found(f"Expense bill {expense_id}")
    return expense_dict(exp)


@router.post("/expenses/{expense_id}/approve", summary="Approve a bill and post Dr Expense + Dr 1200 / Cr 2001")
def approve(expense_id: str, body: ApproveIn, db: Session = Depends(get_db)):
    if db.get(Expense, expense_id) is None:
        raise not_found(f"Expense bill {expense_id}")
    exp = svc.approve_expense(db, expense_id, approved_by=body.approved_by)
    db.commit()
    return expense_dict(exp)


@router.post("/expenses/{expense_id}/pay", summary="Pay an approved bill: Dr 2001 / Cr 1001")
def pay(expense_id: str, body: PayExpenseIn | None = None, db: Session = Depends(get_db)):
    if db.get(Expense, expense_id) is None:
        raise not_found(f"Expense bill {expense_id}")
    body = body or PayExpenseIn()
    exp = svc.pay_expense(
        db,
        expense_id,
        paid_date=body.paid_date,
        payment_mode=body.payment_mode,
        paid_by=body.paid_by,
    )
    db.commit()
    return expense_dict(exp)


@router.get("/reports/payables-reconciliation", summary="Ledger 2001 versus unpaid approved expenses")
def payables_reconciliation(as_of: date | None = None, db: Session = Depends(get_db)):
    return svc.reconcile_payables(db, as_of)
