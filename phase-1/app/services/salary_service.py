from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import conflict, invalid, not_found
from app.models.hr import Employee
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.schemas.salary import RevisionCreate

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def split_monthly_gross(monthly_gross: Decimal) -> dict[str, Decimal]:
    """BASIC 40%, HRA 50% of basic, CONV 1,600 (800 below 20,000), MED 1,250 (0 below 20,000), SPECIAL = balance."""
    basic = money(monthly_gross * Decimal("0.40"))
    hra = money(basic * Decimal("0.50"))
    low = monthly_gross < Decimal("20000")
    conv = Decimal("800") if low else Decimal("1600")
    med = Decimal("0") if low else Decimal("1250")
    special = money(monthly_gross - basic - hra - conv - med)
    return {"BASIC": basic, "HRA": hra, "CONV": conv, "MED": med, "SPECIAL": special}


def _employee(db: Session, employee_id: str) -> Employee:
    emp = db.get(Employee, employee_id)
    if not emp:
        raise not_found("Employee")
    return emp


def list_components(db: Session):
    return db.scalars(select(SalaryComponent).order_by(SalaryComponent.component_id)).all()


def get_structure(db: Session, employee_id: str, on_date: date) -> list[SalaryStructure]:
    """Pay components valid on `on_date` (both ends of a period are inclusive)."""
    _employee(db, employee_id)
    return list(db.scalars(
        select(SalaryStructure)
        .where(
            SalaryStructure.employee_id == employee_id,
            SalaryStructure.effective_from <= on_date,
            (SalaryStructure.effective_to.is_(None)) | (SalaryStructure.effective_to >= on_date),
        )
        .order_by(SalaryStructure.structure_id)
    ).all())


def salary_on(db: Session, employee_id: str, on_date: date) -> dict:
    rows = get_structure(db, employee_id, on_date)
    gross = sum((r.monthly_amount for r in rows if r.component_type == "EARNING"), Decimal("0"))
    return {
        "employee_id": employee_id,
        "on_date": on_date,
        "revision_id": rows[0].revision_id if rows else None,
        "effective_from": rows[0].effective_from if rows else None,
        "effective_to": rows[0].effective_to if rows else None,
        "monthly_fixed_gross": money(gross),
        "components": rows,
    }


def history(db: Session, employee_id: str) -> list[SalaryRevision]:
    _employee(db, employee_id)
    return list(db.scalars(
        select(SalaryRevision)
        .where(SalaryRevision.employee_id == employee_id)
        .order_by(SalaryRevision.effective_from, SalaryRevision.revision_id)
    ).all())


def _next_id(db: Session, model, column, prefix: str, width: int) -> int:
    last = db.scalar(select(func.max(column)).where(column.like(f"{prefix}-%")))
    return int(last.split("-")[1]) + 1 if last else 1


def revise_salary(db: Session, employee_id: str, data: RevisionCreate) -> SalaryRevision:
    """Close the current rows the day before `effective_from` and open a new set of rows."""
    emp = _employee(db, employee_id)
    start = data.effective_from
    if start.day != 1 and start != emp.hire_date:
        raise invalid("effective_from", "a revision takes effect on the 1st of a month")
    if start < emp.hire_date:
        raise invalid("effective_from", "cannot be before the hire date")
    if emp.exit_date and start > emp.exit_date:
        raise invalid("effective_from", "cannot be after the exit date")

    latest = db.scalar(select(func.max(SalaryStructure.effective_from)).where(SalaryStructure.employee_id == employee_id))
    if latest and start <= latest:
        raise conflict(f"overlaps an existing pay period starting {latest.isoformat()}; use a later date")

    previous = db.scalars(
        select(SalaryStructure).where(
            SalaryStructure.employee_id == employee_id,
            (SalaryStructure.effective_to.is_(None)) | (SalaryStructure.effective_to >= start),
        )
    ).all()
    prev_annual = money(sum((r.monthly_amount for r in previous if r.component_type == "EARNING"), Decimal("0")) * 12)
    for row in previous:
        row.effective_to = start - timedelta(days=1)

    pct = money((data.new_annual_fixed - prev_annual) / prev_annual * 100) if prev_annual else None
    rev_n = _next_id(db, SalaryRevision, SalaryRevision.revision_id, "SR", 5)
    revision = SalaryRevision(
        revision_id=f"SR-{rev_n:05d}", employee_id=employee_id, effective_from=start,
        revision_reason=data.revision_reason, previous_annual_fixed=prev_annual or None,
        new_annual_fixed=money(data.new_annual_fixed), pct_change=pct, role_id_after=emp.role_id,
        approved_by=data.approved_by,
    )
    db.add(revision)
    db.flush()

    names = {c.component_id: c for c in db.scalars(select(SalaryComponent)).all()}
    n = _next_id(db, SalaryStructure, SalaryStructure.structure_id, "SS", 6)
    for component_id, amount in split_monthly_gross(money(data.new_annual_fixed / 12)).items():
        comp = names.get(component_id)
        if comp is None:
            raise invalid("component", f"unknown salary component {component_id}")
        db.add(SalaryStructure(
            structure_id=f"SS-{n:06d}", employee_id=employee_id, component_id=component_id,
            component_name=comp.component_name, component_type=comp.component_type, monthly_amount=amount,
            effective_from=start, effective_to=None, revision_id=revision.revision_id,
        ))
        n += 1
    db.commit()
    return revision
