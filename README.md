# LedgerForge — Core Payroll, Accounting & Employee Data Engine...

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-336791.svg)](https://www.postgresql.org/)
[![SQLAlchemy 2.0](https://img.shields.io/badge/SQLAlchemy-2.0-red.svg)](https://www.sqlalchemy.org/)
[![Pytest](https://img.shields.io/badge/Pytest-152%20Passed%20(92%25%20Cov)-brightgreen.svg)](https://docs.pytest.org/)
[![Status](https://img.shields.io/badge/Phase%201--4%20(Tasks%201--20)-v1.0.0%20Live%20%26%20Verified-success.svg)](https://ledgerforge-api-tg2d.onrender.com/ui)

> **Aura Workforce (Growmar) — 20-Day Engineering Internship Submission**  
> **Candidate Name:** Santu Nandi  
> **Email / GitHub:** `santunandi9564@gmail.com`  
> **GitHub Repository:** [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project)  
> **Track:** Python Developer / Backend Development  
> **Organization:** FOBES Skill Itech Pvt Ltd  

---

## 1. Executive Summary & Review Standard

This repository consolidates the entire 20-day engineering curriculum of **LedgerForge** into one repository as required by the **Aura Workforce Official Review Standard**. Each phase is maintained in its own dedicated, self-contained directory (`phase-1`, `phase-2`, `phase-3`, and `phase-4`), containing its source code, Docker Compose configuration, automated Pytest test suite, verification scripts, and official PDF submission report.

```text
Growmar-Employee-Project/
├── README.md               # Master project overview & review navigation (this file)
├── .gitignore              # Repository-wide ignore rules (no venv, .env, or build caches)
├── phase-1/                # Phase 1 (Tasks 1–5): Core HR Data Model & Salary Management
├── phase-2/                # Phase 2 (Tasks 6–10): Attendance, Payroll Engine & Double-Entry Ledger
├── phase-3/                # Phase 3 (Tasks 11–15): AP/AR, JWT/RBAC, Tax Slabs & Financial Statements
└── phase-4/                # Phase 4 (Tasks 16–20): Production Testing, Hardening & Release Packaging
```

---

## 2. Phase-by-Phase Submission Status & Quick Links

| Phase | Scope & Topics | Status | Passing Tests | Primary Deliverables & Reports |
|:---:|---|:---:|:---:|---|
| **[Phase 1](./phase-1/)** | **Tasks 1–5: Core HR & Employee Data Model**<br>• Normalized 7-table schema & Alembic migrations<br>• Employee CRUD API & single-transaction seed loader<br>• Salary revision history & effective dating<br>• Data verification engine (`scripts/verify_data.py`) | **Done** | **18 / 18** | • [Phase 1 Folder](./phase-1/)<br>• [Phase 1 PDF Report](./phase-1/Python_SANTU_NANDI_Phase1_Report.pdf)<br>• [Phase 1 README](./phase-1/README.md) |
| **[Phase 2](./phase-2/)** | **Tasks 6–10: Attendance, Payroll & General Ledger**<br>• Chunked loader for 150,155 attendance records<br>• 13-rule `Decimal` payroll engine (100.00% match across 7,340 rows)<br>• WeasyPrint payslip PDF generation with Indian currency format<br>• 47-account double-entry ledger with immutable posted entries<br>• GST billing & accounts receivable (Check 3 verified) | **Done** | **114 / 114** | • [Phase 2 Folder](./phase-2/)<br>• [Phase 2 PDF Report](./phase-2/Python_Santu_Nandi_Phase2_Report.pdf)<br>• [Phase 2 README](./phase-2/README.md) |
| **[Phase 3](./phase-3/)** | **Tasks 11–15: AP/AR, Auth/RBAC, Dynamic Taxes & Board Reports**<br>• Vendor bill workflow (`2001`) & duplicate detector<br>• Atomic payroll-to-ledger postings & Check 2 reconciliation<br>• Bcrypt hashing, 30-min JWT, refresh rotation & 3-role RBAC<br>• Configurable tax slabs as data & monthly PF/ESI/TDS reports<br>• Trial Balance, Profit & Loss, Balance Sheet (`Assets = Liab + Eq + Profit`) | **Done** | **142 / 142** | • [Phase 3 Folder](./phase-3/)<br>• [Phase 3 PDF Report](./phase-3/Python_Santu_Nandi_Phase3_Report.pdf)<br>• [Phase 3 Review Markdown](./phase-3/reports/phase_3_review.md)<br>• [Financial Screenshots](./phase-3/reports/evidence/) |
| **[Phase 4](./phase-4/)** | **Tasks 16–20: Release Candidate, Cloud Deployment, Performance, Backups, Exports & Final Release (`v1.0.0`)**<br>• 18-month bulk payroll queue (Redis 7 + Celery 5.4 + thread fallback) & `/api/v1` API<br>• Live cloud deployment at [ledgerforge-api-tg2d.onrender.com](https://ledgerforge-api-tg2d.onrender.com), UX Portal (`/ui`) & `smoke_test.py`<br>• `EXPLAIN ANALYZE` composite indexes (`3.81x–4.44x`), 60s report cache (`35.8x`), JSON logs & tested 30-table backup/restore (`195,291` rows)<br>• Streaming CSV/XLSX/JSON & incremental exports, 100% OpenAPI examples, Mermaid diagram, `RELEASE_NOTES.md` & Final Challenge report | **Done** | **152 / 152** | • [Phase 4 Folder](./phase-4/)<br>• [Phase 4 PDF Report](./phase-4/Python_Santu_Nandi_Phase4_Report.pdf)<br>• [Phase 4 Review Markdown](./phase-4/reports/phase_4_review.md)<br>• [Release Notes v1.0.0](./phase-4/RELEASE_NOTES.md)<br>• [Phase 4 README & Runbook](./phase-4/README.md) |

---

## 3. How to Run and Verify Each Phase

Each phase folder is fully autonomous with its own `docker-compose.yml`, `Dockerfile`, database seeds, and test suites.

### Running Phase 3 (Latest Full Engine — Tasks 1–15)

Phase 3 contains the complete cumulative codebase covering Tasks 1 through 15:

```bash
# 1. Navigate to Phase 3
cd phase-3

# 2. Start PostgreSQL 16 and FastAPI services
docker compose up -d --build

# 3. Run all automated tests (142 tests passing)
docker compose exec api pytest -q

# 4. Run full database and organizational sanity checks (5/5 PASS)
docker compose exec api python verify_ledgerforge.py

# 5. Run payroll calculation verification against official historical CSV (100.00% match)
docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv

# 6. Run Checks 1 to 4 (Trial Balance, Payroll sync, Receivables 1100, Payables 2001)
docker compose exec api python verify_ledgerforge.py checks --data exports/

# 7. Verify Trial Balance (0 mismatches across 38 leaf accounts)
docker compose exec api python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/

# 8. Print Executive Financial Summary
docker compose exec api python verify_ledgerforge.py summary --data exports/
```

### Running Phase 2 (Tasks 6–10)

```bash
cd phase-2
docker compose up -d --build
docker compose exec api pytest -q
docker compose exec api python verify_ledgerforge.py
docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
docker compose exec api python verify_ledgerforge.py checks --data exports/
```

### Running Phase 1 (Tasks 1–5)

```bash
cd phase-1
docker compose up -d --build
docker compose exec api pytest -q
docker compose exec api python -m scripts.verify_data
```

---

## 4. Key Financial & System Verification Summary (Phase 3 Headline Figures)

All figures generated live from PostgreSQL 16 match official seed datasets to the exact paisa (diff = ₹0.00):

| Category | Metric / Check | Official Target | System Actual | Variance | Result |
|---|---|---:|---:|---:|:---:|
| **Payroll Rows** | 18 historical runs (`2025-04` to `2026-09`) | 7,340 / 7,340 | 7,340 / 7,340 | 0.00 | **100.00% MATCH** |
| **Check 1** | Trial Balance Total Debit / Credit | ₹5,29,81,04,813.57 | ₹5,29,81,04,813.57 | ₹0.00 | **PASS (Balanced)** |
| **Check 2** | Payroll Run to Ledger (`2100` Net Pay) | 18 / 18 runs | 18 / 18 runs | ₹0.00 | **PASS (Reconciled)** |
| **Check 3** | Accounts Receivable vs Ledger `1100` | ₹13,93,94,278.00 | ₹13,93,94,278.00 | ₹0.00 | **PASS (Reconciled)** |
| **Check 4** | Accounts Payable vs Ledger `2001` | ₹1,16,46,021.20 | ₹1,16,46,021.20 | ₹0.00 | **PASS (Reconciled)** |
| **Income Statement** | Total Revenue (4000s) | ₹1,26,09,30,052.00 | ₹1,26,09,30,052.00 | ₹0.00 | **MATCH** |
| **Income Statement** | Total Expenses (5000s) | ₹1,03,62,46,464.42 | ₹1,03,62,46,464.42 | ₹0.00 | **MATCH** |
| **Income Statement** | Net Profit (17.82% margin) | ₹22,46,83,587.58 | ₹22,46,83,587.58 | ₹0.00 | **MATCH** |
| **Balance Sheet** | Total Assets (1001..1590) | ₹46,37,62,958.65 | ₹46,37,62,958.65 | ₹0.00 | **MATCH** |
| **Balance Sheet** | Liabilities (`₹7.75 Cr`) + Equity (`₹16.16 Cr`) + Profit (`₹22.47 Cr`) | ₹46,37,62,958.65 | ₹46,37,62,958.65 | ₹0.00 | **BALANCED (₹0.00)** |

---

## 5. Technology Stack & Architectural Principles

- **Layered Clean Architecture:** Strict separation between `API Routers` -> `Business Services` -> `SQLAlchemy ORM Models` -> `PostgreSQL 16 Engine`.
- **Arbitrary-Precision Arithmetic:** Zero binary floating-point drift. All payroll, tax, currency, and accounting calculations use Python's `Decimal` (`ROUND_HALF_UP`) and PostgreSQL `NUMERIC(16,2)`.
- **Three-Layer Ledger Immutability:** Posted journal entries can never be modified or deleted. Protected by API logic (`409 Conflict`), SQLAlchemy ORM before-update/delete event listeners, and row-level PostgreSQL triggers (`forbid_posted_change()`). Correction requires reversing entries.
- **Hierarchical Rollup without Double-Counting:** Financial reports sum detail/leaf accounts only (`is_group = False`) while presenting clean parent rollups, handling contra-asset depreciation (`1590`), and balancing `Assets = Liabilities + Equity + Profit`.
- **Configurable Tax Laws as Data:** Tax slabs, cess, rebate limits, and statutory rates live in dated PostgreSQL tables (`tax_slabs`, `tax_parameters`, `statutory_rates`), allowing annual budget adjustments without touching application code or altering historical runs.
- **Enterprise Security (RBAC):** Passwords hashed with bcrypt (`$2b$12$`), 30-minute access JWTs, 7-day single-use rotating refresh tokens, and strict role guards (`ADMIN`, `HR`, `EMPLOYEE`) with immediate token revocation upon employee deactivation.

---

## 6. Author & Declaration

- **Author:** Santu Nandi
- **Email:** `santunandi9564@gmail.com`
- **GitHub:** [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project)
- **Internship Track:** Python Developer / Backend Development
- **Organization:** FOBES Skill Itech Pvt Ltd (Aura Workforce by Growmar)

*All evidence, test suites, and financial statements in this repository are reproducible from source code and verified against live PostgreSQL 16 databases.*
