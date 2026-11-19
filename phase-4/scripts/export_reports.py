"""Export the closing trial balance (all dates) to exports/trial_balance.csv for the verifier.

Usage (inside Docker): python -m scripts.export_reports
Then:                  python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
"""
import csv

from app.core.database import SessionLocal
from app.services import financial_reports as fr
from scripts.common import ROOT


def main() -> None:
    out = ROOT / "exports" / "trial_balance.csv"
    out.parent.mkdir(exist_ok=True)
    with SessionLocal() as db:
        rep = fr.trial_balance(db, None, None)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["account_code", "account_name", "debit", "credit"])
        for r in rep["rows"]:
            w.writerow([r["account_code"], r["account_name"], r["closing_debit"], r["closing_credit"]])
    print(f"trial_balance: {len(rep['rows'])} accounts -> {out}  balanced={rep['balanced']}")


if __name__ == "__main__":
    main()
