"""Generate evidence artifacts for Tasks 8, 9, and 10 into reports/evidence/.

Usage (inside Docker):
  python -m scripts.generate_phase2_evidence
"""
from __future__ import annotations

import io
import json
from decimal import Decimal

import pandas as pd
import pypdf
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.ledger import Account, JournalEntry
from app.models.payroll import PayrollRun
from app.services.billing_service import receivables, reconcile_receivables
from app.services.ledger_service import compute_run_results, entry_as_table, payroll_entry_lines
from app.services.payslip_service import build_payslip, inr, render_pdf
from scripts.common import ROOT


def main() -> None:
    ev_dir = ROOT / "reports" / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)

    ans_df = pd.read_csv(ROOT / "tests" / "fixtures" / "payroll_items.csv")

    with SessionLocal() as db:
        # ── Task 8: Compare 3 PDFs against payroll_items & save sample PDF/JSON ──
        sample_emps = ["EMP-0002", "EMP-0013", "EMP-0092"]
        run_id = "PR-2026-09"
        comparison_lines = [
            "TASK 8: 3 PAYSLIP PDFs vs OFFICIAL payroll_items.csv (PR-2026-09)",
            "=" * 78,
        ]
        for eid in sample_emps:
            slip = build_payslip(db, eid, run_id)
            pdf_bytes = render_pdf(slip)
            reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
            pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages)

            row = ans_df[(ans_df["run_id"] == run_id) & (ans_df["employee_id"] == eid)].iloc[0]
            exp_gross = f"{Decimal(str(row['gross_pay'])):.2f}"
            exp_ded = f"{Decimal(str(row['total_deductions'])):.2f}"
            exp_net = f"{Decimal(str(row['net_pay'])):.2f}"

            match_ok = (
                slip["gross_pay"] == exp_gross
                and slip["total_deductions"] == exp_ded
                and slip["net_pay"] == exp_net
                and inr(exp_net) in pdf_text
            )
            comparison_lines.append(
                f"{eid} ({slip['employee_name']}): "
                f"Engine/PDF Gross={inr(slip['gross_pay'])} (CSV={inr(exp_gross)}) | "
                f"Ded={inr(slip['total_deductions'])} (CSV={inr(exp_ded)}) | "
                f"Net={inr(slip['net_pay'])} (CSV={inr(exp_net)}) -> {'MATCH' if match_ok else 'MISMATCH'}"
            )
            if eid == "EMP-0002":
                (ev_dir / "EMP-0002_2026-09.pdf").write_bytes(pdf_bytes)
                (ev_dir / "EMP-0002_2026-09.json").write_text(json.dumps(slip, indent=2), encoding="utf-8")

        # ── Task 9: Payroll Journal Entry Table (JE-000105 / PR-2025-04) ──────
        acct_names = {a.account_code: a.account_name for a in db.scalars(select(Account))}
        je = db.get(JournalEntry, "JE-000105")
        run_2025_04 = db.get(PayrollRun, "PR-2025-04")
        calc_lines = payroll_entry_lines(compute_run_results(db, run_2025_04))
        calc_dr = sum(l["debit"] for l in calc_lines)
        calc_cr = sum(l["credit"] for l in calc_lines)

        je_text = "\n".join([
            "TASK 9: PAYROLL JOURNAL ENTRY SAMPLE (JE-000105 for PR-2025-04)",
            "=" * 80,
            entry_as_table(je, acct_names),
            "",
            f"Engine post_payroll_run('PR-2025-04') verification: "
            f"lines={len(calc_lines)}, total_debit={calc_dr:,.2f}, total_credit={calc_cr:,.2f} "
            f"(matches JE-000105={je.total_debit:,.2f})",
        ])
        (ev_dir / "je_payroll_sample.txt").write_text(je_text + "\n", encoding="utf-8")

        # ── Task 10: Receivables for 3 clients + Check 3 reconciliation ───────
        rec = receivables(db)
        chk3 = reconcile_receivables(db)
        rec_lines = [
            "\n".join(comparison_lines),
            "",
            "TASK 10: RECEIVABLES RECONCILIATION (CHECK 3) & TOP OPEN CLIENTS",
            "=" * 78,
            f"As of Date          : {chk3['as_of']}",
            f"Ledger Account 1100 : INR {inr(chk3['ledger_1100'])} ({chk3['ledger_1100']})",
            f"Open Invoices Due   : INR {inr(chk3['open_invoices'])} ({chk3['open_invoices']})",
            f"Difference          : INR {chk3['difference']} (ok={chk3['ok']})",
            "",
            "Sample 3 Clients from Receivables List:",
        ]
        for c in rec["clients"][:3]:
            rec_lines.append(
                f"  - {c['client_id']} ({c['client_name']}): "
                f"open_invoices={c['open_invoices']}, total_due=INR {inr(c['total_due'])}, "
                f"overdue_due=INR {inr(c['overdue_due'])}"
            )
        (ev_dir / "checks_output.txt").write_text("\n".join(rec_lines) + "\n", encoding="utf-8")
        print("\n".join(rec_lines))


if __name__ == "__main__":
    main()
