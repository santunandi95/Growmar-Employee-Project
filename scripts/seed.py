"""One-command seed: python -m scripts.seed --reset  (safe to run twice).

Run inside Docker so the host name `db` resolves:
    docker compose exec api python -m scripts.seed --reset
"""
import argparse
import os
import time

import bcrypt
import pandas as pd
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

import app.models  # noqa: F401
from app.core.database import Base, engine
from app.models.hr import Department, Employee, EmployeeAssignment, Role, User
from scripts.common import ROOT, convert, load_sheet, raw_table

BATCH = 5000
CORE = [  # (sheet, model)
    ("departments", Department),
    ("roles", Role),
    ("employees", Employee),
    ("users", User),
    ("employee_assignments", EmployeeAssignment),
]
# Staging tables loaded generically from sheet dtypes (formalised in Tasks 6-8 and 17).
RAW = [
    "salary_components", "salary_revisions", "salary_structures", "performance_reviews",
    "holidays", "leave_types", "leave_requests", "leave_balances", "attendance",
    "tax_slabs", "tax_parameters", "statutory_rates",
]
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "10"))


def log(msg: str) -> None:
    print(f"[seed {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def bulk_insert(conn, table, rows: list[dict]) -> None:
    for i in range(0, len(rows), BATCH):
        conn.execute(pg_insert(table).on_conflict_do_nothing(), rows[i:i + BATCH])


def reset_schema() -> None:
    log("reset: dropping all tables")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    log("reset: migrations applied")


def hash_password(employee_id: str) -> str:
    pw = f"Zenith#{employee_id}".encode()
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()


def employee_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["is_active"] = df["exit_date"].isna()
    return df


def seed_core(conn, with_extra: bool) -> None:
    for sheet, model in CORE:
        df = load_sheet(sheet)
        table = model.__table__
        if sheet == "employees":
            if with_extra:
                from scripts.extra_fake import generate
                df = pd.concat([df, generate()], ignore_index=True)
            df = employee_frame(df)
            rows = convert(df, table)
            managers = {r["employee_id"]: r["manager_id"] for r in rows if r["manager_id"]}
            for r in rows:  # pass 1: no manager (self-link)
                r["manager_id"] = None
            bulk_insert(conn, table, rows)
            log(f"employees pass 1: {len(rows)} rows")
            existing = set(conn.scalars(select(Employee.employee_id)))
            stmt = update(Employee).where(Employee.employee_id == text(":eid")).values(manager_id=text(":mid"))
            conn.execute(
                text("UPDATE employees SET manager_id = :mid WHERE employee_id = :eid"),
                [{"eid": e, "mid": m} for e, m in managers.items() if m in existing],
            )
            log(f"employees pass 2: {len(managers)} manager links")
            _ = stmt
            continue
        if sheet == "users":
            df = df.copy()
            df["is_active"] = df["is_active"].astype(str).str.upper().eq("Y")
            df["mfa_enabled"] = df["mfa_enabled"].astype(str).str.upper().eq("Y")
            log(f"hashing {len(df)} passwords (bcrypt rounds={BCRYPT_ROUNDS})")
            rows = convert(df, table)
            for r in rows:
                r["password_hash"] = hash_password(r["employee_id"])
        else:
            rows = convert(df, table)
        bulk_insert(conn, table, rows)
        log(f"{sheet}: {len(rows)} rows")


def seed_raw(conn) -> None:
    md = MetaData()
    for name in RAW:
        df = load_sheet(name)
        table = raw_table(name, df, md)
        table.create(conn, checkfirst=True)
        bulk_insert(conn, table, convert(df, table))
        log(f"{name}: {len(df)} rows")


def row_count_table(conn, with_extra: bool) -> str:
    lines = ["| table | sheet rows | database rows | match |", "|---|---:|---:|:---:|"]
    all_ok = True
    for sheet in [s for s, _ in CORE] + RAW:
        expected = len(load_sheet(sheet))
        if sheet == "employees" and with_extra:
            expected += 50
        actual = conn.scalar(text(f'SELECT count(*) FROM "{sheet}"'))
        ok = expected == actual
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
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(cfg, "head")
    with engine.begin() as conn:
        seed_core(conn, args.with_extra)
        seed_raw(conn)
    with engine.connect() as conn:
        table = row_count_table(conn, args.with_extra)
    print("\n" + table)
    out = ROOT / "docs" / "seed-report.md"
    out.write_text("# Seed report\n\nRow counts after `python -m scripts.seed --reset`.\n\n" + table + "\n")
    log(f"done in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
    _ = (Base, func, insert)
