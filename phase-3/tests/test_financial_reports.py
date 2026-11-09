"""Tests for Task 15: trial balance, profit and loss, balance sheet (one pure test and one endpoint test each)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.core.security import hash_password
from app.models.hr import User
from app.services import financial_reports as fr
from app.services.ledger_service import create_journal_entry

D = Decimal
A = fr.Acct

COA = [
    A("1000", "Assets", "ASSET", "DEBIT", None, True),
    A("1001", "Bank", "ASSET", "DEBIT", "1000", False),
    A("1590", "Accumulated Depreciation", "ASSET", "CREDIT", "1000", False),  # contra asset
    A("2000", "Liabilities", "LIABILITY", "CREDIT", None, True),
    A("2001", "Accounts Payable", "LIABILITY", "CREDIT", "2000", False),
    A("3000", "Equity", "EQUITY", "CREDIT", None, True),
    A("3001", "Share Capital", "EQUITY", "CREDIT", "3000", False),
    A("4000", "Income", "INCOME", "CREDIT", None, True),
    A("4001", "Services", "INCOME", "CREDIT", "4000", False),
    A("4002", "Subscriptions", "INCOME", "CREDIT", "4000", False),
    A("5000", "Expenses", "EXPENSE", "DEBIT", None, True),
    A("5001", "Salaries", "EXPENSE", "DEBIT", "5000", False),
    A("5201", "Depreciation", "EXPENSE", "DEBIT", "5000", False),
]
# debit, credit totals: capital 100,000; sales 50,000 + 30,000 on credit... (all in cash for simplicity)
SUMS = {
    "1001": (D("180000"), D("35000")),   # +100k capital, +50k, +30k sales received, -20k salary, -15k bills paid
    "1590": (D("0"), D("5000")),         # depreciation 5,000 (contra asset)
    "2001": (D("15000"), D("15000")),    # a bill raised and paid
    "3001": (D("0"), D("100000")),
    "4001": (D("0"), D("50000")),
    "4002": (D("0"), D("30000")),
    "5001": (D("35000"), D("0")),        # 20k salary + 15k bill
    "5201": (D("5000"), D("0")),
}


def test_trial_balance_pure_balances_and_flags_a_mismatch():
    rep = fr.trial_balance_report(COA, {}, SUMS, None, None)
    assert rep["balanced"] is True and rep["mismatches"] == []
    assert rep["totals"]["period_debit"] == rep["totals"]["period_credit"] == "235000.00"
    assert {r["account_code"] for r in rep["rows"]} == set(SUMS)  # group accounts never listed
    bad = dict(SUMS, **{"4001": (D("0"), D("49999"))})
    broken = fr.trial_balance_report(COA, {}, bad, None, None)
    assert broken["balanced"] is False and "period" in broken["mismatches"]


def test_profit_and_loss_pure_never_counts_group_accounts_twice():
    rep = fr.profit_and_loss_report(COA, SUMS, None, None)
    assert rep["revenue"]["total"] == "80000.00"  # 50,000 + 30,000, not doubled by group 4000
    assert rep["expenses"]["total"] == "40000.00"
    assert rep["net_profit"] == "40000.00" and rep["margin_percent"] == "50.00"
    group = next(l for l in rep["revenue"]["lines"] if l["account_code"] == "4000")
    assert group["is_group"] is True and group["amount"] == "80000.00"  # heading shows the roll-up


def test_balance_sheet_pure_balances_with_contra_account_and_current_profit():
    rep = fr.balance_sheet_report(COA, SUMS, None)
    assert rep["assets"]["total"] == "140000.00"  # bank 145,000 less accumulated depreciation 5,000
    assert rep["liabilities"]["total"] == "0.00" and rep["equity"]["total"] == "100000.00"
    assert rep["equity"]["current_profit"] == "40000.00"
    assert rep["balanced"] is True and rep["difference"] == "0.00"
    contra = next(l for l in rep["assets"]["lines"] if l["account_code"] == "1590")
    assert contra["contra"] is True and contra["amount"] == "-5000.00"


# ── Endpoints on a real (test) ledger ────────────────────────────────────────

@pytest.fixture
def books(org, accounts, db):
    db.add(User(user_id="U-0001", employee_id="EMP-0001", username="admin@t.example", role="ADMIN",
                password_hash=hash_password("Zenith#EMP-0001"), is_active=True, mfa_enabled=False))
    db.add(User(user_id="U-0003", employee_id="EMP-0003", username="emp@t.example", role="EMPLOYEE",
                password_hash=hash_password("Zenith#EMP-0003"), is_active=True, mfa_enabled=False))
    L = lambda code, dr="0", cr="0": {"account_code": code, "debit": dr, "credit": cr}
    create_journal_entry(db, entry_date=date(2026, 4, 1), description="Share capital",
                         lines=[L("1001", dr="100000"), L("3000", cr="100000")])
    create_journal_entry(db, entry_date=date(2026, 5, 10), description="Sale on credit",
                         lines=[L("1100", dr="50000"), L("4001", cr="50000")])
    create_journal_entry(db, entry_date=date(2026, 6, 5), description="Rent paid",
                         lines=[L("5101", dr="20000"), L("1001", cr="20000")])
    db.commit()


def _admin(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin@t.example", "password": "Zenith#EMP-0001"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_trial_balance_endpoint_date_range(client, books):
    h = _admin(client)
    full = client.get("/api/v1/ledger/reports/trial-balance", headers=h).json()
    assert full["balanced"] is True and full["totals"]["period_debit"] == "170000.00"
    may = client.get("/api/v1/ledger/reports/trial-balance?from=2026-05-01&to=2026-05-31", headers=h).json()
    assert may["totals"]["period_debit"] == "50000.00" and may["balanced"] is True
    assert may["totals"]["opening_debit"] == may["totals"]["opening_credit"] == "100000.00"  # capital brought forward
    assert may["totals"]["closing_debit"] == may["totals"]["closing_credit"] == "150000.00"
    assert client.get("/api/v1/ledger/reports/trial-balance?from=2026-06-01&to=2026-05-01", headers=h).status_code == 422
    assert client.get("/api/v1/ledger/reports/trial-balance").status_code == 401


def test_profit_and_loss_endpoint(client, books):
    h = _admin(client)
    rep = client.get("/api/v1/ledger/reports/profit-and-loss?from=2026-04-01&to=2026-06-30", headers=h).json()
    assert rep["revenue"]["total"] == "50000.00" and rep["expenses"]["total"] == "20000.00"
    assert rep["net_profit"] == "30000.00"
    q1 = client.get("/api/v1/ledger/reports/profit-and-loss?from=2026-06-01&to=2026-06-30", headers=h).json()
    assert q1["net_profit"] == "-20000.00"


def test_balance_sheet_endpoint_balances_and_is_admin_only(client, books):
    h = _admin(client)
    rep = client.get("/api/v1/ledger/reports/balance-sheet?as_of=2026-06-30", headers=h).json()
    assert rep["assets"]["total"] == "130000.00"  # bank 80,000 + receivable 50,000
    assert rep["equity"]["total"] == "100000.00" and rep["equity"]["current_profit"] == "30000.00"
    assert rep["balanced"] is True
    early = client.get("/api/v1/ledger/reports/balance-sheet?as_of=2026-04-30", headers=h).json()
    assert early["assets"]["total"] == "100000.00" and early["equity"]["current_profit"] == "0.00"
    emp = client.post("/api/v1/auth/login", json={"username": "emp@t.example", "password": "Zenith#EMP-0003"}).json()
    assert client.get("/api/v1/ledger/reports/balance-sheet",
                      headers={"Authorization": f"Bearer {emp['access_token']}"}).status_code == 403
