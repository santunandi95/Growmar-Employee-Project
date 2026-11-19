# Release Notes — LedgerForge `v1.0.0` (Production Release)

**Release Date:** 2026-11-19  
**Tag:** `v1.0.0` (supersedes `v1.0.0-rc2` & `v1.0.0-rc1`)  
**Live Deployment URL:** [https://ledgerforge-api-tg2d.onrender.com](https://ledgerforge-api-tg2d.onrender.com)  
**Interactive UX Portal:** [https://ledgerforge-api-tg2d.onrender.com/ui](https://ledgerforge-api-tg2d.onrender.com/ui)  
**OpenAPI 3.1 Docs:** [https://ledgerforge-api-tg2d.onrender.com/docs](https://ledgerforge-api-tg2d.onrender.com/docs)  
**Author:** Santu Nandi (`santunandi9564@gmail.com`)  
**Organization:** FOBES Skill Itech Pvt Ltd (Aura Workforce by Growmar)

---

## 1. What Is Included in `v1.0.0`

### Core HR, Salary & Attendance Engine (Tasks 1–6)
- **Normalized 28-Table PostgreSQL 16 Schema & 8 Alembic Migrations (`0001`–`0008`):** Full relational integrity for `departments` (11), `roles` (58), `employees` (745), `users` (745), `employee_assignments` (1,606), `salary_components` (14), `salary_revisions` (2,459), `salary_structures` (12,295), `holidays` (19), `leave_types` (6), `leave_requests` (3,441), `leave_balances` (441), and `attendance` (150,155).
- **Single-Transaction Seed Loader (`scripts/seed.py`):** Atomic all-or-nothing loading with build-time CSV pre-extraction (`scripts/export_sheets.py`) for fast, low-memory startup on cloud hosts.
- **Effective-Dated Salary Revisions & Leave Workflow:** Historical salary lookup on any date, leave application, approval, rejection, cancellation, and LOP proration.

### 13-Rule Decimal Payroll Engine & WeasyPrint PDF Payslips (Tasks 7–8)
- **100.00% Exact Historical Match (`7,340 / 7,340` employee-month rows):** Arbitrary-precision `Decimal` (`ROUND_HALF_UP`) calculations across all 18 runs (`PR-2025-04` to `PR-2026-09`) with zero floating-point drift (`₹0.00` variance).
- **Itemized JSON & PDF Payslips:** On-demand WeasyPrint PDF generation (`/api/v1/payslips/{employee_id}/{run_id}/pdf`) and HR batch ZIP downloads (`POST /api/v1/payslips/batch`) with Indian digit grouping (`₹1,42,600.93`).

### Double-Entry General Ledger, AR Billing, AP Expenses & Reconciliations (Tasks 9–12)
- **47-Account Chart of Accounts & 3-Layer Ledger Immutability:** `2,524` posted journal entries and `6,784` journal lines totaling `₹5,29,81,04,813.57` (debits == credits). Protected against modification or deletion by API `409 Conflict` guards, SQLAlchemy ORM listeners, and PostgreSQL row-level triggers (`forbid_posted_change()`).
- **Accounts Receivable (`1100`) & Accounts Payable (`2001`):** Client GST invoicing (`743` invoices, `Check 3 = ₹13,93,94,278.00`), vendor expense bills (`501` bills across `30` vendors, `Check 4 = ₹1,16,46,021.20`), duplicate bill detection (exact & 7-day fuzzy match), and separation of duties (`submitted_by != approved_by`).
- **Atomic Payroll-to-Ledger Sync (`Check 2`):** Single-savepoint approval and ledger posting (`18/18` runs reconcile with `PAYROLL_RUN` entries with `₹0.00` difference) plus atomic run reversal.

### Enterprise Security, Configurable Tax Slabs & Financial Statements (Tasks 13–15)
- **Bcrypt & JWT RBAC:** 60-character `$2b$` bcrypt password hashes, 30-minute access JWTs, 7-day refresh tokens, 3-role enforcement (`ADMIN`, `HR`, `EMPLOYEE`), production `JWT_SECRET` startup guard, and immediate `401` token revocation when a user is deactivated.
- **Tax Laws as Dated Data:** Database-backed `tax_slabs` (14), `tax_parameters` (3), `statutory_rates` (11), audited Admin slab updates (`tax_rule_changes`), and monthly PF (`₹14,56,710.58`), ESI (`₹3,208.06`), and TDS (`₹58,82,724.93`) statutory reports from saved `payroll_items`.
- **Board Financial Statements:** Trial Balance (`38` leaf accounts, closing debit/credit `₹1,51,83,09,423.07`), Profit & Loss (Revenue `₹1,26,09,30,052.00`, Expenses `₹1,03,62,46,464.42`, Net Profit `₹22,46,83,587.58`), and Balance Sheet (`Assets = Liabilities + Equity + Profit = ₹46,37,62,958.65`, difference `₹0.00`).

### Release Packaging, Cloud Deployment, Performance, Backups & Exports (Tasks 16–20)
- **Background 18-Month Payroll Queue:** Redis 7 + Celery 5.4 background job execution (`POST /api/v1/payroll/jobs/bulk-run`) and real-time progress polling (`GET /api/v1/payroll/jobs/{job_id}`) with seamless in-process thread fallback when `REDIS_URL=disabled`.
- **Mobile-Responsive UX Portal (`/` and `/ui`) & Smoke Test Suite (`smoke_test.py`):** Complete browser and mobile phone workflow for JWT sign-in, payroll execution, and payslip inspection.
- **Query Optimization, Caching & Tested Backup/Restore (Task 18):** Migration `0008_performance_indexes.py` (`3.81x–4.44x` speedup verified via `EXPLAIN ANALYZE`), 60-second Trial Balance/P&L/Balance Sheet report cache (`35.8x` speedup with automatic invalidation on ledger writes), structured JSON request logs, pagination across all list endpoints, and automated backup + fresh-DB restore verification (`scripts/backup_restore.py`, `195,291 / 195,291` rows restored across `30` tables).
- **Streaming Exports, Incremental Sync & Complete OpenAPI Examples (Task 19):** CSV, Excel (`.xlsx`), and JSON exports for `/api/v1/exports/{employees,payroll,ledger}`, delta sync via `/api/v1/exports/incremental?since=YYYY-MM-DD`, concrete examples on every OpenAPI 3.1 endpoint, and 10 copy-paste onboarding examples.
- **Final Challenge (Task 20):** Departmental Payroll Cost & Cost-Center Ledger Reconciliation Report (`GET /api/v1/reports/department-payroll-cost`), reconciling departmental payroll items against General Ledger cost-center debits (`5001–5005`) with `₹0.00` variance.

---

## 2. What Is Not Included (Out of Scope for `v1.0.0`)

- **Direct Bank Payout / ERP Wire Integration:** Marking a payroll run or vendor bill as `PAID` posts the accounting entries and updates status, but does not initiate live NEFT/RTGS bank API transfers.
- **Multi-Currency Payroll & Forex Revaluation:** All payroll and general ledger entries operate in `INR` (`₹`).
- **Automated Email / SMS Payslip Dispatch:** Payslips are served on-demand as JSON and WeasyPrint PDFs (and HR batch ZIP archives) via the API and UX Portal rather than emailed via SMTP.
- **Year-End Retained Earnings Closing Entries:** Current period profit (`₹22,46,83,587.58`) is computed dynamically from `INCOME - EXPENSE` detail accounts and rolled directly into the Balance Sheet Equity section (`Assets = Liabilities + Equity + Current Profit`).

---

## 3. Known Operational Limits

1. **Render Free-Tier Cold Starts (15-Minute Idle Sleep):**
   - On the Render Free plan (`0.1 vCPU, 512 MB RAM`), the web container spins down after 15 minutes of inactivity. The first request after an idle period takes ~30–50 seconds to wake up. Upgrading the web service to Render Starter ($7/mo) eliminates sleeping.
2. **In-Memory Background Job History When `REDIS_URL=disabled`:**
   - When deployed as a single web container without an external Redis instance, background job progress (`_MEM_JOBS`) is held in process memory and resets on container restart, while all calculated `payroll_runs`, `payroll_items`, and `journal_entries` remain permanently stored in Hosted PostgreSQL.
3. **Synchronous WeasyPrint PDF Generation Under High Concurrency:**
   - Generating 400+ PDFs in a single synchronous `POST /api/v1/payslips/batch` call is CPU-intensive; callers should use the `limit` parameter or fetch individual employee PDFs on demand on 0.1 vCPU instances.

---

## 4. Verification Summary (`152 / 152` Tests Passing · `92%` Coverage · `5 / 5` Official Checks PASS)

- **Automated Test Suite:** `152 passed` (`92%` statement coverage).
- **Live Production Smoke Test (`smoke_test.py`):** `6 / 6 PASS` against `https://ledgerforge-api-tg2d.onrender.com`.
- **Official Data & Accounting Verification (`verify_ledgerforge.py`):**
  - `COUNTS`, `ORG LINKS`, `DATES`, `PAY`, `MONEY`: **5 / 5 PASS**
  - `CHECK 1 (LEDGER TRIAL BALANCE)`: **PASS** (`entries=2524, lines=6784, debit=credit=5,298,104,813.57`)
  - `CHECK 2 (PAYROLL -> LEDGER)`: **PASS** (`18/18 runs reconcile, diff=0.00`)
  - `CHECK 3 (RECEIVABLES -> 1100)`: **PASS** (`139,394,278.00, 62 open, diff=0.00`)
  - `CHECK 4 (PAYABLES -> 2001)`: **PASS** (`11,646,021.20, 23 unpaid, diff=0.00`)
  - `TRIAL BALANCE`: **PASS** (`38 accounts, closing debit=credit=1,518,309,423.07, mismatches=0`)
  - `PAYROLL ANSWER KEY`: **PASS** (`7,340 / 7,340 rows matched = 100.00%`)
