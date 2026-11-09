"""Data-integrity, payroll-answer-key, and accounting reconciliation verifier.

Usage:
  python verify_ledgerforge.py
  python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
  python verify_ledgerforge.py checks --data exports/
  python verify_ledgerforge.py summary --data exports/
  python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
"""
import argparse
from decimal import Decimal
from pathlib import Path
import sys

import pandas as pd
from sqlalchemy import text

from app.core.database import engine
from scripts.common import ROOT, load_sheet

COUNT_TABLES = [
    "departments", "roles", "employees", "users", "employee_assignments",
    "salary_components", "salary_revisions", "salary_structures",
    "holidays", "leave_types", "leave_requests", "leave_balances", "attendance",
    "payroll_runs", "payroll_items",
    "chart_of_accounts", "journal_entries", "journal_lines",
    "clients", "invoices", "invoice_items", "invoice_payments",
    "vendors", "expenses", "tax_slabs", "tax_parameters", "statutory_rates",
]


def scalar(conn, sql: str):
    return conn.scalar(text(sql))


def run() -> list[tuple[str, bool, str]]:
    results = []
    with engine.connect() as c:
        bad = [
            f"{t}: {len(load_sheet(t))}!={scalar(c, f'select count(*) from {t}')}"
            for t in COUNT_TABLES
            if len(load_sheet(t)) != scalar(c, f"select count(*) from {t}")
        ]
        results.append(("COUNTS", not bad, "; ".join(bad) or "all tables match the sheets"))

        n = scalar(c, """select count(*) from employees e
            where manager_id = employee_id
               or (manager_id is not null and not exists (select 1 from employees m where m.employee_id = e.manager_id))""")
        results.append(("ORG LINKS", n == 0, f"{n} broken or self manager links"))

        n = scalar(c, """select (select count(*) from employees where exit_date < hire_date)
            + (select count(*) from employee_assignments where effective_to < effective_from)
            + (select count(*) from salary_structures where effective_to < effective_from - 1)""")
        results.append(("DATES", n == 0, f"{n} rows with end before start"))

        no_pay = scalar(c, """select count(*) from employees e where not exists
            (select 1 from salary_structures s where s.employee_id = e.employee_id)""")
        overlaps = scalar(c, """select count(*) from salary_structures a join salary_structures b
            on a.employee_id = b.employee_id and a.component_id = b.component_id
            and a.structure_id < b.structure_id
            and a.effective_from <= coalesce(b.effective_to, date '9999-12-31')
            and b.effective_from <= coalesce(a.effective_to, date '9999-12-31')""")
        gaps = scalar(c, """select count(*) from (
            select effective_to, lead(effective_from) over (partition by employee_id, component_id
                                                              order by effective_from, structure_id) as next_from
            from salary_structures) t
            where effective_to is not null and next_from is not null and next_from <> effective_to + 1""")
        results.append(("PAY", no_pay == 0 and overlaps == 0 and gaps == 0,
                        f"{no_pay} employees without pay, {overlaps} overlaps, {gaps} gaps"))

        neg = scalar(c, "select count(*) from salary_structures where monthly_amount < 0")
        pct = scalar(c, """select count(*) from salary_revisions where previous_annual_fixed > 0
            and abs(round((new_annual_fixed - previous_annual_fixed) / previous_annual_fixed * 100, 1)
                    - round(pct_change, 1)) > 0.11""")
        results.append(("MONEY", neg == 0 and pct == 0, f"{neg} negative amounts, {pct} wrong pct_change"))
    return results


