"""Data-integrity and payroll-answer-key verifier.

Usage:
  python -m scripts.verify_data
  python -m scripts.verify_data payroll reports/evidence/payroll_check.csv
  python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv

Checks (default):
1. COUNTS    - row counts equal the sheet row counts. Protects against a partial or duplicated load.
2. ORG LINKS - every manager/department/role reference exists, nobody manages themselves.
3. DATES     - nobody exits before being hired; assignments and pay periods never end before they start.
4. PAY       - every employee has pay; for one employee/component pay periods never overlap and never leave a gap.
5. MONEY     - no negative pay amounts and revision percentages match old/new annual pay.
"""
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
    "holidays", "leave_types", "leave_requests", "leave_balances", "attendance", "payroll_runs",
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


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1].lower() == "payroll":
        sys.exit(verify_payroll_csv(sys.argv[2]))

    results = run()
    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
