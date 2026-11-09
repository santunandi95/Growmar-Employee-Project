"""Tax rules and statutory reports (Task 14).

* Rules (read): ADMIN or HR.        * Rule changes (write): ADMIN only, always with a login token.
* Every change is written to `tax_rule_changes` (who, old value, new value, why).
* Approved/paid payroll runs keep their saved payroll_items; changing a rule never rewrites them.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, not_found
from app.core.security import CurrentUser, require_role
from app.models.tax import TaxRuleChange, TaxSlab
from app.services import statutory_reports as reports
from app.services import tax_rules

router = APIRouter(prefix="/tax", tags=["Tax & Statutory"])

AdminOnly = Annotated[CurrentUser, Depends(require_role("ADMIN", strict=True))]
HrOrAdmin = Annotated[CurrentUser, Depends(require_role("ADMIN", "HR", strict=True))]
DB = Annotated[Session, Depends(get_db)]


def _slab_dict(s: TaxSlab) -> dict:
    return {
        "slab_id": s.slab_id, "regime": s.regime, "financial_year": s.financial_year,
        "income_from": str(s.income_from), "income_to": str(s.income_to) if s.income_to is not None else None,
        "rate_percent": str(s.rate_percent), "effective_from": s.effective_from.isoformat(), "note": s.note,
    }


@router.get("/slabs", summary="List tax slabs (optionally one regime / financial year)")
def list_slabs(_u: HrOrAdmin, db: DB, regime: str | None = None, financial_year: str | None = None):
    q = select(TaxSlab).order_by(TaxSlab.regime, TaxSlab.effective_from, TaxSlab.income_from)
    if regime:
        q = q.where(TaxSlab.regime == regime.upper())
    if financial_year:
        q = q.where(TaxSlab.financial_year == financial_year)
    return [_slab_dict(s) for s in db.scalars(q)]


@router.get("/rules", summary="All rules in force on a date (slabs, deduction, rebate, cess, PF, ESI, PT, OT)")
def rules_in_force(_u: HrOrAdmin, db: DB, on_date: date | None = None):
    r = tax_rules.load_rules(db, on_date or date.today())
    return {
        "on_date": (on_date or date.today()).isoformat(), "source": r.source,
        "slabs": [{"from": str(s.lower), "to": str(s.upper) if s.upper is not None else None,
                   "rate_percent": str(s.rate * 100)} for s in r.slabs],
        "standard_deduction": str(r.standard_deduction), "rebate_threshold": str(r.rebate_threshold),
        "cess_percent": str(r.cess_rate * 100),
        "pf": {"employee_percent": str(r.pf_employee_rate * 100), "employer_percent": str(r.pf_employer_rate * 100),
               "wage_ceiling": str(r.pf_wage_ceiling)},
        "esi": {"employee_percent": str(r.esi_employee_rate * 100), "employer_percent": str(r.esi_employer_rate * 100),
                "wage_limit": str(r.esi_wage_limit)},
        "professional_tax": {"amount": str(r.pt_amount), "gross_threshold": str(r.pt_threshold)},
        "overtime": {"multiplier": str(r.ot_multiplier), "monthly_cap_hours": str(r.ot_monthly_cap_hours),
                     "working_hours_per_month": str(r.working_hours)},
    }


@router.get("/calculate", summary="Show every step of the annual tax for an annual pay figure")
def calculate(_u: HrOrAdmin, db: DB, annual_pay: str, on_date: date | None = None):
    try:
        amount = Decimal(annual_pay)
    except InvalidOperation:
        raise AppError(422, "VALIDATION_ERROR", "annual_pay must be a number", [{"field": "annual_pay", "issue": "not a number"}])
    if amount < 0:
        raise AppError(422, "VALIDATION_ERROR", "annual_pay cannot be negative",
                       [{"field": "annual_pay", "issue": "negative"}])
    steps = tax_rules.tax_breakdown(amount, tax_rules.load_rules(db, on_date or date.today()))
    return {k: str(v) for k, v in steps.items()}


class SlabChange(BaseModel):
    rate_percent: Decimal | None = Field(None, ge=0, le=100)
    income_from: Decimal | None = Field(None, ge=0)
    income_to: Decimal | None = Field(None, ge=0)
    reason: str = Field(min_length=3, max_length=300)


def _check_band_set(db: Session, changed: TaxSlab) -> None:
    """After a change the bands of that regime + effective date must still start at 0, touch and not overlap."""
    peers = [s for s in db.scalars(select(TaxSlab).where(
        TaxSlab.regime == changed.regime, TaxSlab.effective_from == changed.effective_from)) if s.slab_id != changed.slab_id]
    bands = sorted(peers + [changed], key=lambda s: s.income_from)
    problems = []
    if bands[0].income_from != 0:
        problems.append("the first band must start at 0")
    for a, b in zip(bands, bands[1:]):
        if a.income_to is None or a.income_to != b.income_from:
            problems.append(f"band {a.slab_id} must end exactly where {b.slab_id} starts (no gap, no overlap)")
    for s in bands:
        if s.income_to is not None and s.income_to <= s.income_from:
            problems.append(f"band {s.slab_id}: income_to must be above income_from")
    if problems:
        raise AppError(422, "VALIDATION_ERROR", "Slab change would break the band table: " + "; ".join(problems),
                       [{"field": "income_from/income_to", "issue": p} for p in problems])


@router.patch("/slabs/{slab_id}", summary="Change one slab (ADMIN only; audited)")
def change_slab(slab_id: str, body: SlabChange, user: AdminOnly, db: DB):
    slab = db.get(TaxSlab, slab_id)
    if slab is None:
        raise not_found(f"Tax slab {slab_id}")
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    if not changes:
        raise AppError(422, "VALIDATION_ERROR", "Send at least one of rate_percent, income_from, income_to")
    audit = []
    for field, new in changes.items():
        old = getattr(slab, field)
        if (old is None and new is None) or (old is not None and new is not None and Decimal(old) == new):
            continue
        audit.append(TaxRuleChange(changed_by=user.user_id, table_name="tax_slabs", rule_key=slab_id, field=field,
                                   old_value=None if old is None else str(old),
                                   new_value=None if new is None else str(new), reason=body.reason))
        setattr(slab, field, new)
    if not audit:
        return {**_slab_dict(slab), "changed": False}
    db.flush()
    _check_band_set(db, slab)  # raises 422 and the whole request rolls back
    db.add_all(audit)
    db.commit()
    tax_rules.clear_rules_cache(db)
    return {**_slab_dict(slab), "changed": True, "changes": [
        {"field": a.field, "old": a.old_value, "new": a.new_value} for a in audit]}


@router.get("/changes", summary="Audit trail of rule changes")
def list_changes(_u: AdminOnly, db: DB, limit: int = Query(50, ge=1, le=500)):
    rows = db.scalars(select(TaxRuleChange).order_by(TaxRuleChange.change_id.desc()).limit(limit))
    return [{"change_id": r.change_id, "changed_at": r.changed_at.isoformat(), "changed_by": r.changed_by,
             "table": r.table_name, "rule": r.rule_key, "field": r.field, "old": r.old_value,
             "new": r.new_value, "reason": r.reason} for r in rows]


# ── Statutory reports (monthly PF, ESI, TDS) ─────────────────────────────────

@router.get("/reports/{kind}", summary="Monthly PF, ESI or TDS report from saved payroll items")
def statutory_report(kind: str, _u: HrOrAdmin, db: DB, month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
                     department_id: str | None = None):
    k = kind.lower()
    if k not in reports.KINDS:
        raise not_found(f"Report '{kind}' (use pf, esi or tds)")
    return reports.build_report(db, k, month, department_id)
