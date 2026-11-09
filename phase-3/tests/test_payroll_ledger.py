"""Tests for Task 12: Payroll-to-ledger auto-posting, idempotency, mid-run rollback, and run reversal."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.models.hr import Employee
from app.models.ledger import JournalEntry
from app.models.payroll import PayrollAdjustment
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.services.ledger_service import account_balance, reconcile_payroll_ledger


def D(v) -> Decimal:
    return Decimal(str(v))


@pytest.fixture
def payroll_setup(org, accounts, db):
    for cid, name in [
        ("COMP-01", "Basic"),
        ("COMP-02", "HRA"),
        ("COMP-03", "Conveyance"),
        ("COMP-04", "Medical"),
        ("COMP-05", "Special Allowance"),
    ]:
        db.add(SalaryComponent(component_id=cid, component_name=name, component_type="Fixed", taxable="Y", is_fixed="Y"))
    db.flush()

    for emp_id, rev_id, b, h, c, m, s in [
        ("EMP-0001", "REV-01", 60000, 24000, 1600, 1250, 33150),
        ("EMP-0002", "REV-02", 30000, 12000, 1600, 1250, 5150),
        ("EMP-0003", "REV-03", 15000, 6000, 1600, 1250, 1150),
    ]:
        emp = db.get(Employee, emp_id)
        emp.pf_applicable = "Y"
        emp.esi_applicable = "N"
        tot = b + h + c + m + s
        db.add(SalaryRevision(
            revision_id=rev_id, employee_id=emp_id, effective_from=date(2020, 1, 1),
            revision_reason="Initial", new_annual_fixed=D(tot * 12),
        ))
        db.flush()
        for i, (cid, name, amt) in enumerate([
            ("COMP-01", "Basic", b),
            ("COMP-02", "HRA", h),
            ("COMP-03", "Conveyance", c),
            ("COMP-04", "Medical", m),
            ("COMP-05", "Special Allowance", s),
        ]):
            db.add(SalaryStructure(
                structure_id=f"{rev_id}-C{i}", employee_id=emp_id, component_id=cid,
                component_name=name, component_type="Fixed", monthly_amount=D(amt),
                effective_from=date(2020, 1, 1), revision_id=rev_id,
            ))
    db.commit()


def test_payroll_run_flow_idempotent_double_click_and_reconciliation(client, db, payroll_setup):
    # 1. Create & process run for 2026-09
    r_create = client.post("/api/v1/payroll/runs", json={"month": "2026-09"})
    assert r_create.status_code == 200
    run_data = r_create.json()
    assert run_data["run_id"] == "PR-2026-09"
    assert run_data["status"] == "PROCESSED"
    assert run_data["idempotency_key"] == "payroll:2026-09:ZNT"
    assert run_data["employees_paid"] == 3
    assert run_data["created"] is True

    # Calling POST /payroll/runs a second time is idempotent
    r_dup_run = client.post("/api/v1/payroll/runs", json={"month": "2026-09"})
    assert r_dup_run.status_code == 200
    assert r_dup_run.json()["created"] is False

    # 2. Approve run -> auto-posts one balanced journal entry and links journal_entry_id
    r_app1 = client.post("/api/v1/payroll/runs/PR-2026-09/approve", json={"approved_by": "U-0099"})
    assert r_app1.status_code == 200
    app1 = r_app1.json()
    assert app1["status"] == "APPROVED"
    assert app1["post_created"] is True
    je_id = app1["journal_entry_id"]
    assert je_id == "JE-000001"

    # 3. Double-clicking approve does NOT post a second journal entry
    r_app2 = client.post("/api/v1/payroll/runs/PR-2026-09/approve", json={"approved_by": "U-0099"})
    assert r_app2.status_code == 200
    app2 = r_app2.json()
    assert app2["post_created"] is False
    assert app2["journal_entry_id"] == je_id
    assert db.query(JournalEntry).count() == 1

    # 4. Check 2 reconciliation shows 0.00 difference
    rec = reconcile_payroll_ledger(db, month="2026-09")
    assert rec["ok"] is True
    assert rec["max_difference"] == "0.00"
    assert rec["runs"][0]["difference"] == "0.00"


def test_mid_run_ledger_failure_rolls_back_both_run_and_entry(client, db, payroll_setup):
    client.post("/api/v1/payroll/runs", json={"month": "2026-08"})
    r_fail = client.post(
        "/api/v1/payroll/runs/PR-2026-08/approve",
        json={"simulate_failure": True},
    )
    assert r_fail.status_code == 422
    # Neither the journal entry nor the APPROVED status remains in the database
    assert db.query(JournalEntry).count() == 0
    r_get = client.get("/api/v1/payroll/runs/PR-2026-08").json()
    assert r_get["status"] == "PROCESSED"
    assert r_get["journal_entry_id"] is None


def test_reverse_payroll_run_cancels_run_and_reverses_journal_entry(client, db, payroll_setup):
    client.post("/api/v1/payroll/runs", json={"month": "2026-07"})
    client.post("/api/v1/payroll/runs/PR-2026-07/approve", json={"approved_by": "U-0099"})
    assert account_balance(db, "5001") > D("0.00")
    assert account_balance(db, "2100") > D("0.00")

    r_rev = client.post(
        "/api/v1/payroll/runs/PR-2026-07/reverse",
        json={"reversed_by": "U-0099", "reason": "Wrong bonus input"},
    )
    assert r_rev.status_code == 200
    body = r_rev.json()
    assert body["status"] == "REVERSED"
    assert body["reversal_entry_id"] == "JE-000002"
    assert account_balance(db, "5001") == D("0.00")
    assert account_balance(db, "2100") == D("0.00")
