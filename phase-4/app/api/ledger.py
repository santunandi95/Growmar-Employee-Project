"""Ledger endpoints (Task 9): chart of accounts, journal entries, balances, payroll posting."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, not_found
from app.core.security import require_role
from app.models.ledger import Account, JournalEntry
from app.services import ledger_service as svc
from app.services import financial_reports as fin

router = APIRouter(
    prefix="/ledger",
    tags=["Ledger"],
    dependencies=[Depends(require_role("ADMIN"))],
)


class LineIn(BaseModel):
    account_code: str
    debit: str | float | int = 0
    credit: str | float | int = 0
    cost_center_department_id: str | None = None
    line_description: str | None = None


class EntryIn(BaseModel):
    entry_date: date
    description: str
    lines: list[LineIn] = Field(min_length=1)
    created_by: str | None = None


class ReverseIn(BaseModel):
    entry_date: date | None = None
    reason: str | None = None
    created_by: str | None = None


def entry_dict(e: JournalEntry, reversed_by: str | None = None) -> dict:
    return {
        "entry_id": e.entry_id, "entry_date": e.entry_date.isoformat(), "posting_period": e.posting_period,
        "financial_year": e.financial_year, "description": e.description, "source_type": e.source_type,
        "source_id": e.source_id, "status": e.status, "total_debit": str(e.total_debit),
        "total_credit": str(e.total_credit), "reverses_entry_id": e.reverses_entry_id,
        "reversed_by": reversed_by, "created_by": e.created_by,
        "lines": [{"line_no": l.line_no, "account_code": l.account_code, "debit": str(l.debit),
                   "credit": str(l.credit), "cost_center_department_id": l.cost_center_department_id,
                   "line_description": l.line_description} for l in e.lines],
    }


@router.get("/accounts", summary="Chart of accounts")
def accounts(db: Session = Depends(get_db)):
    return [{"account_code": a.account_code, "account_name": a.account_name, "account_type": a.account_type,
             "normal_balance": a.normal_balance, "parent_code": a.parent_code, "is_group": a.is_group}
            for a in db.scalars(select(Account).order_by(Account.account_code))]


@router.get("/accounts/{account_code}/balance", summary="Balance of an account on a date")
def balance(account_code: str, as_of: date | None = None, db: Session = Depends(get_db)):
    if db.get(Account, account_code) is None:
        raise not_found(f"Account {account_code}")
    return {"account_code": account_code, "as_of": as_of.isoformat() if as_of else None,
            "balance": str(svc.account_balance(db, account_code, as_of))}


@router.get("/trial-balance", summary="Every account with total debits and credits")
def trial_balance(as_of: date | None = None, db: Session = Depends(get_db)):
    return svc.trial_balance(db, as_of)


@router.get("/reports/trial-balance", summary="Task 15: trial balance for a date range (opening, movement, closing)")
def report_trial_balance(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                         db: Session = Depends(get_db)):
    _check_range(date_from, date_to)
    return fin.trial_balance(db, date_from, date_to)


@router.get("/reports/profit-and-loss", summary="Task 15: revenue, expenses and net profit for a date range")
def report_profit_and_loss(date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                           db: Session = Depends(get_db)):
    _check_range(date_from, date_to)
    return fin.profit_and_loss(db, date_from, date_to)


@router.get("/reports/balance-sheet", summary="Task 15: assets, liabilities, equity and current profit on a date")
def report_balance_sheet(as_of: date | None = None, db: Session = Depends(get_db)):
    return fin.balance_sheet(db, as_of)


def _check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise AppError(422, "VALIDATION_ERROR", "'from' must not be after 'to'",
                       [{"field": "from", "issue": "after 'to'"}])


@router.get("/journal-entries", summary="List journal entries (newest first)")
def list_entries(source_type: str | None = None, source_id: str | None = None,
                 page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=500),
                 limit: int | None = Query(None, ge=1, le=500), db: Session = Depends(get_db)):
    eff_size = limit or size
    q = select(JournalEntry).order_by(JournalEntry.entry_id.desc())
    if source_type:
        q = q.where(JournalEntry.source_type == source_type)
    if source_id:
        q = q.where(JournalEntry.source_id == source_id)
    q = q.offset((page - 1) * eff_size).limit(eff_size)
    return [entry_dict(e) for e in db.scalars(q)]


@router.post("/journal-entries", status_code=201,
             summary="Post a balanced entry (unbalanced entries are refused with 422)")
def create_entry(body: EntryIn, db: Session = Depends(get_db)):
    entry = svc.create_journal_entry(
        db, entry_date=body.entry_date, description=body.description,
        lines=[l.model_dump() for l in body.lines], created_by=body.created_by,
    )
    db.commit()
    return entry_dict(entry)


@router.get("/journal-entries/{entry_id}", summary="One entry with its lines")
def get_entry(entry_id: str, db: Session = Depends(get_db)):
    e = db.get(JournalEntry, entry_id)
    if e is None:
        raise not_found(f"Journal entry {entry_id}")
    rev = db.scalar(select(JournalEntry.entry_id).where(JournalEntry.reverses_entry_id == entry_id))
    return entry_dict(e, rev)


@router.post("/journal-entries/{entry_id}/reverse", status_code=201,
             summary="Correct a mistake: post the opposite entry")
def reverse(entry_id: str, body: ReverseIn | None = None, db: Session = Depends(get_db)):
    body = body or ReverseIn()
    if db.get(JournalEntry, entry_id) is None:
        raise not_found(f"Journal entry {entry_id}")
    rev = svc.reverse_entry(db, entry_id, entry_date=body.entry_date, created_by=body.created_by, reason=body.reason)
    db.commit()
    return entry_dict(rev)


@router.patch("/journal-entries/{entry_id}", summary="Always refused: posted entries are read-only")
@router.put("/journal-entries/{entry_id}", include_in_schema=False)
@router.delete("/journal-entries/{entry_id}", include_in_schema=False)
def refuse_edit(entry_id: str):
    raise AppError(409, "CONFLICT", "Posted journal entries cannot be edited or deleted. "
                                    "Post a reversing entry instead: POST /ledger/journal-entries/{id}/reverse")


@router.post("/payroll-runs/{run_id}/post", summary="Post a payroll run to the ledger (idempotent)")
def post_payroll(run_id: str, created_by: str | None = None, db: Session = Depends(get_db)):
    entry, created = svc.post_payroll_run(db, run_id, created_by=created_by)
    db.commit()
    out = entry_dict(entry)
    out["created"] = created
    return out


@router.get("/reconciliation/payroll", summary="Check 2: Reconcile payroll runs against PAYROLL_RUN ledger entries")
def payroll_reconciliation(month: str | None = None, db: Session = Depends(get_db)):
    return svc.reconcile_payroll_ledger(db, month=month)
