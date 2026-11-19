"""Export employees, salary_structures and attendance to exports/*.csv (one file per table).

Usage (inside Docker): python -m scripts.export_csv
"""
from sqlalchemy import text

from app.core.database import engine
from scripts.common import ROOT

TABLES = [
    "employees",
    "salary_structures",
    "attendance",
    "payroll_runs",
    "payroll_items",
    "chart_of_accounts",
    "journal_entries",
    "journal_lines",
    "clients",
    "invoices",
    "invoice_items",
    "invoice_payments",
    "vendors",
    "expenses",
    "tax_slabs",
    "tax_parameters",
    "statutory_rates",
]


def main() -> None:
    out_dir = ROOT / "exports"
    out_dir.mkdir(exist_ok=True)
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            for table in TABLES:
                path = out_dir / f"{table}.csv"
                with open(path, "wb") as f, cur.copy(f"COPY (SELECT * FROM {table} ORDER BY 1) TO STDOUT WITH CSV HEADER") as copy:
                    for chunk in copy:
                        f.write(bytes(chunk))
                n = sum(1 for _ in open(path, "rb")) - 1
                print(f"{table}: {n} rows -> {path}")
    finally:
        raw.close()
    _ = text


if __name__ == "__main__":
    main()
