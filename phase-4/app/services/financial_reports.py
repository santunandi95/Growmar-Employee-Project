"""The three core financial reports (Task 15): trial balance, profit and loss, balance sheet.

Plain words
* Only DETAIL accounts (is_group = 'N') hold journal lines. Group accounts (1000 Assets, 4000 Income ...) are
  headings: their figure is the sum of the detail accounts below them. Totals are always built from detail
  accounts, so nothing is counted twice.
* Debit-positive amount of an account = debits - credits. Assets and expenses normally sit on the debit side,
  liabilities, equity and income on the credit side. A contra account (1590 Accumulated Depreciation: an asset
  with a CREDIT normal balance) simply carries a negative debit-positive amount and so reduces total assets.
* No year-end closing entries exist, so current profit = all income - all expenses up to the report date.
  The accounting equation therefore reads:  Assets = Liabilities + Equity + current profit.

The maths lives in pure functions (`trial_balance_report`, `profit_and_loss_report`, `balance_sheet_report`)
that take plain data, so they can be tested without a database. `load_*` helpers feed them from PostgreSQL.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
import json
import threading
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ledger import Account, JournalEntry, JournalLine

ZERO = Decimal("0.00")
_REPORT_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SEC = 60


def clear_report_cache() -> None:
    """Invalidate in-memory and Redis financial report caches (called after ledger postings/reversals)."""
    with _CACHE_LOCK:
        _REPORT_CACHE.clear()
    try:
        from app.services.job_service import get_redis_client
        r = get_redis_client()
        if r is not None:
            keys = r.keys("ledgerforge:report_cache:*")
            if keys:
                r.delete(*keys)
    except Exception:
        pass


def _get_cached_report(cache_key: str) -> dict | None:
    try:
        from app.services.job_service import get_redis_client
        r = get_redis_client()
        if r is not None:
            raw = r.get(f"ledgerforge:report_cache:{cache_key}")
            if raw:
                data = json.loads(raw)
                data["cached"] = True
                return data
    except Exception:
        pass
    now = time.time()
    with _CACHE_LOCK:
        hit = _REPORT_CACHE.get(cache_key)
        if hit and hit[0] > now:
            data = dict(hit[1])
            data["cached"] = True
            return data
    return None


def _set_cached_report(cache_key: str, payload: dict) -> dict:
    clean = dict(payload)
    clean["cached"] = False
    with _CACHE_LOCK:
        _REPORT_CACHE[cache_key] = (time.time() + _CACHE_TTL_SEC, dict(clean))
    try:
        from app.services.job_service import get_redis_client
        r = get_redis_client()
        if r is not None:
            r.set(f"ledgerforge:report_cache:{cache_key}", json.dumps(clean), ex=_CACHE_TTL_SEC)
    except Exception:
        pass
    return clean


def money(v) -> Decimal:
    if v is None or v == "":
        return ZERO
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Acct:
    code: str
    name: str
    type: str  # ASSET / LIABILITY / EQUITY / INCOME / EXPENSE
    normal: str  # DEBIT / CREDIT
    parent: str | None
    is_group: bool


# {account_code: (total_debit, total_credit)}
Sums = dict[str, tuple[Decimal, Decimal]]


def _net(sums: Sums, code: str) -> Decimal:
    d, c = sums.get(code, (ZERO, ZERO))
    return money(d) - money(c)  # debit-positive


def _natural(acct: Acct, debit_positive: Decimal) -> Decimal:
    return debit_positive if acct.normal == "DEBIT" else -debit_positive


def _rollup(accounts: list[Acct], amounts: dict[str, Decimal]) -> dict[str, Decimal]:
    """Group account total = sum of its direct detail children and sub-groups (never double counted)."""
    children = defaultdict(list)
    for a in accounts:
        if a.parent:
            children[a.parent].append(a.code)
    by_code = {a.code: a for a in accounts}
    memo: dict[str, Decimal] = {}

    def total(code: str) -> Decimal:
        if code in memo:
            return memo[code]
        a = by_code[code]
        if not a.is_group:
            memo[code] = amounts.get(code, ZERO)
        else:
            memo[code] = sum((total(c) for c in children[code]), ZERO)
        return memo[code]

    return {a.code: total(a.code) for a in accounts}


def _group_postings(accounts: list[Acct], sums: Sums) -> list[str]:
    groups = {a.code for a in accounts if a.is_group}
    return sorted(c for c in sums if c in groups and (money(sums[c][0]) or money(sums[c][1])))


# ── Trial balance ────────────────────────────────────────────────────────────

def trial_balance_report(accounts: list[Acct], opening: Sums, period: Sums,
                         date_from: date | None, date_to: date | None) -> dict:
    """Per detail account: opening, period movement, closing. Debits must equal credits in every column."""
    rows = []
    for a in sorted((a for a in accounts if not a.is_group), key=lambda a: a.code):
        od, oc = (money(x) for x in opening.get(a.code, (ZERO, ZERO)))
        pd_, pc = (money(x) for x in period.get(a.code, (ZERO, ZERO)))
        if not (od or oc or pd_ or pc):
            continue
        closing = (od - oc) + (pd_ - pc)  # debit-positive
        rows.append({
            "account_code": a.code, "account_name": a.name, "account_type": a.type,
            "opening_debit": od - oc if od - oc > 0 else ZERO, "opening_credit": oc - od if oc - od > 0 else ZERO,
            "period_debit": pd_, "period_credit": pc,
            "closing_debit": closing if closing > 0 else ZERO, "closing_credit": -closing if closing < 0 else ZERO,
        })
    cols = ("opening_debit", "opening_credit", "period_debit", "period_credit", "closing_debit", "closing_credit")
    totals = {c: sum((r[c] for r in rows), ZERO) for c in cols}
    mismatches = [name for name, (x, y) in {
        "opening": ("opening_debit", "opening_credit"), "period": ("period_debit", "period_credit"),
        "closing": ("closing_debit", "closing_credit")}.items() if totals[x] != totals[y]]
    return {
        "from": date_from.isoformat() if date_from else None, "to": date_to.isoformat() if date_to else None,
        "rows": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows],
        "totals": {k: str(v) for k, v in totals.items()},
        "mismatches": mismatches, "balanced": not mismatches,
        "postings_to_group_accounts": _group_postings(accounts, {**period, **opening}),
    }


# ── Profit and loss ──────────────────────────────────────────────────────────

def _section(accounts: list[Acct], sums: Sums, acct_type: str, root_hint: str) -> dict:
    ordered = sorted(accounts, key=lambda a: a.code)
    amounts = {a.code: _natural(a, _net(sums, a.code)) for a in ordered if not a.is_group and a.type == acct_type}
    typed = [a for a in ordered if a.type == acct_type]
    rolled = _rollup(typed, amounts)
    lines = [{"account_code": a.code, "account_name": a.name, "is_group": a.is_group, "amount": str(rolled[a.code])}
             for a in typed]
    total = sum((v for k, v in amounts.items()), ZERO)  # detail accounts only
    return {"lines": lines, "total": total}


def profit_and_loss_report(accounts: list[Acct], period: Sums, date_from: date | None, date_to: date | None) -> dict:
    inc = _section(accounts, period, "INCOME", "4000")
    exp = _section(accounts, period, "EXPENSE", "5000")
    profit = inc["total"] - exp["total"]
    return {
        "from": date_from.isoformat() if date_from else None, "to": date_to.isoformat() if date_to else None,
        "revenue": {"lines": inc["lines"], "total": str(inc["total"])},
        "expenses": {"lines": exp["lines"], "total": str(exp["total"])},
        "net_profit": str(profit),
        "margin_percent": str((profit / inc["total"] * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if inc["total"] else None,
    }


# ── Balance sheet ────────────────────────────────────────────────────────────

def balance_sheet_report(accounts: list[Acct], cumulative: Sums, as_of: date | None) -> dict:
    ordered = sorted(accounts, key=lambda a: a.code)

    def section(acct_type: str, sign: int) -> dict:
        typed = [a for a in ordered if a.type == acct_type]
        # signed = contribution to the section total (assets: debit-positive; liabilities/equity: credit-positive)
        signed = {a.code: sign * _net(cumulative, a.code) for a in typed if not a.is_group}
        rolled = _rollup(typed, signed)
        lines = []
        for a in typed:
            lines.append({"account_code": a.code, "account_name": a.name, "is_group": a.is_group,
                          "amount": str(rolled[a.code]), "contra": (not a.is_group and a.normal != typed_normal[acct_type])})
        return {"lines": lines, "total": sum(signed.values(), ZERO)}

    typed_normal = {"ASSET": "DEBIT", "LIABILITY": "CREDIT", "EQUITY": "CREDIT"}
    assets, liabilities, equity = section("ASSET", 1), section("LIABILITY", -1), section("EQUITY", -1)

    income = sum((-_net(cumulative, a.code) for a in ordered if not a.is_group and a.type == "INCOME"), ZERO)
    expense = sum((_net(cumulative, a.code) for a in ordered if not a.is_group and a.type == "EXPENSE"), ZERO)
    profit = income - expense
    right = liabilities["total"] + equity["total"] + profit
    diff = assets["total"] - right
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "assets": {"lines": assets["lines"], "total": str(assets["total"])},
        "liabilities": {"lines": liabilities["lines"], "total": str(liabilities["total"])},
        "equity": {"lines": equity["lines"], "total": str(equity["total"]),
                   "current_profit": str(profit), "total_with_profit": str(equity["total"] + profit)},
        "liabilities_plus_equity_plus_profit": str(right),
        "difference": str(diff), "balanced": diff == ZERO,
    }


# ── Database feeders ─────────────────────────────────────────────────────────

def load_accounts(db: Session) -> list[Acct]:
    return [Acct(a.account_code, a.account_name, a.account_type, a.normal_balance, a.parent_code, a.is_group == "Y")
            for a in db.scalars(select(Account).order_by(Account.account_code))]


def load_sums(db: Session, date_from: date | None = None, date_to: date | None = None,
              before: date | None = None) -> Sums:
    """Debit/credit totals per account. `before` = strictly before that date (opening balances)."""
    q = (select(JournalLine.account_code, func.coalesce(func.sum(JournalLine.debit), 0),
                func.coalesce(func.sum(JournalLine.credit), 0))
         .join(JournalEntry, JournalEntry.entry_id == JournalLine.entry_id)
         .group_by(JournalLine.account_code))
    if date_from:
        q = q.where(JournalEntry.entry_date >= date_from)
    if date_to:
        q = q.where(JournalEntry.entry_date <= date_to)
    if before:
        q = q.where(JournalEntry.entry_date < before)
    return {c: (money(d), money(cr)) for c, d, cr in db.execute(q)}


def trial_balance(db: Session, date_from: date | None, date_to: date | None, use_cache: bool = True) -> dict:
    key = f"tb:{date_from}:{date_to}"
    if use_cache:
        cached = _get_cached_report(key)
        if cached is not None:
            return cached
    accounts = load_accounts(db)
    opening = load_sums(db, before=date_from) if date_from else {}
    period = load_sums(db, date_from, date_to)
    res = trial_balance_report(accounts, opening, period, date_from, date_to)
    return _set_cached_report(key, res) if use_cache else res


def profit_and_loss(db: Session, date_from: date | None, date_to: date | None, use_cache: bool = True) -> dict:
    key = f"pnl:{date_from}:{date_to}"
    if use_cache:
        cached = _get_cached_report(key)
        if cached is not None:
            return cached
    res = profit_and_loss_report(load_accounts(db), load_sums(db, date_from, date_to), date_from, date_to)
    return _set_cached_report(key, res) if use_cache else res


def balance_sheet(db: Session, as_of: date | None, use_cache: bool = True) -> dict:
    key = f"bs:{as_of}"
    if use_cache:
        cached = _get_cached_report(key)
        if cached is not None:
            return cached
    res = balance_sheet_report(load_accounts(db), load_sums(db, date_to=as_of), as_of)
    return _set_cached_report(key, res) if use_cache else res
