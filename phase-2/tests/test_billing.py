"""Tests for Task 10: Clients, invoices, GST (domestic vs export), payments, cancellations, and Check 3."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.models.billing import Client
from app.services.billing_service import (
    cancel_invoice,
    create_invoice,
    receivables,
    reconcile_receivables,
    record_payment,
    refresh_overdue,
    send_invoice,
)
from app.services.ledger_service import account_balance


def D(v) -> Decimal:
    return Decimal(str(v))


@pytest.fixture
def sample_clients(db, org, accounts):
    db.add_all([
        Client(
            client_id="CL-001", client_name="Bharat FinTech Pvt Ltd",
            client_type="DOMESTIC", gst_registration="29AABCB1234F1Z5",
            state_or_region="Karnataka", country="IN", payment_terms_days=30, is_active="Y",
        ),
        Client(
            client_id="CL-002", client_name="Nordic Cloud AB",
            client_type="EXPORT", gst_registration=None,
            state_or_region="Export", country="SE", payment_terms_days=45, is_active="Y",
        ),
        Client(
            client_id="CL-003", client_name="Deccan Retail Ltd",
            client_type="DOMESTIC", gst_registration="36AABCD5678G1Z2",
            state_or_region="Telangana", country="IN", payment_terms_days=15, is_active="Y",
        ),
    ])
    db.commit()


def test_draft_invoice_domestic_18_gst_and_export_0_gst_post_nothing(db, sample_clients):
    inv_dom = create_invoice(
        db,
        client_id="CL-001",
        invoice_date=date(2026, 6, 1),
        items=[{"description": "Platform engineering", "quantity": 1, "unit_price": "100000.00", "revenue_account": "4001"}],
    )
    inv_exp = create_invoice(
        db,
        client_id="CL-002",
        invoice_date=date(2026, 6, 2),
        items=[{"description": "Cloud DevOps", "quantity": 2, "unit_price": "50000.00", "revenue_account": "4002"}],
    )
    db.commit()

    assert inv_dom.status == "DRAFT"
    assert inv_dom.invoice_number == "INV/2026-27/0001"
    assert inv_dom.subtotal == D("100000.00")
    assert inv_dom.gst_rate_percent == D("18")
    assert inv_dom.gst_amount == D("18000.00")
    assert inv_dom.total_amount == D("118000.00")
    assert inv_dom.ledger_entry_id is None

    assert inv_exp.status == "DRAFT"
    assert inv_exp.invoice_number == "INV/2026-27/0002"
    assert inv_exp.gst_rate_percent == D("0")
    assert inv_exp.gst_amount == D("0.00")
    assert inv_exp.total_amount == D("100000.00")
    assert inv_exp.ledger_entry_id is None

    # DRAFT invoices never post to the ledger
    assert account_balance(db, "1100") == D("0.00")
    chk = reconcile_receivables(db)
    assert chk["ok"] is True
    assert chk["ledger_1100"] == "0.00"


def test_send_partial_pay_full_pay_and_reconcile(client, db, sample_clients):
    # Create & send via API
    r_create = client.post(
        "/api/v1/invoices",
        json={
            "client_id": "CL-001",
            "invoice_date": "2026-06-10",
            "items": [{"description": "Sprint delivery", "quantity": 1, "unit_price": "200000.00", "revenue_account": "4001"}],
        },
    )
    assert r_create.status_code == 201
    inv_id = r_create.json()["invoice_id"]

    r_send = client.post(f"/api/v1/invoices/{inv_id}/send")
    assert r_send.status_code == 200
    sent = r_send.json()
    assert sent["status"] == "SENT"
    assert sent["total_amount"] == "236000.00"  # 200,000 + 18% GST (36,000)
    assert sent["ledger_entry_id"] is not None

    # Ledger check: 1100 Receivable = 236,000, 4001 Revenue = 200,000, 2200 GST Output = 36,000
    assert account_balance(db, "1100") == D("236000.00")
    assert account_balance(db, "4001") == D("200000.00")
    assert account_balance(db, "2200") == D("36000.00")
    assert reconcile_receivables(db)["ok"] is True

    # Partial payment of 100,000
    r_pay1 = client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": "100000.00", "payment_date": "2026-06-20", "payment_mode": "NEFT"},
    )
    assert r_pay1.status_code == 201
    inv_after_p1 = r_pay1.json()["invoice"]
    assert inv_after_p1["status"] == "PARTIALLY_PAID"
    assert inv_after_p1["balance_due"] == "136000.00"
    assert account_balance(db, "1001") == D("100000.00")
    assert account_balance(db, "1100") == D("136000.00")
    assert reconcile_receivables(db)["ok"] is True

    # Overpayment is refused
    r_over = client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": "200000.00", "payment_date": "2026-06-25"},
    )
    assert r_over.status_code == 422

    # Final payment of 136,000 -> PAID
    r_pay2 = client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        json={"amount": "136000.00", "payment_date": "2026-06-25", "payment_mode": "RTGS"},
    )
    assert r_pay2.status_code == 201
    assert r_pay2.json()["invoice"]["status"] == "PAID"
    assert r_pay2.json()["invoice"]["balance_due"] == "0.00"
    assert account_balance(db, "1100") == D("0.00")
    assert reconcile_receivables(db)["ok"] is True


def test_cancel_draft_and_cancel_sent_invoice_posts_reversal(db, sample_clients):
    # 1. Cancel a DRAFT invoice -> no ledger entry
    draft = create_invoice(
        db, client_id="CL-001", invoice_date=date(2026, 7, 1),
        items=[{"description": "Advisory", "quantity": 1, "unit_price": "50000.00", "revenue_account": "4004"}],
    )
    cancel_invoice(db, draft.invoice_id)
    db.commit()
    assert draft.status == "CANCELLED"
    assert draft.ledger_entry_id is None
    assert account_balance(db, "1100") == D("0.00")

    # 2. Cancel a SENT invoice -> posts a reversing entry, brings 1100 back to 0.00
    sent = create_invoice(
        db, client_id="CL-002", invoice_date=date(2026, 7, 5),
        items=[{"description": "Cloud migration", "quantity": 1, "unit_price": "80000.00", "revenue_account": "4002"}],
    )
    send_invoice(db, sent.invoice_id)
    db.commit()
    assert account_balance(db, "1100") == D("80000.00")

    cancel_invoice(db, sent.invoice_id, reason="Duplicate order")
    db.commit()
    assert sent.status == "CANCELLED"
    assert sent.balance_due == D("0.00")
    assert account_balance(db, "1100") == D("0.00")
    assert reconcile_receivables(db)["ok"] is True


def test_receivables_list_for_three_clients_and_overdue_refresh(db, sample_clients):
    # Client 1: 100k + 18% GST = 118,000, partially paid 18,000 -> 100,000 due
    i1 = create_invoice(
        db, client_id="CL-001", invoice_date=date(2026, 5, 1),
        items=[{"description": "Dev", "quantity": 1, "unit_price": "100000.00", "revenue_account": "4001"}],
    )
    send_invoice(db, i1.invoice_id)
    record_payment(db, i1.invoice_id, amount="18000.00", payment_date=date(2026, 5, 10))

    # Client 2 (Export): 250,000 due
    i2 = create_invoice(
        db, client_id="CL-002", invoice_date=date(2026, 5, 15),
        items=[{"description": "SaaS", "quantity": 1, "unit_price": "250000.00", "revenue_account": "4003"}],
    )
    send_invoice(db, i2.invoice_id)

    # Client 3: 50,000 + 18% GST = 59,000 due
    i3 = create_invoice(
        db, client_id="CL-003", invoice_date=date(2026, 8, 1),
        items=[{"description": "Support", "quantity": 1, "unit_price": "50000.00", "revenue_account": "4004"}],
    )
    send_invoice(db, i3.invoice_id)
    db.commit()

    marked = refresh_overdue(db, as_of=date(2026, 9, 30))
    db.commit()
    assert marked == 3

    rec = receivables(db, as_of=date(2026, 9, 30))
    assert rec["total_receivable"] == "409000.00"
    assert [c["client_id"] for c in rec["clients"]] == ["CL-002", "CL-001", "CL-003"]

    chk = reconcile_receivables(db, as_of=date(2026, 9, 30))
    assert chk["ok"] is True
    assert chk["ledger_1100"] == "409000.00"
    assert chk["open_invoices"] == "409000.00"
    assert chk["difference"] == "0.00"
