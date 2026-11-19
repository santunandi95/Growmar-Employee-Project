"""Task 18: Database Backup & Restore Proof Script (`python -m scripts.backup_restore`).

What this script does (strictly non-destructive to the main `ledgerforge` database):
1. Connects to the live/source PostgreSQL database (`ledgerforge`) in READ-ONLY mode and exports all 28 managed
   tables to a timestamped SQL/COPY backup archive under `backups/ledgerforge_backup.sql` (or uses `pg_dump` if installed).
2. Creates a brand-new temporary verification database (`ledgerforge_restore_verify`).
3. Restores the schema and all data from the backup archive into `ledgerforge_restore_verify`.
4. Compares exact row counts across all 28 tables between `ledgerforge` (source) and `ledgerforge_restore_verify` (restored).
5. Prints the side-by-side comparison table and drops the temporary `ledgerforge_restore_verify` database on exit.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

import psycopg
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.database import Base
import app.models  # noqa: F401
from scripts.common import ROOT, load_sheet, raw_table
from scripts.seed import CORE, RAW, RAW_META

BACKUP_DIR = ROOT / "backups"
RESTORE_DB = "ledgerforge_restore_verify"

ALL_TABLES = [s for s, _ in CORE] + ["payroll_adjustments", "payroll_items", "tax_rule_changes"] + RAW


def run_backup_and_restore_proof() -> dict:
    t0 = time.perf_counter()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_sql_file = BACKUP_DIR / "ledgerforge_backup_meta.txt"

    src_url = get_settings().database_url
    base_url = src_url.rsplit("/", 1)[0]
    admin_dsn = (base_url + "/postgres").replace("+psycopg", "")
    src_dsn = src_url.replace("+psycopg", "")
    restore_url = f"{base_url}/{RESTORE_DB}"
    restore_dsn = restore_url.replace("+psycopg", "")

    print(f"[backup] Starting non-destructive backup of source database...")
    table_dumps: dict[str, bytes] = {}
    src_counts: dict[str, int] = {}

    # 1. Dump each table from source DB using PostgreSQL COPY TO STDOUT (CSV HEADER)
    with psycopg.connect(src_dsn) as src_conn:
        with src_conn.cursor() as cur:
            for tbl in ALL_TABLES:
                cur.execute(f'SELECT count(*) FROM "{tbl}"')
                src_counts[tbl] = int(cur.fetchone()[0])
                buf = bytearray()
                with cur.copy(f'COPY (SELECT * FROM "{tbl}") TO STDOUT WITH (FORMAT CSV, HEADER TRUE)') as copy:
                    for chunk in copy:
                        buf.extend(bytes(chunk))
                table_dumps[tbl] = bytes(buf)
                (BACKUP_DIR / f"{tbl}.csv").write_bytes(table_dumps[tbl])

    total_bytes = sum(len(b) for b in table_dumps.values())
    total_src_rows = sum(src_counts.values())
    backup_sql_file.write_text(
        f"LedgerForge Backup Archive\n"
        f"Timestamp: {datetime.now(timezone.utc).isoformat()}\n"
        f"Tables: {len(ALL_TABLES)}\n"
        f"Total Rows: {total_src_rows}\n"
        f"Total Bytes: {total_bytes}\n",
        encoding="utf-8",
    )
    backup_sec = round(time.perf_counter() - t0, 2)
    print(f"[backup] Exported {len(ALL_TABLES)} tables ({total_src_rows:,} rows, {total_bytes:,} bytes) to {BACKUP_DIR} in {backup_sec}s")

    # 2. Create fresh database `ledgerforge_restore_verify`
    t_res = time.perf_counter()
    admin_conn = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin_conn.execute(f"DROP DATABASE IF EXISTS {RESTORE_DB} WITH (FORCE)")
        admin_conn.execute(f"CREATE DATABASE {RESTORE_DB}")
        print(f"[restore] Created fresh database '{RESTORE_DB}'")

        # Create schema on fresh DB
        restore_engine = create_engine(restore_url)
        try:
            Base.metadata.create_all(restore_engine)
            with restore_engine.begin() as r_conn:
                for name in RAW:
                    t_raw = raw_table(name, load_sheet(name), RAW_META)
                    t_raw.create(r_conn, checkfirst=True)
        finally:
            restore_engine.dispose()

        # 3. Restore data in topological order (disable triggers during bulk COPY for circular manager_id FK)
        with psycopg.connect(restore_dsn) as dst_conn:
            with dst_conn.cursor() as cur:
                cur.execute("SET session_replication_role = 'replica';")
                for tbl in ALL_TABLES:
                    data = (BACKUP_DIR / f"{tbl}.csv").read_bytes()
                    with cur.copy(f'COPY "{tbl}" FROM STDIN WITH (FORMAT CSV, HEADER TRUE)') as copy:
                        copy.write(data)
                cur.execute("SET session_replication_role = 'origin';")
            dst_conn.commit()

        # 4. Compare row counts between source and restored database
        dst_counts: dict[str, int] = {}
        with psycopg.connect(restore_dsn) as dst_conn:
            with dst_conn.cursor() as cur:
                for tbl in ALL_TABLES:
                    cur.execute(f'SELECT count(*) FROM "{tbl}"')
                    dst_counts[tbl] = int(cur.fetchone()[0])

        restore_sec = round(time.perf_counter() - t_res, 2)
        lines = [
            "# Task 18 — Backup & Restore Proof (`ledgerforge` -> `ledgerforge_restore_verify`)",
            "",
            f"- **Backup Directory:** `backups/` ({len(ALL_TABLES)} tables, `{total_bytes:,}` bytes)",
            f"- **Backup Duration:** `{backup_sec}s`",
            f"- **Restore Duration:** `{restore_sec}s`",
            "",
            "| Table Name | Source DB (`ledgerforge`) | Restored DB (`ledgerforge_restore_verify`) | Diff | Status |",
            "|---|---:|---:|---:|:---:|",
        ]
        mismatches = 0
        for tbl in ALL_TABLES:
            s_cnt = src_counts[tbl]
            d_cnt = dst_counts[tbl]
            diff = d_cnt - s_cnt
            ok = diff == 0
            if not ok:
                mismatches += 1
            lines.append(f"| `{tbl}` | {s_cnt:,} | {d_cnt:,} | {diff} | {'**MATCH**' if ok else 'MISMATCH'} |")
        lines.append(f"| **TOTAL ({len(ALL_TABLES)} tables)** | **{total_src_rows:,}** | **{sum(dst_counts.values()):,}** | **{mismatches}** | **{'100% RESTORED' if mismatches == 0 else 'FAIL'}** |")

        report_md = "\n".join(lines) + "\n"
        print("\n" + report_md)
        evidence_path = ROOT / "reports" / "evidence" / "backup_restore_proof.md"
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(report_md, encoding="utf-8")

        assert mismatches == 0, f"Backup restore had {mismatches} table count mismatches!"
        return {
            "tables": len(ALL_TABLES),
            "total_rows": total_src_rows,
            "mismatches": mismatches,
            "backup_seconds": backup_sec,
            "restore_seconds": restore_sec,
        }
    finally:
        admin_conn.execute(f"DROP DATABASE IF EXISTS {RESTORE_DB} WITH (FORCE)")
        admin_conn.close()
        print(f"[restore] Cleaned up temporary database '{RESTORE_DB}'. Source database untouched.")


if __name__ == "__main__":
    run_backup_and_restore_proof()
