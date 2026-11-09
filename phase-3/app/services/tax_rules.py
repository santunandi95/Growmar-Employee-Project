"""Tax rules as data (Task 14).

How tax was found before this task (Task 7): module constants and a `_SLABS` list inside payroll_engine.py.
A budget change meant a code release. Now:

1. `load_rules(db, on_date)` reads `tax_slabs`, `tax_parameters` and `statutory_rates` and returns a `TaxRules`
   object for that date (latest rows whose `effective_from` is on or before the date).
2. `tax_breakdown()` / `annual_tax()` are pure functions of (annual pay, rules): easy to test, no database.
3. If the tables hold no rows at all (an empty test database) the built-in `DEFAULT_RULES` apply. They equal the
   official sample values, so behaviour is unchanged. Once rows exist, the data always wins.

Tax in plain steps (new regime, as the engine has always done it):
    taxable      = max(0, annual pay - standard deduction)
    slab tax     = sum of (part of taxable inside each band x band rate)
    rebate       : taxable <= rebate threshold  -> tax is 0
    marginal rel.: above the threshold, tax can never exceed (taxable - threshold)
    cess         = 4% of the tax after relief
    annual tax   = tax after relief + cess;   monthly TDS = annual tax / 12
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tax import StatutoryRate, TaxParameter, TaxSlab

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def _round2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Slab:
    lower: Decimal
    upper: Decimal | None  # None = no upper limit
    rate: Decimal  # fraction, e.g. 0.05


@dataclass(frozen=True)
class TaxRules:
    slabs: tuple[Slab, ...]
    standard_deduction: Decimal
    rebate_threshold: Decimal
    cess_rate: Decimal  # fraction, 0.04
    pf_employee_rate: Decimal
    pf_employer_rate: Decimal
    pf_wage_ceiling: Decimal
    esi_employee_rate: Decimal
    esi_employer_rate: Decimal
    esi_wage_limit: Decimal
    pt_amount: Decimal
    pt_threshold: Decimal
    ot_multiplier: Decimal
    ot_monthly_cap_hours: Decimal
    working_hours: Decimal
    source: str = "defaults"  # "database" when read from the tables


_D = Decimal
DEFAULT_RULES = TaxRules(
    slabs=(
        Slab(_D("0"), _D("400000"), _D("0")),
        Slab(_D("400000"), _D("800000"), _D("0.05")),
        Slab(_D("800000"), _D("1200000"), _D("0.10")),
        Slab(_D("1200000"), _D("1600000"), _D("0.15")),
        Slab(_D("1600000"), _D("2000000"), _D("0.20")),
        Slab(_D("2000000"), _D("2400000"), _D("0.25")),
        Slab(_D("2400000"), None, _D("0.30")),
    ),
    standard_deduction=_D("75000"),
    rebate_threshold=_D("1200000"),
    cess_rate=_D("0.04"),
    pf_employee_rate=_D("0.12"),
    pf_employer_rate=_D("0.12"),
    pf_wage_ceiling=_D("15000"),
    esi_employee_rate=_D("0.0075"),
    esi_employer_rate=_D("0.0325"),
    esi_wage_limit=_D("21000"),
    pt_amount=_D("200"),
    pt_threshold=_D("25000"),
    ot_multiplier=_D("2"),
    ot_monthly_cap_hours=_D("50"),
    working_hours=_D("208"),
)


# ── Pure maths ───────────────────────────────────────────────────────────────

def slab_tax(taxable: Decimal, slabs) -> Decimal:
    """Tax from the bands alone (no rebate, no cess)."""
    tax = ZERO
    for s in slabs:
        if taxable <= s.lower:
            break
        top = min(taxable, s.upper) if s.upper is not None else taxable
        tax += (top - s.lower) * s.rate
    return tax


def tax_breakdown(annual_pay: Decimal, rules: TaxRules = DEFAULT_RULES) -> dict:
    """Every step of the annual tax, so it can be shown to a person (and checked line by line)."""
    annual_pay = Decimal(str(annual_pay))
    taxable = max(ZERO, annual_pay - rules.standard_deduction)
    raw = slab_tax(taxable, rules.slabs)
    if taxable <= ZERO or taxable <= rules.rebate_threshold:
        after_relief, relief, rebate_note = ZERO, raw, "rebate: taxable income within threshold, tax is 0"
    else:
        cap = taxable - rules.rebate_threshold
        after_relief = min(raw, cap)
        relief = raw - after_relief
        rebate_note = "marginal relief applied" if relief > 0 else "no relief"
    cess = after_relief * rules.cess_rate
    annual = _round2(after_relief + cess) if after_relief > 0 else ZERO
    return {
        "annual_pay": annual_pay,
        "standard_deduction": rules.standard_deduction,
        "taxable_income": taxable,
        "slab_tax": _round2(raw),
        "rebate_or_relief": _round2(relief),
        "rebate_note": rebate_note,
        "tax_after_relief": _round2(after_relief),
        "cess": _round2(cess),
        "annual_tax": annual,
        "monthly_tax": _round2(annual / 12),
    }


def annual_tax(annual_pay: Decimal, rules: TaxRules = DEFAULT_RULES, exact: bool = False) -> Decimal:
    """Annual tax rounded to paise. With exact=True the unrounded figure is returned (used before dividing by 12)."""
    if not exact:
        return tax_breakdown(annual_pay, rules)["annual_tax"]
    b = tax_breakdown(annual_pay, rules)
    if b["tax_after_relief"] <= 0:
        return ZERO
    raw = slab_tax(b["taxable_income"], rules.slabs)
    after = min(raw, b["taxable_income"] - rules.rebate_threshold) if b["taxable_income"] > rules.rebate_threshold else ZERO
    return after * (1 + rules.cess_rate)


# ── Loading rules from the tables ────────────────────────────────────────────

def _latest(rows, key_fn):
    """Keep, per key, the row with the latest effective_from (rows are already filtered to <= the date)."""
    best = {}
    for r in rows:
        k = key_fn(r)
        if k not in best or r.effective_from > best[k].effective_from:
            best[k] = r
    return best


def load_rules(db: Session, on_date: date, regime: str = "NEW", *, allow_defaults: bool = True) -> TaxRules:
    """Rules in force on `on_date`. Cached per session and date (a rule change clears the cache)."""
    cache = db.info.setdefault("tax_rules_cache", {})
    key = (on_date, regime)
    if key in cache:
        cached = cache[key]
        if not allow_defaults and cached.source != "database":
            raise RuntimeError("Tax rule tables (tax_slabs, tax_parameters, statutory_rates) are empty.")
        return cached

    d = DEFAULT_RULES
    slab_rows = db.scalars(
        select(TaxSlab).where(TaxSlab.regime == regime, TaxSlab.effective_from <= on_date)
    ).all()
    param_rows = _latest(
        db.scalars(select(TaxParameter).where(TaxParameter.effective_from <= on_date)).all(),
        lambda r: r.parameter,
    )
    stat_rows = _latest(
        db.scalars(select(StatutoryRate).where(StatutoryRate.effective_from <= on_date)).all(),
        lambda r: r.parameter,
    )

    has_db_rules = bool(slab_rows and param_rows and stat_rows)
    if not allow_defaults and not has_db_rules:
        raise RuntimeError("Tax rule tables (tax_slabs, tax_parameters, statutory_rates) are empty.")

    if slab_rows:
        newest = max(r.effective_from for r in slab_rows)
        slabs = tuple(
            Slab(Decimal(r.income_from),
                 Decimal(r.income_to) if r.income_to is not None else None,
                 Decimal(r.rate_percent) / HUNDRED)
            for r in sorted((r for r in slab_rows if r.effective_from == newest), key=lambda r: r.income_from)
        )
    else:
        slabs = d.slabs

    def p(name, default):
        return Decimal(param_rows[name].value) if name in param_rows else default

    def s(name, default, percent=False):
        if name not in stat_rows:
            return default
        v = Decimal(stat_rows[name].value)
        return v / HUNDRED if percent else v

    rules = TaxRules(
        slabs=slabs,
        standard_deduction=p("standard_deduction", d.standard_deduction),
        rebate_threshold=p("rebate_threshold_taxable", d.rebate_threshold),
        cess_rate=p("health_education_cess_percent", d.cess_rate * HUNDRED) / HUNDRED,
        pf_employee_rate=s("PF_EMPLOYEE_RATE", d.pf_employee_rate, True),
        pf_employer_rate=s("PF_EMPLOYER_RATE", d.pf_employer_rate, True),
        pf_wage_ceiling=s("PF_WAGE_CEILING", d.pf_wage_ceiling),
        esi_employee_rate=s("ESI_EMPLOYEE_RATE", d.esi_employee_rate, True),
        esi_employer_rate=s("ESI_EMPLOYER_RATE", d.esi_employer_rate, True),
        esi_wage_limit=s("ESI_WAGE_LIMIT", d.esi_wage_limit),
        pt_amount=s("PT_MONTHLY", d.pt_amount),
        pt_threshold=s("PT_GROSS_THRESHOLD", d.pt_threshold),
        ot_multiplier=s("OT_MULTIPLIER", d.ot_multiplier),
        ot_monthly_cap_hours=s("OT_MONTHLY_CAP_HOURS", d.ot_monthly_cap_hours),
        working_hours=s("WORKING_HOURS_PER_MONTH", d.working_hours),
        source="database" if (slab_rows or param_rows or stat_rows) else "defaults",
    )
    cache[key] = rules
    return rules


def clear_rules_cache(db: Session) -> None:
    db.info.pop("tax_rules_cache", None)
