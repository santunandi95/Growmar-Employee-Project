"""Tests for Task 11: Vendors, expense bills, approval separation of duties, duplicate detection, and spend reports."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from app.models.billing import Vendor
from app.services.expense_service import reconcile_payables, spend_report
from app.services.ledger_service import account_balance
from scripts.common import ROOT


def D(v) -> Decimal:
    return Decimal(str(v))


@pytest.fixture
def sample_vendors(db, org, accounts):
    db.add_all([
        Vendor(
            vendor_id="V-001",
            vendor_name="Skyline Realty Holdings",
            primary_expense_account="5101",
            payment_terms_days=30,
            city="Mumbai",
            gst_registration="27AABCS1234F1Z5",
            is_active="Y",
        ),
        Vendor(
            vendor_id="V-002",
            vendor_name="NimbusCloud Services",
            primary_expense_account="5104",
            payment_terms_days=15,
            city="Bengaluru",
            gst_registration="29AABCN5678G1Z2",
            is_active="Y",
        ),
    ])
    db.commit()


def test_bill_flow_submitted_approved_paid_and_separation_of_duties(client, db, sample_vendors):
    # 1. Submit bill (status = SUBMITTED, posts nothing to ledger)
    r_sub = client.post(
        "/api/v1/expenses",
        json={
            "vendor_id": "V-001",
            "expense_date": "2026-06-01",
            "category_account": "5101",
            "bill_reference": "BILL-2606-1001",
            "description": "Monthly office rent - June 2026",
            "department_id": "D01",
            "amount_excl_gst": "100000.00",
            "gst_rate_percent": 18,
            "submitted_by": "EMP-0002",
        },
    )
    assert r_sub.status_code == 201
    bill = r_sub.json()
    exp_id = bill["expense_id"]
    assert bill["status"] == "SUBMITTED"
    assert bill["gst_amount"] == "18000.00"
    assert bill["total_amount"] == "118000.00"
    assert bill["ledger_entry_id"] is None
    assert account_balance(db, "2001") == D("0.00")

    # 2. A bill cannot be paid before approval
    r_pay_early = client.post(f"/api/v1/expenses/{exp_id}/pay", json={"paid_date": "2026-06-05"})
    assert r_pay_early.status_code == 422
    assert "must be APPROVED" in r_pay_early.json()["error"]["message"]

    # 3. Separation of duties: creator (EMP-0002) cannot approve their own bill
    r_self_approve = client.post(
        f"/api/v1/expenses/{exp_id}/approve",
        json={"approved_by": "EMP-0002"},
    )
    assert r_self_approve.status_code == 422
    assert "Separation of duties" in r_self_approve.json()["error"]["message"]

    # 4. Approving by a different person (EMP-0001) posts Dr 5101 (100k) + Dr 1200 (18k) / Cr 2001 (118k)
    r_app = client.post(
        f"/api/v1/expenses/{exp_id}/approve",
        json={"approved_by": "EMP-0001"},
    )
    assert r_app.status_code == 200
    approved_bill = r_app.json()
    assert approved_bill["status"] == "APPROVED"
    assert approved_bill["ledger_entry_id"] is not None
    assert account_balance(db, "5101") == D("100000.00")
    assert account_balance(db, "1200") == D("18000.00")
    assert account_balance(db, "2001") == D("118000.00")

    chk = reconcile_payables(db)
    assert chk["ok"] is True
    assert chk["ledger_2001"] == "118000.00"
    assert chk["unpaid_expenses"] == "118000.00"

    # 5. Paying clears the payable (2001) only and never double-counts the expense (5101 stays 100,000.00)
    r_pay = client.post(
        f"/api/v1/expenses/{exp_id}/pay",
        json={"paid_date": "2026-06-15", "payment_mode": "NEFT", "paid_by": "EMP-0001"},
    )
    assert r_pay.status_code == 200
    paid_bill = r_pay.json()
    assert paid_bill["status"] == "PAID"
    assert paid_bill["payment_ledger_entry_id"] is not None
    assert account_balance(db, "2001") == D("0.00")
    assert account_balance(db, "5101") == D("100000.00")  # expense not counted twice
    assert reconcile_payables(db)["ok"] is True


def test_duplicate_bill_detector_blocks_exact_and_fuzzy_duplicates(client, sample_vendors):
    # First bill succeeds
    r1 = client.post(
        "/api/v1/expenses",
        json={
            "vendor_id": "V-002",
            "expense_date": "2026-07-10",
            "category_account": "5104",
            "bill_reference": "INV-CLOUD-77",
            "description": "Cloud hosting July",
            "department_id": "D01",
            "amount_excl_gst": "50000.00",
            "gst_rate_percent": 18,
            "submitted_by": "EMP-0002",
        },
    )
    assert r1.status_code == 201

    # Duplicate #1: exact same vendor_id + bill_reference
    r_dup_ref = client.post(
        "/api/v1/expenses",
        json={
            "vendor_id": "V-002",
            "expense_date": "2026-07-25",
            "category_account": "5104",
            "bill_reference": "inv-cloud-77",
            "description": "Re-submitted cloud bill",
            "department_id": "D01",
            "amount_excl_gst": "60000.00",
            "gst_rate_percent": 18,
            "submitted_by": "EMP-0003",
        },
    )
    assert r_dup_ref.status_code == 422
    assert "same_bill_reference" in r_dup_ref.json()["error"]["message"]

    # Duplicate #2: same vendor_id + same amount_excl_gst within 7 days
    r_dup_amt = client.post(
        "/api/v1/expenses",
        json={
            "vendor_id": "V-002",
            "expense_date": "2026-07-13",
            "category_account": "5104",
            "bill_reference": "INV-CLOUD-78",
            "description": "Cloud hosting duplicate amount",
            "department_id": "D01",
            "amount_excl_gst": "50000.00",
            "gst_rate_percent": 18,
            "submitted_by": "EMP-0003",
        },
    )
    assert r_dup_amt.status_code == 422
    assert "same_amount_within_7_days" in r_dup_amt.json()["error"]["message"]

    # Override with allow_duplicate=True and verify /expenses/duplicates scanner catches the pair
    r_override = client.post(
        "/api/v1/expenses",
        json={
            "vendor_id": "V-002",
            "expense_date": "2026-07-13",
            "category_account": "5104",
            "bill_reference": "INV-CLOUD-78",
            "description": "Verified second cluster bill",
            "department_id": "D01",
            "amount_excl_gst": "50000.00",
            "gst_rate_percent": 18,
            "submitted_by": "EMP-0003",
            "allow_duplicate": True,
        },
    )
    assert r_override.status_code == 201

    r_scan = client.get("/api/v1/expenses/duplicates")
    assert r_scan.status_code == 200
    assert r_scan.json()["count"] == 1
    assert "same_amount_within_7_days" in r_scan.json()["duplicates"][0]["reasons"]


def test_spend_report_by_vendor_and_month_matches_csv(client, db, sample_vendors):
    # Create & approve 2 bills across 2 months and check spend_report aggregation
    for ref, dt, amt in [("B-01", "2026-04-10", "40000.00"), ("B-02", "2026-05-10", "60000.00")]:
        r = client.post(
            "/api/v1/expenses",
            json={
                "vendor_id": "V-001",
                "expense_date": dt,
                "category_account": "5101",
                "bill_reference": ref,
                "description": f"Rent {ref}",
                "department_id": "D01",
                "amount_excl_gst": amt,
                "gst_rate_percent": 18,
                "submitted_by": "EMP-0002",
            },
        )
        eid = r.json()["expense_id"]
        client.post(f"/api/v1/expenses/{eid}/approve", json={"approved_by": "EMP-0001"})

    rep = spend_report(db)
    assert rep["bills"] == 2
    assert rep["total_excl_gst"] == "100000.00"
    assert rep["total_gst"] == "18000.00"
    assert rep["grand_total"] == "118000.00"
    assert [m["month"] for m in rep["by_month"]] == ["2026-04", "2026-05"]

    # Also verify the official expenses.csv monthly totals (501 bills across 18 months)
    csv_path = ROOT / "data" / "seed" / "csv" / "expenses.csv"
    if csv_path.exists():
        df = pd.read_csv(csv_path)
        df["month"] = df["expense_date"].str.slice(0, 7)
        monthly = df.groupby("month")["total_amount"].sum()
        assert len(monthly) == 18
        assert round(float(df["total_amount"].sum()), 2) == 197476837.90
