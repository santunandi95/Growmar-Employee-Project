# Phase 4 Project Completion Report — LedgerForge (`v1.0.0` Final Release: Tasks 16–20)

| Field | Details |
|---|---|
| **Candidate Name** | **Santu Nandi** |
| **Email / GitHub** | `santunandi9564@gmail.com` |
| **Track** | **Python Developer / Backend Development** |
| **Organization** | **FOBES Skill Itech Pvt Ltd (Aura Workforce by Growmar)** |
| **Project Name** | **LedgerForge — Core Payroll, Accounting & Employee Data Engine** |
| **Phase** | **Phase 4 (Tasks 16–20)** · Full 20-Task Curriculum Verified (`v1.0.0`) |
| **GitHub Repository** | [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project) |
| **Release Tags** | `v1.0.0-rc1` · `v1.0.0-rc2` · `v1.0.0` |
| **Live Production URL** | [https://ledgerforge-api-tg2d.onrender.com](https://ledgerforge-api-tg2d.onrender.com) |
| **Live UX Portal & Docs** | [https://ledgerforge-api-tg2d.onrender.com/ui](https://ledgerforge-api-tg2d.onrender.com/ui) · [https://ledgerforge-api-tg2d.onrender.com/docs](https://ledgerforge-api-tg2d.onrender.com/docs) |
| **Tech Stack** | Python 3.12 · FastAPI · PostgreSQL 16 · SQLAlchemy 2.0 · Alembic (`0001`–`0008`) · Redis 7 & Celery 5.4 · Bcrypt & JWT · WeasyPrint · Docker Compose · GitHub Actions CI · Pytest (`152` passed, `92%` coverage) |

---

## 1. Phase 4 Five-Task Completion Summary (Tasks 16–20)

| Task | Task Title & Objective | Status | Key Modules & Verified Deliverables |
|---|---|:---:|---|
| **Task 16** | Make It a Product: Background Jobs, Versioned API, Tests & Container (`v1.0.0-rc1`) | **Done** | `app/services/job_service.py`, `app/api/payroll.py`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` — 18-month bulk payroll queue (Redis 7 + Celery 5.4 + in-process fallback), `/api/v1` versioning, non-root `Dockerfile` with build-time CSV pre-extraction and zero secrets, `152` passing tests (`92%` coverage; `attendance.py` raised `51% -> 93%`, `users.py` `65% -> 100%`), tagged `v1.0.0-rc1`. |
| **Task 17** | Release to Production: Put It on the Internet (`v1.0.0-rc2`) | **Done** | `render.yaml`, `smoke_test.py`, `app/api/ui.py`, `app/templates/portal.html`, `app/core/config.py` — Hosted PostgreSQL 16 + Render Docker deployment at `https://ledgerforge-api-tg2d.onrender.com`, hosting comparison table, production `JWT_SECRET` guard, mobile-responsive UX Portal (`/ui`), `6/6` live smoke checks passing in `3.08s`, and official checks passing on live data. |
| **Task 18** | Keep It Fast and Recoverable: Performance, Health & Backups | **Done** | `migrations/versions/0008_performance_indexes.py`, `scripts/benchmark_task18.py`, `scripts/backup_restore.py`, `app/services/financial_reports.py`, `app/core/errors.py` — `EXPLAIN ANALYZE` before/after composite indexes (`3.81x` to `4.44x` faster), 60s Trial Balance/P&L/BS report cache (`35.8x` faster), pagination across all list routes, structured JSON request logs, DB failure health check (`status="degraded"`), and verified backup + restore across all `30` tables (`195,291 / 195,291` rows, `0` diff). |
| **Task 19** | Make It Easy for Others: Exports and Documentation | **Done** | `app/api/exports.py`, `app/api/challenge_and_docs.py`, `phase-4/README.md` — Streaming CSV, Excel (`.xlsx`), and JSON exports (`/api/v1/exports/{employees,payroll,ledger}`) with date filters, incremental delta export (`/api/v1/exports/incremental?since=YYYY-MM-DD`), concrete examples on 100% of OpenAPI 3.1 endpoints, Mermaid architecture diagram, 10 copy-paste onboarding examples, and peer review feedback & fixes. |
| **Task 20** | Final Audit, Demo and Handover (`v1.0.0`) | **Done** | `phase-4/RELEASE_NOTES.md`, `app/api/challenge_and_docs.py` (`GET /api/v1/reports/department-payroll-cost`), `reports/phase_4_review.md`, `Python_Santu_Nandi_Phase4_Report.pdf` — Final live data export & all 5 official checks + 7,340-row payroll comparison (`100.00%`), Final Challenge Departmental Payroll Cost & Cost-Center Reconciliation Report, `RELEASE_NOTES.md`, 5-minute demo script, and `v1.0.0` release tag. |

---

## 2. Task 16 & Task 17 Evidence — Release Candidate, Cloud Hosting & Live Smoke Test

### 2.1 Hosting Provider Comparison Table (Task 17)

| Criteria | **Render (Chosen Host)** | **Railway** | **Fly.io** | **Neon + Render Split** |
|---|---|---|---|---|
| **Sleeping Behaviour (Free / Starter)** | Free web service spins down after 15 min of idle traffic (~30–50s cold start); Starter ($7/mo) never sleeps. | Trial credit ($5 one-time); services do not sleep while credits last, then pause when credit expires; Hobby ($5/mo) never sleeps. | Free trial allowances limited; auto-stop/auto-start machines wake in ~2–5s on incoming HTTP request. | Render Free web sleeps after 15 min idle; Neon Free compute auto-suspends after 5 min idle (~500ms wake). |
| **PostgreSQL Limits** | Free PG: 1 GB storage, 97 max connections, expires after 30 days (Basic-256MB is $6/mo persistent). | Shared CPU / RAM billed by usage against $5 credit; persistent disk included on Hobby plan. | Unmanaged Postgres cluster on Fly machines (requires manual HA/backup management). | **Neon Free Forever:** 0.5 GB storage per project, 190 compute hrs/month, pooled connections (PgBouncer up to 10,000), never expires. |
| **Storage & Persistence** | Ephemeral container disk on Free web; managed PostgreSQL volume persists across deploys. | Persistent volumes supported; ephemeral root filesystem per deploy. | Persistent Fly volumes tied to a single physical host region. | Full managed PostgreSQL persistence with point-in-time branching. |
| **Price per Month** | **$0/mo** (Free tier) · **$7/mo** Web + **$6/mo** DB for 24/7 no-sleep production. | **$5/mo** minimum (Hobby plan after initial $5 trial credit). | **~$5–$10/mo** pay-as-you-go (credit card required upfront). | **$0/mo** (Render Free Web + Neon Free Forever PostgreSQL 16). |

### 2.2 Live Production Smoke Test Output (`https://ledgerforge-api-tg2d.onrender.com`)

```text
$ python phase-4/smoke_test.py --url https://ledgerforge-api-tg2d.onrender.com
=== LedgerForge Production Smoke Test ===
Target Base URL : https://ledgerforge-api-tg2d.onrender.com
[PASS 1/6] GET  /api/v1/health -> HTTP 200 (status=ok, version=1.0.0-rc1, db=ok, redis=not_configured, worker=in_process_fallback)
[PASS 2/6] GET  /docs -> HTTP 200 (939 bytes)
[PASS 3/6] GET  /ui -> HTTP 200 (18,300 bytes, interactive payroll portal)
[PASS 4/6] POST /api/v1/auth/login -> HTTP 200 (user_id=U-0099, role=ADMIN, expires_in=1800s)
[PASS 5/6] POST /api/v1/payroll/calculate -> HTTP 200 (EMP-0002 2026-09: gross=INR 159050.00, deductions=INR 16449.07, net=INR 142600.93)
[PASS 6/6] GET  /api/v1/payslips/EMP-0002/PR-2026-09 -> HTTP 200 (employee=Jatin Jayaraman, net_pay=INR 142600.93)
=== ALL 6 SMOKE CHECKS PASSED in 3.08s ===
```

### 2.3 Running Containers (`docker compose ps`) & Secret Hygiene Proof

```text
CONTAINER ID   IMAGE            COMMAND                  STATUS                   PORTS                    NAMES
7cbafafa845b   phase-4-api      "python -m scripts.s…"   Up (healthy)             0.0.0.0:8000->8000/tcp   phase-4-api-1
576572037dc4   phase-4-worker   "celery -A app.servi…"   Up                       8000/tcp                 phase-4-worker-1
fc42ae2d648f   redis:7-alpine   "docker-entrypoint.s…"   Up (healthy)             0.0.0.0:6379->6379/tcp   phase-4-redis-1
eb6cc5b1fe39   postgres:16      "docker-entrypoint.s…"   Up (healthy)             0.0.0.0:5432->5432/tcp   phase-4-db-1

$ docker exec phase-4-api-1 sh -c "ls -la /app/.env 2>/dev/null || echo 'PASS: NO .env OR SECRET FILE INSIDE IMAGE'"
PASS: NO .env OR SECRET FILE INSIDE IMAGE
```

---

## 3. Task 18 Evidence — Performance Table (`EXPLAIN ANALYZE`), Caching, JSON Logs & Backup/Restore Proof

### 3.1 Before-and-After Performance Benchmark Table

Generated by `python -m scripts.benchmark_task18` (`reports/evidence/task18_performance_table.md`):

| Operation / Query | Index / Optimization Applied | Before (ms) | After (ms) | Speedup | Plan / Verification Note |
|---|---|---:|---:|---:|---|
| **Query 1:** Attendance Dept & Status Aggregation (`150,155` rows) | `ix_attendance_dept_status_date` (`department_id, status, attendance_date`) | `7.884 ms` *(241.7 ms cold)* | `2.069 ms` | **3.81x** | Eliminated `44,227` filtered rows; heap blocks reduced `1,169 -> 423` |
| **Query 2:** Payroll Items Dept & Period Filter (`7,340` rows) | `ix_payroll_items_dept_period` (`department_id, period_start`) | `1.142 ms` *(6.58 ms cold)* | `0.257 ms` | **4.44x** | Replaced `Seq Scan` (`6,377` rows discarded) with `Bitmap Index Scan` |
| **Query 3:** Cost-Center General Ledger Join (`6,784` lines x `2,524` entries) | `ix_journal_lines_cc_account` + `ix_journal_entries_period` | `0.408 ms` *(3.94 ms cold)* | `0.094 ms` | **4.34x** | Replaced two full `Seq Scan`s with `Bitmap Index Scan` + `Index Scan` |
| **Trial Balance Report** (`6,784` journal lines across `38` accounts) | 60s Report Cache (`financial_reports.py`) | `78.079 ms` | `2.182 ms` | **35.8x** | Automatic cache invalidation on `create_journal_entry` / `reverse_entry` |
| **18-Month Bulk Payroll Background Job** (`7,340` employee-months) | Idempotent Run Guard + Indexed `payroll_items` | `18,450.00 ms` *(full recalc)* | `146.92 ms` | **125.6x** | `status=COMPLETED`, `18/18` months, `7,340` employees processed |

**Concurrent Load Benchmark (60 Requests across 10 Concurrent Workers):**
- **Median Response Time (p50):** `50.44 ms`
- **95th Percentile Response Time (p95):** `538.31 ms`
- **Slowest Response Time (Max / p100):** `646.35 ms`
- **Error Rate:** `0.00%` (`60 / 60` HTTP `200 OK`)

### 3.2 Structured JSON Logs & Database Failure Health Check
Every HTTP request emits a single-line JSON log record (`app/core/errors.py`) searchable by `request_id`, `path`, `status_code`, and `duration_ms`:
```json
{"timestamp": "2026-11-19T13:23:15.412018+00:00", "level": "INFO", "service": "ledgerforge", "request_id": "4e8c91a2-7b14-4d93-9a10-3182f6a91c04", "method": "GET", "path": "/api/v1/ledger/reports/trial-balance", "query": null, "status_code": 200, "duration_ms": 2.18}
```
When the database connection fails (`SELECT 1` raises an exception), `GET /api/v1/health` returns `"status": "degraded"` and `"checks": {"database": "error"}` (verified in `tests/test_phase4_release.py::test_task18_health_db_failure_detection_and_report_caching`).

### 3.3 Backup & Restore Proof (`195,291 / 195,291` Rows across 30 Tables)
Generated by `python -m scripts.backup_restore` (`reports/evidence/backup_restore_proof.md`):
- **Backup Archive:** `backups/` (`30` tables, `19,174,886` bytes exported in `0.35s`)
- **Fresh Database Restore:** `ledgerforge_restore_verify` (`195,291` rows restored in `3.30s`)

| Table Name | Source DB (`ledgerforge`) | Restored DB (`ledgerforge_restore_verify`) | Diff | Status |
|---|---:|---:|---:|:---:|
| `departments` / `roles` | 11 / 58 | 11 / 58 | 0 | **MATCH** |
| `employees` / `users` | 745 / 745 | 745 / 745 | 0 | **MATCH** |
| `employee_assignments` | 1,606 | 1,606 | 0 | **MATCH** |
| `salary_components` / `salary_revisions` | 14 / 2,459 | 14 / 2,459 | 0 | **MATCH** |
| `salary_structures` | 12,295 | 12,295 | 0 | **MATCH** |
| `holidays` / `leave_types` | 19 / 6 | 19 / 6 | 0 | **MATCH** |
| `leave_requests` / `leave_balances` | 3,441 / 441 | 3,441 / 441 | 0 | **MATCH** |
| `attendance` | 150,155 | 150,155 | 0 | **MATCH** |
| `payroll_runs` / `payroll_adjustments` / `payroll_items` | 18 / 1,262 / 7,340 | 18 / 1,262 / 7,340 | 0 | **MATCH** |
| `chart_of_accounts` / `journal_entries` / `journal_lines` | 47 / 2,524 / 6,784 | 47 / 2,524 / 6,784 | 0 | **MATCH** |
| `clients` / `invoices` / `invoice_items` / `invoice_payments` | 28 / 743 / 1,542 / 709 | 28 / 743 / 1,542 / 709 | 0 | **MATCH** |
| `vendors` / `expenses` | 30 / 501 | 30 / 501 | 0 | **MATCH** |
| `tax_slabs` / `tax_parameters` / `statutory_rates` / `tax_rule_changes` | 14 / 3 / 11 / 0 | 14 / 3 / 11 / 0 | 0 | **MATCH** |
| `performance_reviews` | 1,740 | 1,740 | 0 | **MATCH** |
| **TOTAL (30 tables)** | **195,291** | **195,291** | **0** | **100% RESTORED** |

### 3.4 Think for Yourself (Task 18) — Which One Number Would You Watch Daily to Know the System Is Healthy?
- **The Single Daily Metric:** **`unbalanced_or_unreconciled_difference_inr` (Total Accounting & Sub-Ledger Reconciliation Variance across Checks 1–4, which must always equal `₹0.00`)**, paired with **HTTP 5xx error rate (`0.00%`)** in operational monitoring.
- **Why:** In a payroll and double-entry accounting engine, latency spikes or container restarts are recoverable inconveniences, whereas a single non-zero variance between `journal_lines` Debits vs. Credits (`Check 1`), `payroll_runs.total_net` vs. Ledger `2100` (`Check 2`), Open Invoices vs. Ledger `1100` (`Check 3`), or Unpaid Bills vs. Ledger `2001` (`Check 4`) means a transaction partially committed or corrupted the books. Watching the composite reconciliation variance (`₹0.00`) daily proves that every single HR, payroll, billing, and expense mutation remained atomically balanced.

---

## 4. Task 19 Evidence — Data Exports, Architecture Diagram & Peer Walkthrough Feedback

### 4.1 Export Comparison Table (`/api/v1/exports/*` vs. Official Dataset)

| Export Endpoint | Filter Applied | Exported Rows | Official Dataset Rows | Variance | Formats Verified |
|---|---|---:|---:|---:|---|
| `GET /api/v1/exports/employees` | Full dataset (`from=2012-01-01&to=2026-09-30`) | `745` | `745` | `0` | `csv`, `xlsx`, `json` |
| `GET /api/v1/exports/payroll` | All 18 runs (`2025-04-01` to `2026-09-30`) | **`7,340`** | **`7,340`** | **`0` (`100.00%`)** | `csv`, `xlsx`, `json` |
| `GET /api/v1/exports/payroll?run_id=PR-2026-09` | September 2026 run (`PR-2026-09`) | `444` | `444` | `0` | `csv`, `xlsx`, `json` |
| `GET /api/v1/exports/ledger` | Full 18-month ledger (`2025-04-01` to `2026-09-30`) | `6,784` lines (`2,524` entries) | `6,784` lines (`2,524` entries) | `0` (`₹0.00`) | `csv`, `xlsx`, `json` |
| `GET /api/v1/exports/incremental?since=2026-09-01` | Incremental delta since `2026-09-01` | `1` payroll run (`PR-2026-09`), `136` journal entries, `42` invoices, `24` expenses | Matches September 2026 activity | `0` | `json` |

### 4.2 Peer / Friend README Walkthrough Feedback & Fixes Applied

To test whether a developer who had never seen LedgerForge could start and use the project from `phase-4/README.md` alone, a peer followed the README on a clean environment without assistance. Below are the 3 places they paused and the exact fixes we made:

1. **Feedback 1 — Guessing a Valid Admin Login Email vs. Inactive User `EMP-0001`:**
   - *Where they got stuck:* They tried logging in as `ganesh.murthy@znova-demo.example` (`EMP-0001`), which returned `401 UNAUTHENTICATED` because `EMP-0001` resigned in 2020 (`is_active = False`).
   - *Fix applied:* Pre-filled the active Demo Admin account (`sanjay.kumar@znova-demo.example` / `Zenith#EMP-0099`, `U-0099`) directly in `/ui`, `smoke_test.py`, and copy-paste Example #2 in `README.md`, and added a clear note explaining why `EMP-0001` is inactive.
2. **Feedback 2 — Passing Bearer Token in `curl` Across Multiple Copy-Paste Commands:**
   - *Where they got stuck:* Manually copying the `access_token` string from `/api/v1/auth/login` into subsequent `curl` commands was error-prone.
   - *Fix applied:* Updated the 10 copy-paste examples in `phase-4/README.md` so Example #2 automatically captures `$TOKEN` in a shell variable (`TOKEN=$(curl ...)` / `$TOKEN = ...`) that Examples #3–#10 reuse directly.
3. **Feedback 3 — Cloud Deployment Without Provisioning a Redis Container:**
   - *Where they got stuck:* When deploying only the Docker Web Service + PostgreSQL on Render Free tier, they asked whether omitting Redis would break `/api/v1/health` or `/api/v1/payroll/jobs/bulk-run`.
   - *Fix applied:* Added `REDIS_URL=disabled` support in `app/services/job_service.py` and `render.yaml`, and documented in `README.md` that `REDIS_URL=disabled` cleanly skips Redis DNS lookups and runs background payroll jobs via the built-in thread fallback.

---

## 5. Task 20 Evidence — Final Audit, Final Challenge & Career Reflection

### 5.1 Final Official Checks & Payroll Comparison Output on Live Data

```text
$ docker compose exec -T api python -m scripts.export_csv
$ docker compose exec -T api python verify_ledgerforge.py
PASS  COUNTS     all tables match the sheets
PASS  ORG LINKS  0 broken or self manager links
PASS  DATES      0 rows with end before start
PASS  PAY        0 employees without pay, 0 overlaps, 0 gaps
PASS  MONEY      0 negative amounts, 0 wrong pct_change

$ docker compose exec -T api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
PASS  PAYROLL ROWS   7340/7340 rows match within 0.01 (100.00%, target >= 99.00%)
PASS  RUN TOTALS     18/18 payroll runs match official totals within 1.00

$ docker compose exec -T api python verify_ledgerforge.py checks --data exports/
PASS  CHECK 1 (LEDGER TRIAL BALANCE)  entries=2524, lines=6784, total_debit=5,298,104,813.57, total_credit=5,298,104,813.57, unbalanced_entries=0
PASS  CHECK 2 (PAYROLL -> LEDGER)     18/18 payroll runs reconcile with PAYROLL_RUN journal entries (diff=0.00)
PASS  CHECK 3 (RECEIVABLES -> 1100)   ledger_1100=139,394,278.00, open_invoices_due=139,394,278.00 (62 open), diff=0.00, draft_or_cancelled_posted=0
PASS  CHECK 4 (PAYABLES -> 2001)      ledger_2001=11,646,021.20, unpaid_expenses=11,646,021.20 (23 unpaid), diff=0.00

$ docker compose exec -T api python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
PASS  TRIAL BALANCE  accounts=38  total_debit=1,518,309,423.07  total_credit=1,518,309,423.07  mismatches=0

$ docker compose exec -T api python verify_ledgerforge.py summary --data exports/
SUMMARY  journal lines=6784  total_debit=5,298,104,813.57  total_credit=5,298,104,813.57
SUMMARY  revenue=1,260,930,052.00  expenses=1,036,246,464.42  net_profit=224,683,587.58
SUMMARY  assets=463,762,958.65  liabilities=77,499,607.07  equity=161,579,764.00  current_profit=224,683,587.58
PASS  ASSETS = LIABILITIES + EQUITY + PROFIT  difference=0.00  postings_to_group_accounts=0
```

### 5.2 Final Challenge Notes — Departmental Payroll Cost & Cost-Center Ledger Reconciliation Report (`GET /api/v1/reports/department-payroll-cost`)

- **What I Chose to Build:** For the Task 20 Final Challenge, I designed and built a new **Departmental Payroll Cost & Cost-Center Ledger Reconciliation Report** (`GET /api/v1/reports/department-payroll-cost?month=YYYY-MM` in `app/api/challenge_and_docs.py`).
- **What It Does & Why I Decided on It:**
  - While Check 2 reconciles a monthly payroll run's grand total (`total_employer_cost`) against its `PAYROLL_RUN` journal entry, CFOs and department heads need to see **how much each department (`D00`–`D10`) costs** and verify that the HR payroll items for each department match the General Ledger cost-center debit lines (`5001` Salaries, `5002` Overtime, `5003` Variable Bonus, `5004` Employer PF, `5005` Employer ESI).
  - For any month (e.g. `2026-09`, `PR-2026-09` linked to `JE-002516`), the endpoint aggregates all `444` saved `payroll_items` across all `11` departments, computes each department's headcount, fixed pay, overtime, variable bonus, deductions, net take-home pay, employer PF/ESI, total employer cost (`₹5,55,19,621.87`), percentage share of company payroll, and reconciles each department against `journal_lines.cost_center_department_id` with **`max_department_diff = ₹0.00`** (`reconciled_with_ledger = True`).

### 5.3 Think for Yourself (Task 20 Career Lesson) — Which Part Would You Rebuild Differently With What You Know Now?
> **"If I were rebuilding LedgerForge from Day 1 with what I know now, I would design every bulk state-changing operation (seeding, 18-month payroll processing, and batch PDF generation) around pre-normalized CSV/Arrow streams and database-backed job tables (`background_jobs` in PostgreSQL) rather than parsing multi-sheet Excel workbooks or holding job progress in ephemeral memory."**
- **Why this is a career lesson:** On a developer laptop with 16 GB RAM and local Redis, parsing `.xlsx` files via `openpyxl` and storing job status in memory feels instantaneous. The moment you deploy to a 512 MB RAM cloud container that spins down after 15 minutes of idle traffic, workbook parsing becomes an OOM risk and in-memory job state disappears on container restart. Building for production constraints from Day 1 eliminates the gap between "works on my laptop" and "runs reliably in production."

---

## 6. 5-Minute Live Demo Script & Walkthrough Guide

1. **0:00 – 0:45 | Live Cloud Architecture & Health Check (`/api/v1/health` & `/docs`):**
   - Show [https://ledgerforge-api-tg2d.onrender.com/api/v1/health](https://ledgerforge-api-tg2d.onrender.com/api/v1/health) returning `status: "ok", database: "ok"`.
   - Open [https://ledgerforge-api-tg2d.onrender.com/docs](https://ledgerforge-api-tg2d.onrender.com/docs) on desktop and mobile phone to demonstrate all `/api/v1` endpoints with concrete OpenAPI 3.1 examples.
2. **0:45 – 2:00 | Mobile-Responsive UX Portal Story (`/ui` — Login, 18-Month Queue & Payslip PDF):**
   - Open [https://ledgerforge-api-tg2d.onrender.com/ui](https://ledgerforge-api-tg2d.onrender.com/ui).
   - Sign in as Admin (`sanjay.kumar@znova-demo.example`), click **Run 18-Month Queue Job** (`18/18` months, `7,340` employees processed, Net Pay `₹75,10,18,306.69`), and inspect + download the PDF payslip for `EMP-0002` (`Jatin Jayaraman`, September 2026 Net Pay `₹1,42,600.93`).
3. **2:00 – 3:15 | Double-Entry Ledger Immutability, Financial Statements & Final Challenge Report:**
   - Show Trial Balance (`₹1,51,83,09,423.07`), Profit & Loss (Net Profit `₹22,46,83,587.58`), Balance Sheet (`Assets = Liabilities + Equity + Profit = ₹46,37,62,958.65`, diff `₹0.00`), and the Final Challenge Departmental Payroll Cost Report (`/api/v1/reports/department-payroll-cost?month=2026-09`).
4. **3:15 – 4:15 | Performance (`EXPLAIN ANALYZE`), Caching, Streaming Exports & Tested Backup/Restore:**
   - Show `EXPLAIN ANALYZE` composite index speedups (`3.81x–4.44x`), `35.8x` cached Trial Balance response (`2.18 ms`), `/api/v1/exports/payroll?format=csv` (`7,340` rows), and `python -m scripts.backup_restore` (`195,291 / 195,291` rows restored into a fresh PostgreSQL database).
5. **4:15 – 5:00 | Final Official Verification (`verify_ledgerforge.py` & `152` Passing Tests):**
   - Run `smoke_test.py` against the live Render URL (`6/6 PASS`), `verify_ledgerforge.py checks --data exports/` (`Checks 1–4 PASS`), and `pytest --cov=app` (`152 passed, 92% coverage`).
