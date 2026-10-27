"""Run payroll engine against the full 18-month historical answer key (7,340 rows).

Produces:
- reports/evidence/payroll_check.csv
- reports/payroll_mismatch_log.md
Logs match percentage (must be >= 99%).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import time
from pathlib import Path
import pandas as pd
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.payroll import PayrollRun
from app.services.payroll_engine import calculate_employee_month

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "payroll_items.csv"
if not FIXTURE.exists():
    FIXTURE = ROOT / "data" / "seed" / "csv" / "payroll_items.csv"

EVIDENCE_DIR = ROOT / "reports" / "evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
CHECK_CSV = EVIDENCE_DIR / "payroll_check.csv"
MISMATCH_MD = ROOT / "reports" / "payroll_mismatch_log.md"

COMPARE_COLS = [
    "calendar_days",
    "days_employed",
    "lop_days",
    "payable_days",
    "monthly_fixed_gross",
    "basic",
    "hra",
    "conveyance",
    "medical",
    "special_allowance",
    "earned_fixed_pay",
    "overtime_hours_paid",
    "overtime_pay",
    "variable_pay",
    "gross_pay",
    "pf_employee",
    "esi_employee",
    "professional_tax",
    "tds",
    "other_deductions",
    "total_deductions",
    "net_pay",
    "pf_employer",
    "esi_employer",
    "employer_cost",
]


def _to_dec(v) -> Decimal:
    if pd.isna(v) or v is None:
        return Decimal("0.00")
    return Decimal(str(v)).quantize(Decimal("0.01"))


def main():
    start_t = time.time()
    print("Loading answer key from", FIXTURE)
    expected_df = pd.read_csv(FIXTURE)
    total_rows = len(expected_df)
    print(f"Total answer-key rows: {total_rows}")

    db = SessionLocal()

    results = []
    mismatches = []
    matched_rows = 0

    try:
        # Group by run_id
        runs = expected_df["run_id"].unique()
        print(f"Processing {len(runs)} payroll runs...")

        for run_id in runs:
            run_df = expected_df[expected_df["run_id"] == run_id]
            first_row = run_df.iloc[0]
            month_start = date.fromisoformat(first_row["period_start"])

            for _, exp in run_df.iterrows():
                emp_id = exp["employee_id"]
                calc = calculate_employee_month(emp_id, run_id, month_start, db)

                if calc is None:
                    mismatches.append({
                        "run_id": run_id,
                        "employee_id": emp_id,
                        "field": "EMPLOYMENT_STATUS",
                        "expected": "Employed",
                        "calculated": "Not employed / None",
                    })
                    continue

                row_matches = True
                calc_dict = calc.__dict__

                for col in COMPARE_COLS:
                    exp_val = _to_dec(exp[col])
                    calc_val = _to_dec(calc_dict.get(col, 0))
                    diff = abs(exp_val - calc_val)
                    if diff > Decimal("0.01"):
                        row_matches = False
                        mismatches.append({
                            "run_id": run_id,
                            "employee_id": emp_id,
                            "field": col,
                            "expected": str(exp_val),
                            "calculated": str(calc_val),
                            "diff": str(diff),
                        })

                if row_matches:
                    matched_rows += 1

                results.append({
                    "run_id": run_id,
                    "employee_id": emp_id,
                    "gross_expected": exp["gross_pay"],
                    "gross_calculated": str(calc.gross_pay),
                    "net_expected": exp["net_pay"],
                    "net_calculated": str(calc.net_pay),
                    "matched": row_matches,
                })

        pct = (matched_rows / total_rows) * 100
        print(f"\nResults: {matched_rows}/{total_rows} rows matched exactly ({pct:.2f}%)")
        print(f"Total field mismatches recorded: {len(mismatches)}")

        # Save check CSV
        pd.DataFrame(results).to_csv(CHECK_CSV, index=False)
        print(f"Saved check CSV: {CHECK_CSV}")

        # Save mismatch log
        with open(MISMATCH_MD, "w", encoding="utf-8") as f:
            f.write("# Payroll Mismatch Log\n\n")
            f.write(f"- Total rows tested: {total_rows:,}\n")
            f.write(f"- Exactly matched rows: {matched_rows:,} ({pct:.2f}%)\n")
            f.write(f"- Target: >= 99.00%\n")
            f.write(f"- Execution time: {time.time() - start_t:.1f}s\n\n")
            if not mismatches:
                f.write("## Status: 100% Exact Match\nNo mismatches found across any of the 7,340 historical rows!\n")
            else:
                f.write(f"## Status: {pct:.2f}% Match\n\n")
                f.write("| Run ID | Employee ID | Field | Expected | Calculated | Diff |\n")
                f.write("|---|---|---|---|---|---|\n")
                for m in mismatches[:100]:  # limit to first 100 in log table
                    f.write(f"| {m['run_id']} | {m['employee_id']} | {m['field']} | {m.get('expected')} | {m.get('calculated')} | {m.get('diff', '')} |\n")
                if len(mismatches) > 100:
                    f.write(f"\n*(and {len(mismatches) - 100} more)*\n")

        print(f"Saved mismatch log: {MISMATCH_MD}")
        assert pct >= 99.0, f"Match rate {pct:.2f}% is below 99% requirement!"

    finally:
        db.close()


if __name__ == "__main__":
    main()