def verify_payroll_csv(csv_path: str) -> int:
    path = Path(csv_path)
    if not path.exists():
        print(f"FAIL  FILE       {csv_path} not found")
        return 1

    fixt = ROOT / "tests" / "fixtures" / "payroll_items.csv"
    if not fixt.exists():
        fixt = ROOT / "data" / "seed" / "csv" / "payroll_items.csv"
    runs_fixt = ROOT / "tests" / "fixtures" / "payroll_runs.csv"
    if not runs_fixt.exists():
        runs_fixt = ROOT / "data" / "seed" / "csv" / "payroll_runs.csv"

    sub = pd.read_csv(path)
    ans = pd.read_csv(fixt)
    runs_ans = pd.read_csv(runs_fixt)

    merged = ans.merge(
        sub[["run_id", "employee_id", "gross_pay", "total_deductions", "net_pay"]],
        on=["run_id", "employee_id"],
        suffixes=("_exp", "_calc"),
        how="left",
    )

    total = len(ans)
    matched = 0
    for _, r in merged.iterrows():
        if pd.isna(r["gross_pay_calc"]):
            continue
        dg = abs(Decimal(str(r["gross_pay_exp"])).quantize(Decimal("0.01")) - Decimal(str(r["gross_pay_calc"])).quantize(Decimal("0.01")))
        dd = abs(Decimal(str(r["total_deductions_exp"])).quantize(Decimal("0.01")) - Decimal(str(r["total_deductions_calc"])).quantize(Decimal("0.01")))
        dn = abs(Decimal(str(r["net_pay_exp"])).quantize(Decimal("0.01")) - Decimal(str(r["net_pay_calc"])).quantize(Decimal("0.01")))
        if dg <= Decimal("0.01") and dd <= Decimal("0.01") and dn <= Decimal("0.01"):
            matched += 1

    pct = (matched / total) * 100 if total else 0.0
    rows_ok = pct >= 99.0

    # Check run totals within 1.00
    bad_runs = 0
    for _, rr in runs_ans.iterrows():
        rid = rr["run_id"]
        sub_r = sub[sub["run_id"] == rid]
        g_sum = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in sub_r["gross_pay"])
        n_sum = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in sub_r["net_pay"])
        if abs(g_sum - Decimal(str(rr["total_gross"])).quantize(Decimal("0.01"))) > Decimal("1.00"):
            bad_runs += 1
        elif abs(n_sum - Decimal(str(rr["total_net"])).quantize(Decimal("0.01"))) > Decimal("1.00"):
            bad_runs += 1

    runs_ok = bad_runs == 0
    print(f"{'PASS' if rows_ok else 'FAIL'}  PAYROLL ROWS   {matched}/{total} rows match within 0.01 ({pct:.2f}%, target >= 99.00%)")
    print(f"{'PASS' if runs_ok else 'FAIL'}  RUN TOTALS     {len(runs_ans) - bad_runs}/{len(runs_ans)} payroll runs match official totals within 1.00")
    return 0 if (rows_ok and runs_ok) else 1


