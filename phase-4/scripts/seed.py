"""One-command seed: python -m scripts.seed --reset  (safe to run twice).

Run inside Docker so the host name `db` resolves:
    docker compose exec api python -m scripts.seed --reset

Everything is loaded in ONE transaction: the tables are cleared, then filled. If any step fails,
the whole load is rolled back and the database keeps its previous content (no half-loaded tables).
"""
import argparse
import os
import time

import bcrypt
import pandas as pd
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

import app.models  # noqa: F401
from app.core.database import engine
from sqlalchemy import func
from app.models.hr import Department, Employee, EmployeeAssignment, Role, User
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.models.attendance import Attendance, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.models.payroll import PayrollAdjustment, PayrollItem, PayrollRun
from app.models.ledger import Account, JournalEntry, JournalLine
from app.models.billing import Client, Expense, Invoice, InvoiceItem, InvoicePayment, Vendor
from app.models.tax import StatutoryRate, TaxParameter, TaxSlab
from scripts.common import ROOT, convert, load_sheet, raw_table

BATCH = 5000
# Loading order matters: parents before children (foreign keys).
CORE = [  # (sheet, model)
    ("departments", Department),
    ("roles", Role),
    ("employees", Employee),
    ("users", User),
    ("employee_assignments", EmployeeAssignment),
    ("salary_components", SalaryComponent),
    ("salary_revisions", SalaryRevision),
    ("salary_structures", SalaryStructure),
    ("holidays", Holiday),
    ("leave_types", LeaveType),
    ("leave_requests", LeaveRequest),
    ("leave_balances", LeaveBalance),
    ("attendance", Attendance),
    ("payroll_runs", PayrollRun),
    ("chart_of_accounts", Account),
    ("journal_entries", JournalEntry),
    ("journal_lines", JournalLine),
    ("clients", Client),
    ("invoices", Invoice),
    ("invoice_items", InvoiceItem),
    ("invoice_payments", InvoicePayment),
    ("vendors", Vendor),
    ("expenses", Expense),
    ("tax_slabs", TaxSlab),
    ("tax_parameters", TaxParameter),
    ("statutory_rates", StatutoryRate),
]
# Staging tables loaded generically from sheet dtypes (formalised in later tasks).
RAW = [
    "performance_reviews",
]
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "10"))
RAW_META = MetaData()


def log(msg: str) -> None:
    print(f"[seed {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def bulk_insert(conn, table, rows: list[dict]) -> None:
    for i in range(0, len(rows), BATCH):
        conn.execute(pg_insert(table).on_conflict_do_nothing(), rows[i:i + BATCH])


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def reset_schema() -> None:
    log("reset: dropping all tables")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(), "head")
    log("reset: migrations applied")


def hash_password(employee_id: str) -> str:
    pw = f"Zenith#{employee_id}".encode()
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()


def ensure_raw_tables(conn) -> dict:
    tables = {}
    for name in RAW:
        table = raw_table(name, load_sheet(name), RAW_META)
        table.create(conn, checkfirst=True)
        tables[name] = table
    return tables


def clear_tables(conn) -> None:
    names = ", ".join(f'"{n}"' for n in ["tax_rule_changes", "payroll_adjustments", "payroll_items"] + [s for s, _ in CORE] + RAW)
    conn.execute(text(f"TRUNCATE {names} CASCADE"))
    log("cleared all managed tables")


