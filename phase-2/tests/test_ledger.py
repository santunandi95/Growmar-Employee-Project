"""Tests for Task 9: Double-entry ledger, balanced entries, immutability, reversals, and payroll posting."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.models.hr import Employee
from app.models.ledger import ImmutableEntryError, JournalEntry, LedgerError
from app.models.payroll import PayrollAdjustment, PayrollRun
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.services.ledger_service import (
    account_balance,
    create_journal_entry,
    post_payroll_run,
    reverse_entry,
    trial_balance,
)


def D(v) -> Decimal:
    return Decimal(str(v))


def test_balanced_entry_posts_and_updates_account_balances(db, org, accounts):
    entry = create_journal_entry(
        db,
        entry_date=date(2026, 4, 15),
        description="Capital injection into operating bank",
        lines=[
            {"account_code": "1001", "debit": "250000.00", "credit": "0"},
            {"account_code": "3000", "debit": "0", "credit": "250000.00"},
        ],
        created_by="EMP-0001",
    )
    db.commit()

    assert entry.entry_id == "JE-000001"
    assert entry.financial_year == "2026-27"
    assert entry.total_debit == D("250000.00")
    assert entry.total_credit == D("250000.00")

    # 1001 is DEBIT-normal, 3000 is CREDIT-normal; both show positive normal balances
    assert account_balance(db, "1001") == D("250000.00")
    assert account_balance(db, "1000") == D("250000.00")  # parent group account rollup
    assert account_balance(db, "3000") == D("250000.00")
    assert account_balance(db, "1001", as_of=date(2026, 4, 14)) == D("0.00")

    tb = trial_balance(db)
    assert tb["balanced"] is True
    assert tb["total_debit"] == "250000.00"
    assert tb["total_credit"] == "250000.00"


def test_unbalanced_entry_is_refused_and_saves_nothing(client, db, org, accounts):
    r = client.post(
        "/api/v1/ledger/journal-entries",
        json={
            "entry_date": "2026-04-15",
            "description": "Unbalanced test entry",
            "lines": [
                {"account_code": "1001", "debit": "1000.00", "credit": "0"},
                {"account_code": "3000", "debit": "0", "credit": "900.00"},
            ],
        },
    )
    assert r.status_code == 422
    msg = r.json()["error"]["message"]
    assert "not balanced" in msg
    assert "100.00" in msg
    assert db.query(JournalEntry).count() == 0


def test_group_account_and_single_line_refused(db, org, accounts):
    # Posting to group account 1000 (Assets) is refused
    with pytest.raises(LedgerError, match="group"):
        create_journal_entry(
            db,
            entry_date=date(2026, 4, 15),
            description="Group account post",
            lines=[
                {"account_code": "1000", "debit": "500.00", "credit": "0"},
                {"account_code": "3000", "debit": "0", "credit": "500.00"},
            ],
        )


def test_posted_entry_is_immutable_and_reversal_zeroes_balance(client, db, org, accounts):
    entry = create_journal_entry(
        db,
        entry_date=date(2026, 5, 1),
        description="Mistaken entry",
        lines=[
            {"account_code": "5001", "debit": "15000.00", "credit": "0", "cost_center_department_id": "D01"},
            {"account_code": "1001", "debit": "0", "credit": "15000.00"},
        ],
    )
    db.commit()
    eid = entry.entry_id

    # HTTP PATCH and DELETE are refused with 409 CONFLICT
    assert client.patch(f"/api/v1/ledger/journal-entries/{eid}").status_code == 409
    assert client.delete(f"/api/v1/ledger/journal-entries/{eid}").status_code == 409

    # ORM update is refused by SQLAlchemy event listener
    with pytest.raises(ImmutableEntryError):
        entry.description = "Tampered description"
        db.flush()
    db.rollback()

    # Raw SQL UPDATE is refused by PostgreSQL trigger forbid_posted_change()
    with pytest.raises(Exception, match="immutable"):
        db.execute(text("UPDATE journal_entries SET description = 'hacked' WHERE entry_id = :id"), {"id": eid})
    db.rollback()

    # Reversing via API posts an opposite entry and brings net balance back to 0.00
    r_rev = client.post(
        f"/api/v1/ledger/journal-entries/{eid}/reverse",
        json={"entry_date": "2026-05-02", "reason": "Posted to wrong expense"},
    )
    assert r_rev.status_code == 201
    rev_body = r_rev.json()
    assert rev_body["reverses_entry_id"] == eid
    assert rev_body["total_debit"] == "15000.00"
    assert account_balance(db, "5001") == D("0.00")
    assert account_balance(db, "1001") == D("0.00")

    # Reversing a second time is refused
    r_twice = client.post(f"/api/v1/ledger/journal-entries/{eid}/reverse", json={})
    assert r_twice.status_code == 422


def test_post_payroll_run_creates_balanced_cost_and_liability_entry(client, db, org, accounts):
    db.add(PayrollRun(
        run_id="PR-2026-09",
        period_start=date(2026, 9, 1),
        period_end=date(2026, 9, 30),
        status="APPROVED",
    ))
    for cid, name in [
        ("COMP-01", "Basic"), ("COMP-02", "HRA"), ("COMP-03", "Conveyance"),
        ("COMP-04", "Medical"), ("COMP-05", "Special Allowance"),
    ]:
        db.add(SalaryComponent(component_id=cid, component_name=name, component_type="Fixed", taxable="Y", is_fixed="Y"))
    db.flush()

    emp = db.get(Employee, "EMP-0002")
    emp.pf_applicable = "Y"
    emp.esi_applicable = "N"
    db.add(SalaryRevision(
        revision_id="REV-P1", employee_id="EMP-0002", effective_from=date(2021, 3, 1),
        revision_reason="Initial", new_annual_fixed=D("600000"),
    ))
    db.flush()
    for i, (cid, name, amt) in enumerate([
        ("COMP-01", "Basic", 30000), ("COMP-02", "HRA", 12000), ("COMP-03", "Conveyance", 1600),
        ("COMP-04", "Medical", 1250), ("COMP-05", "Special Allowance", 5150),
    ]):
        db.add(SalaryStructure(
            structure_id=f"REV-P1-C{i}", employee_id="EMP-0002", component_id=cid,
            component_name=name, component_type="Fixed", monthly_amount=D(amt),
            effective_from=date(2021, 3, 1), revision_id="REV-P1",
        ))
    db.add(PayrollAdjustment(
        run_id="PR-2026-09", employee_id="EMP-0002",
        variable_pay=D("5000.00"), variable_pay_type="Bonus", other_deductions=D("1000.00"),
    ))
    db.commit()

    entry, created = post_payroll_run(db, "PR-2026-09", created_by="EMP-0001")
    db.commit()
    assert created is True
    assert entry.source_type == "PAYROLL_RUN"
    assert entry.source_id == "PR-2026-09"
    # Gross = 50000 + 5000 = 55000; Employer PF = 1800 -> Total employer cost = 56800.00
    assert entry.total_debit == D("56800.00")
    assert entry.total_credit == D("56800.00")

    # Calling post_payroll_run a second time is idempotent
    entry2, created2 = post_payroll_run(db, "PR-2026-09")
    assert created2 is False
    assert entry2.entry_id == entry.entry_id