def verify_checks_dir(data_dir: str) -> int:
    """Run Check 1 (Trial Balance / Ledger Integrity), Check 2 (Payroll -> Ledger), Check 3 (Receivables -> Ledger 1100)."""
    dpath = Path(data_dir)
    if not dpath.exists():
        print(f"FAIL  DATA DIR   {data_dir} not found")
        return 1

    je = pd.read_csv(dpath / "journal_entries.csv")
    jl = pd.read_csv(dpath / "journal_lines.csv")
    inv = pd.read_csv(dpath / "invoices.csv")
    pr_path = dpath / "payroll_runs.csv"
    pr = pd.read_csv(pr_path) if pr_path.exists() else load_sheet("payroll_runs")

    # ── CHECK 1: Trial Balance / Double-Entry Integrity ──────────────────────
    tot_dr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl["debit"])
    tot_cr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl["credit"])
    unbalanced_headers = sum(
        1 for _, r in je.iterrows()
        if Decimal(str(r["total_debit"])).quantize(Decimal("0.01"))
        != Decimal(str(r["total_credit"])).quantize(Decimal("0.01"))
    )
    line_grp = jl.groupby("entry_id")[["debit", "credit"]].sum()
    unbalanced_lines = sum(
        1 for _, r in line_grp.iterrows()
        if abs(Decimal(str(r["debit"])).quantize(Decimal("0.01")) - Decimal(str(r["credit"])).quantize(Decimal("0.01"))) > Decimal("0.01")
    )
    chk1_ok = (tot_dr == tot_cr) and unbalanced_headers == 0 and unbalanced_lines == 0
    print(
        f"{'PASS' if chk1_ok else 'FAIL'}  CHECK 1 (LEDGER TRIAL BALANCE)  "
        f"entries={len(je)}, lines={len(jl)}, total_debit={tot_dr:,.2f}, total_credit={tot_cr:,.2f}, "
        f"unbalanced_entries={unbalanced_headers + unbalanced_lines}"
    )

    # ── CHECK 2: Payroll Runs -> Ledger Journal Entries ──────────────────────
    pr_jes = je[je["source_type"] == "PAYROLL_RUN"].set_index("source_id")
    pr_matched = 0
    for _, r in pr.iterrows():
        rid = r["run_id"]
        if rid not in pr_jes.index:
            continue
        expected_cost = Decimal(str(r["total_employer_cost"])).quantize(Decimal("0.01"))
        je_dr = Decimal(str(pr_jes.loc[rid, "total_debit"])).quantize(Decimal("0.01"))
        if abs(expected_cost - je_dr) <= Decimal("0.01"):
            pr_matched += 1
    chk2_ok = pr_matched == len(pr)
    print(
        f"{'PASS' if chk2_ok else 'FAIL'}  CHECK 2 (PAYROLL -> LEDGER)     "
        f"{pr_matched}/{len(pr)} payroll runs reconcile with PAYROLL_RUN journal entries (diff=0.00)"
    )

    # ── CHECK 3: Receivables -> Ledger Account 1100 ──────────────────────────
    jl_1100 = jl[jl["account_code"].astype(str) == "1100"]
    ar_dr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl_1100["debit"])
    ar_cr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl_1100["credit"])
    ledger_1100 = (ar_dr - ar_cr).quantize(Decimal("0.01"))

    open_inv = inv[inv["status"].isin(["SENT", "PARTIALLY_PAID", "OVERDUE"])]
    open_due = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in open_inv["balance_due"]).quantize(Decimal("0.01"))
    diff = (ledger_1100 - open_due).quantize(Decimal("0.01"))

    draft_cancelled = inv[inv["status"].isin(["DRAFT", "CANCELLED"])]
    bad_posted = draft_cancelled["ledger_entry_id"].notna().sum()

    chk3_ok = (diff == Decimal("0.00")) and (bad_posted == 0)
    print(
        f"{'PASS' if chk3_ok else 'FAIL'}  CHECK 3 (RECEIVABLES -> 1100)   "
        f"ledger_1100={ledger_1100:,.2f}, open_invoices_due={open_due:,.2f} ({len(open_inv)} open), "
        f"diff={diff:,.2f}, draft_or_cancelled_posted={bad_posted}"
    )

    # ── CHECK 4: Payables -> Ledger Account 2001 (if expenses.csv exists) ────
    exp_path = dpath / "expenses.csv"
    chk4_ok = True
    if exp_path.exists():
        exp = pd.read_csv(exp_path)
        jl_2001 = jl[jl["account_code"].astype(str) == "2001"]
        ap_dr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl_2001["debit"])
        ap_cr = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in jl_2001["credit"])
        ledger_2001 = (ap_cr - ap_dr).quantize(Decimal("0.01"))

        open_exp = exp[exp["status"].isin(["APPROVED", "UNPAID"])]
        open_ap = sum(Decimal(str(v)).quantize(Decimal("0.01")) for v in open_exp["total_amount"]).quantize(Decimal("0.01"))
        ap_diff = (ledger_2001 - open_ap).quantize(Decimal("0.01"))
        chk4_ok = ap_diff == Decimal("0.00")
        print(
            f"{'PASS' if chk4_ok else 'FAIL'}  CHECK 4 (PAYABLES -> 2001)      "
            f"ledger_2001={ledger_2001:,.2f}, unpaid_expenses={open_ap:,.2f} ({len(open_exp)} unpaid), "
            f"diff={ap_diff:,.2f}"
        )

    return 0 if (chk1_ok and chk2_ok and chk3_ok and chk4_ok) else 1


def _load_books(data_dir: str):
    d = Path(data_dir)
    coa = pd.read_csv(d / "chart_of_accounts.csv", dtype={"account_code": str})
    jl = pd.read_csv(d / "journal_lines.csv", dtype={"account_code": str})
    return coa, jl