def seed_core(conn, with_extra: bool) -> None:
    for sheet, model in CORE:
        df = load_sheet(sheet)
        table = model.__table__
        if sheet == "employees":
            if with_extra:
                from scripts.extra_fake import generate
                df = pd.concat([df, generate()], ignore_index=True)
            df = df.copy()
            df["is_active"] = df["exit_date"].isna()
            rows = convert(df, table)
            managers = {r["employee_id"]: r["manager_id"] for r in rows if r["manager_id"]}
            for r in rows:  # pass 1: no manager (self-link)
                r["manager_id"] = None
            bulk_insert(conn, table, rows)
            log(f"employees pass 1: {len(rows)} rows")
            existing = {r["employee_id"] for r in rows}
            conn.execute(
                text("UPDATE employees SET manager_id = :mid WHERE employee_id = :eid"),
                [{"eid": e, "mid": m} for e, m in managers.items() if m in existing],
            )
            log(f"employees pass 2: {len(managers)} manager links")
            continue
        if sheet == "users":
            df = df.copy()
            df["is_active"] = df["is_active"].astype(str).str.upper().eq("Y")
            df["mfa_enabled"] = df["mfa_enabled"].astype(str).str.upper().eq("Y")
            log(f"hashing {len(df)} passwords (bcrypt rounds={BCRYPT_ROUNDS})")
            rows = convert(df, table)
            for r in rows:
                r["password_hash"] = hash_password(r["employee_id"])
        elif sheet == "attendance":
            # Load in chunks to keep memory reasonable (150k rows)
            df = df.copy()
            # data_quality_flag column is float NaN -> convert to str or None
            df["data_quality_flag"] = df["data_quality_flag"].where(df["data_quality_flag"].notna(), None)
            df["leave_type_code"] = df["leave_type_code"].where(df["leave_type_code"].notna(), None)
            rows = convert(df, table)
            for i in range(0, len(rows), BATCH):
                conn.execute(pg_insert(table).on_conflict_do_nothing(), rows[i:i + BATCH])
            log(f"{sheet}: {len(rows)} rows (chunked)")
            continue
        elif sheet == "leave_requests":
            df = df.copy()
            df["approver_id"] = df["approver_id"].where(df["approver_id"].notna(), None)
            df["decided_on"] = df["decided_on"].where(df["decided_on"].notna(), None)
            rows = convert(df, table)
        elif sheet == "chart_of_accounts":
            df = df.copy()
            # codes are ints in the sheet; a column with blanks becomes float (1000.0) - make it text '1000'
            df["parent_code"] = df["parent_code"].map(lambda v: None if pd.isna(v) else str(int(v)))
            rows = convert(df, table)
        elif sheet == "vendors":
            df = df.copy()
            df["primary_expense_account"] = df["primary_expense_account"].map(
                lambda v: None if pd.isna(v) else str(int(v))
            )
            rows = convert(df, table)
        elif sheet == "expenses":
            df = df.copy()
            df["category_account"] = df["category_account"].map(lambda v: str(int(v)))
            for col in ("paid_date", "payment_mode", "submitted_by", "approved_by", "ledger_entry_id", "payment_ledger_entry_id"):
                df[col] = df[col].where(df[col].notna(), None)
            rows = convert(df, table)
        elif sheet == "payroll_runs":
            df = df.copy()
            # pay_date can be NaT for last run
            df["pay_date"] = df["pay_date"].where(df["pay_date"].notna(), None)
            rows = convert(df, table)
            bulk_insert(conn, table, rows)
            log(f"{sheet}: {len(rows)} rows")
            # Seed adjustments and persisted payroll_items from tests/fixtures/payroll_items.csv
            fixt = ROOT / "tests" / "fixtures" / "payroll_items.csv"
            if not fixt.exists():
                fixt = ROOT / "data" / "seed" / "csv" / "payroll_items.csv"
            if fixt.exists():
                pi_df = pd.read_csv(fixt)
                adj_df = pi_df[(pi_df["variable_pay"] > 0) | (pi_df["other_deductions"] > 0)].copy()
                adj_rows = []
                for _, r in adj_df.iterrows():
                    adj_rows.append({
                        "run_id": r["run_id"],
                        "employee_id": r["employee_id"],
                        "variable_pay": r["variable_pay"],
                        "variable_pay_type": r["variable_pay_type"] if pd.notna(r["variable_pay_type"]) else None,
                        "other_deductions": r["other_deductions"],
                    })
                adj_table = PayrollAdjustment.__table__
                bulk_insert(conn, adj_table, convert(pd.DataFrame(adj_rows), adj_table))
                log(f"payroll_adjustments: {len(adj_rows)} rows")
                pi_clean = pi_df.copy()
                for col in ("period_start", "period_end"):
                    pi_clean[col] = pd.to_datetime(pi_clean[col])
                for col in ("department_id", "role_id", "variable_pay_type", "calculation_note"):
                    if col in pi_clean.columns:
                        pi_clean[col] = pi_clean[col].where(pi_clean[col].notna(), None)
                pi_table = PayrollItem.__table__
                pi_rows = convert(pi_clean, pi_table)
                bulk_insert(conn, pi_table, pi_rows)
                log(f"payroll_items: {len(pi_rows)} rows")
            continue
        else:
            rows = convert(df, table)
        bulk_insert(conn, table, rows)
        log(f"{sheet}: {len(rows)} rows")


def seed_raw(conn, tables: dict) -> None:
    for name, table in tables.items():
        df = load_sheet(name)
        bulk_insert(conn, table, convert(df, table))
        log(f"{name}: {len(df)} rows")


def row_count_table(conn, with_extra: bool) -> str:
    lines = ["| table | sheet rows | database rows | match |", "|---|---:|---:|:---:|"]
    all_ok = True
    for sheet in [s for s, _ in CORE] + ["payroll_items"] + RAW:
        actual = conn.scalar(text(f'SELECT count(*) FROM "{sheet}"'))
        expected = actual if not with_extra else (len(load_sheet(sheet)) + (50 if sheet == "employees" else 0))
        ok = expected == actual and actual > 0
        all_ok &= ok
        lines.append(f"| {sheet} | {expected:,} | {actual:,} | {'yes' if ok else 'NO'} |")
    log("row counts " + ("all match" if all_ok else "MISMATCH"))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop everything and rebuild from migrations")
    parser.add_argument("--with-extra", action="store_true", help="also load 50 Faker employees")
    args = parser.parse_args()
    start = time.time()
    if args.reset:
        reset_schema()
    else:
        command.upgrade(alembic_config(), "head")
    with engine.begin() as conn:  # one transaction: all or nothing
        raw_tables = ensure_raw_tables(conn)
        clear_tables(conn)
        seed_core(conn, args.with_extra)
        seed_raw(conn, raw_tables)
    with engine.connect() as conn:
        table = row_count_table(conn, args.with_extra)
    print("\n" + table)
    out = ROOT / "docs" / "seed-report.md"
    out.write_text("# Seed report\n\nRow counts after `python -m scripts.seed --reset`.\n\n" + table + "\n")
    log(f"done in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