def _money(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


def _net_by_account(jl: pd.DataFrame) -> dict[str, Decimal]:
    """Debit-positive net per account, summed straight from the journal lines (independent of the API code)."""
    out: dict[str, Decimal] = {}
    for code, dr, cr in zip(jl["account_code"], jl["debit"], jl["credit"]):
        out[code] = out.get(code, Decimal("0")) + _money(dr) - _money(cr)
    return out


def verify_summary(data_dir: str) -> int:
    """Headline figures straight from the source journal CSVs (no API, no service code involved)."""
    d = Path(data_dir)
    if not d.exists() or not (d / "chart_of_accounts.csv").exists() or not (d / "journal_lines.csv").exists():
        print(f"FAIL  DATA DIR   {data_dir} missing chart_of_accounts.csv or journal_lines.csv")
        return 1
    coa, jl = _load_books(data_dir)
    net = _net_by_account(jl)
    typ = dict(zip(coa["account_code"], coa["account_type"]))
    detail = {c for c, g in zip(coa["account_code"], coa["is_group"]) if g == "N"}
    on_group = sorted(c for c in net if c not in detail)

    def total(t: str, sign: int) -> Decimal:
        return sum((sign * v for c, v in net.items() if c in detail and typ.get(c) == t), Decimal("0"))

    revenue, expenses = total("INCOME", -1), total("EXPENSE", 1)
    profit = revenue - expenses
    assets, liabilities, equity = total("ASSET", 1), total("LIABILITY", -1), total("EQUITY", -1)
    dr = sum((_money(v) for v in jl["debit"]), Decimal("0"))
    cr = sum((_money(v) for v in jl["credit"]), Decimal("0"))
    gap = assets - (liabilities + equity + profit)
    print(f"SUMMARY  journal lines={len(jl)}  total_debit={dr:,.2f}  total_credit={cr:,.2f}")
    print(f"SUMMARY  revenue={revenue:,.2f}  expenses={expenses:,.2f}  net_profit={profit:,.2f}")
    print(f"SUMMARY  assets={assets:,.2f}  liabilities={liabilities:,.2f}  equity={equity:,.2f}  "
          f"current_profit={profit:,.2f}")
    ok = dr == cr and gap == 0 and not on_group
    print(f"{'PASS' if ok else 'FAIL'}  ASSETS = LIABILITIES + EQUITY + PROFIT  difference={gap:,.2f}  "
          f"postings_to_group_accounts={len(on_group)}")
    return 0 if ok else 1


def verify_trial_balance(tb_csv: str, data_dir: str) -> int:
    """Compare an exported trial balance (account_code, debit, credit) with the journal lines, account by account."""
    path = Path(tb_csv)
    if not path.exists():
        print(f"FAIL  FILE       {tb_csv} not found")
        return 1
    d = Path(data_dir)
    if not d.exists() or not (d / "journal_lines.csv").exists():
        print(f"FAIL  DATA DIR   {data_dir} missing journal_lines.csv")
        return 1
    _, jl = _load_books(data_dir)
    net = {c: v for c, v in _net_by_account(jl).items() if v != 0}
    tb = pd.read_csv(path, dtype={"account_code": str})
    mine: dict[str, Decimal] = {}
    for code, dr, cr in zip(tb["account_code"], tb["debit"], tb["credit"]):
        mine[code] = mine.get(code, Decimal("0")) + _money(dr) - _money(cr)
    mine = {c: v for c, v in mine.items() if v != 0}
    bad = sorted(c for c in set(net) | set(mine) if net.get(c, Decimal("0")) != mine.get(c, Decimal("0")))
    tdr = sum((_money(v) for v in tb["debit"]), Decimal("0"))
    tcr = sum((_money(v) for v in tb["credit"]), Decimal("0"))
    ok = not bad and tdr == tcr
    print(f"{'PASS' if ok else 'FAIL'}  TRIAL BALANCE  accounts={len(mine)}  total_debit={tdr:,.2f}  "
          f"total_credit={tcr:,.2f}  mismatches={len(bad)}" + (f" ({', '.join(bad[:10])})" if bad else ""))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_ledgerforge.py",
        description="LedgerForge data-integrity, payroll-answer-key, and accounting reconciliation verifier.",
    )
    sub = parser.add_subparsers(dest="command")

    p_payroll = sub.add_parser("payroll", help="Verify calculated payroll CSV against the 7,340-row answer key")
    p_payroll.add_argument(
        "csv_path",
        nargs="?",
        default="reports/evidence/payroll_check.csv",
        help="Path to calculated payroll CSV (default: reports/evidence/payroll_check.csv)",
    )

    p_checks = sub.add_parser("checks", help="Run accounting Checks 1-4 (Trial Balance, Payroll, Receivables, Payables)")
    p_checks.add_argument("--data", default="exports", help="Directory containing exported CSVs (default: exports)")

    p_summary = sub.add_parser("summary", help="Print official headline financial figures from source CSVs")
    p_summary.add_argument("--data", default="exports", help="Directory containing exported CSVs (default: exports)")

    p_tb = sub.add_parser(
        "trial-balance",
        aliases=["trial_balance"],
        help="Verify exported trial balance CSV against journal_lines.csv",
    )
    p_tb.add_argument(
        "tb_csv",
        nargs="?",
        default="exports/trial_balance.csv",
        help="Path to exported trial balance CSV (default: exports/trial_balance.csv)",
    )
    p_tb.add_argument("--data", default="exports", help="Directory containing exported CSVs (default: exports)")

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "summary":
        sys.exit(verify_summary(args.data))
    if args.command in ("trial-balance", "trial_balance"):
        sys.exit(verify_trial_balance(args.tb_csv, args.data))
    if args.command == "payroll":
        sys.exit(verify_payroll_csv(args.csv_path))
    if args.command == "checks":
        sys.exit(verify_checks_dir(args.data))

    results = run()
    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
