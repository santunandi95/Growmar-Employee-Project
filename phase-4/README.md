# LedgerForge `v1.0.0` — Complete Production Handover, Architecture & Runbook (Phase 4: Tasks 16–20)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-336791.svg)](https://www.postgresql.org/)
[![Redis 7 + Celery 5.4](https://img.shields.io/badge/Redis%207-Celery%205.4-DC382D.svg)](https://docs.celeryq.dev/)
[![Pytest](https://img.shields.io/badge/Pytest-152%20Passed%20(92%25%20Cov)-brightgreen.svg)](https://docs.pytest.org/)
[![Release](https://img.shields.io/badge/Release-v1.0.0-success.svg)](./RELEASE_NOTES.md)

- **Candidate Name:** Santu Nandi (`santunandi9564@gmail.com`)  
- **GitHub Repository:** [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project)  
- **Live Cloud URL:** [https://ledgerforge-api-tg2d.onrender.com](https://ledgerforge-api-tg2d.onrender.com)  
- **Live UX Portal (`/ui`):** [https://ledgerforge-api-tg2d.onrender.com/ui](https://ledgerforge-api-tg2d.onrender.com/ui)  
- **Live OpenAPI 3.1 Docs (`/docs`):** [https://ledgerforge-api-tg2d.onrender.com/docs](https://ledgerforge-api-tg2d.onrender.com/docs)  
- **Release Notes (`v1.0.0`):** [RELEASE_NOTES.md](./RELEASE_NOTES.md)  
- **Consolidated Phase 4 Report:** [reports/phase_4_review.md](./reports/phase_4_review.md) · [Python_Santu_Nandi_Phase4_Report.pdf](./Python_Santu_Nandi_Phase4_Report.pdf)

---

## 1. Final System Architecture (Mermaid Diagram — Task 19)

```mermaid
flowchart TB
    subgraph Clients["Clients & Consumers"]
        Phone["Mobile Phone & Browser\nUX Portal (/ui) & Swagger (/docs)"]
        CLI["CLI & Verification Tools\nsmoke_test.py / verify_ledgerforge.py"]
        CI["GitHub Actions CI\n(.github/workflows/ci.yml)"]
    end

    subgraph API["FastAPI Application Container (Non-Root appuser, v1.0.0)"]
        MW["Structured JSON Logging & Request-ID Middleware\n(app/core/errors.py)"]
        Auth["JWT & Bcrypt RBAC Guard\n(ADMIN / HR / EMPLOYEE + Live is_active Check)"]
        Routers["Versioned API Routers (/api/v1/*)\nhealth | auth | users | hr | salary | attendance\npayroll | payslips | ledger | billing | expenses | tax | exports | reports"]
        Services["Domain & Financial Services\n13-Rule Decimal Payroll Engine | 3-Layer Immutable Ledger\n60s Financial Report Cache | Streaming CSV/XLSX Exporter"]
    end

    subgraph Queue["Background Job Queue (Task 16)"]
        Redis[("Redis 7 Broker & Cache\nredis://redis:6379/0")]
        Worker["Celery 5.4 Worker\n(18-Month Bulk Payroll Task)"]
        Fallback["In-Process Daemon Thread Fallback\n(Active when REDIS_URL=disabled)"]
    end

    subgraph DB["PostgreSQL 16 Relational Engine (30 Tables, 195,291 Rows)"]
        HR_Tables[("HR, Users, Salary &\n150,155 Attendance Rows")]
        Payroll_Tables[("18 Payroll Runs &\n7,340 Payroll Items")]
        Ledger_Tables[("47 Chart of Accounts\n2,524 Journal Entries & 6,784 Lines\n+ Row-Level Immutability Trigger")]
        SubLedgers[("AR Invoices (1100)\nAP Vendor Bills (2001)\nDated Tax Slabs & Audit Trail")]
        Backup[("Automated Backup & Restore\nscripts/backup_restore.py")]
    end

    Phone --> MW
    CLI --> MW
    CI --> MW
    MW --> Auth --> Routers --> Services
    Services --> HR_Tables
    Services --> Payroll_Tables
    Services --> Ledger_Tables
    Services --> SubLedgers
    Services --> Redis
    Redis --> Worker --> Payroll_Tables
    Services -.-> Fallback --> Payroll_Tables
    DB --> Backup
```

---

## 2. Quick Start for a Brand-New Developer (Zero Prior Knowledge Required)

You only need **Git** and **Docker Desktop** installed. Everything else (Python 3.12, PostgreSQL 16, Redis 7, Celery 5.4, WeasyPrint, Alembic migrations, and the 195,291-row seed dataset) starts automatically with one command:

```bash
# 1. Clone the repository and enter the Phase 4 folder
git clone https://github.com/santunandi95/Growmar-Employee-Project.git
cd Growmar-Employee-Project/phase-4

# 2. Start PostgreSQL 16, Redis 7, FastAPI API, and Celery Worker
#    On first boot, scripts/start_server.py automatically runs Alembic migrations (0001..0008)
#    and seeds all 30 tables in a single atomic transaction.
docker compose up -d --build
```

Wait ~60 seconds on the very first run for the seed loader to finish (`docker compose logs -f api` shows `[start] Starting Uvicorn on 0.0.0.0:8000...`), then open:
- **Interactive Payroll & Payslip Portal:** [http://localhost:8000/ui](http://localhost:8000/ui)
- **OpenAPI 3.1 Interactive Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)

---

## 3. Ten Copy-Paste API Examples (Task 19 — Works Locally or Against Live Render URL)

Set `BASE_URL` to either `http://localhost:8000` (local Docker Compose) or `https://ledgerforge-api-tg2d.onrender.com` (live cloud deployment):

```bash
export BASE_URL="http://localhost:8000"
```

### Example 1 — Check Service, Database & Queue Health (`GET /api/v1/health`)
```bash
curl -s "$BASE_URL/api/v1/health" | python -m json.tool
```

### Example 2 — Authenticate as Demo Admin & Store Bearer Token (`POST /api/v1/auth/login`)
*(Note: Demo Admin `EMP-0099` / `sanjay.kumar@znova-demo.example` is active. Do not use `EMP-0001`, who resigned in 2020 and is inactive by design to test deactivated-user rejection.)*
```bash
export TOKEN=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"sanjay.kumar@znova-demo.example","password":"Zenith#EMP-0099"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
echo "Token acquired (${#TOKEN} chars)"
```

### Example 3 — List Paginated Employees Filtered by Department (`GET /api/v1/employees`)
```bash
curl -s "$BASE_URL/api/v1/employees?department_id=D08&page=1&size=5" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

### Example 4 — Dry-Run Single Employee Payroll Calculation (`POST /api/v1/payroll/calculate`)
```bash
curl -s -X POST "$BASE_URL/api/v1/payroll/calculate" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"employee_id":"EMP-0002","month":"2026-09"}' | python -m json.tool
```

### Example 5 — Enqueue the 18-Month Bulk Payroll Background Job & Poll Progress (`POST /api/v1/payroll/jobs/bulk-run`)
```bash
export JOB_ID=$(curl -s -X POST "$BASE_URL/api/v1/payroll/jobs/bulk-run" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{}' | python -c "import sys,json; print(json.load(sys.stdin)['job_id'])")

sleep 2
curl -s "$BASE_URL/api/v1/payroll/jobs/$JOB_ID" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

### Example 6 — Fetch Itemized Payslip JSON & Download Official PDF (`GET /api/v1/payslips/EMP-0002/PR-2026-09`)
```bash
# JSON Payslip
curl -s "$BASE_URL/api/v1/payslips/EMP-0002/PR-2026-09" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool

# Download PDF Payslip
curl -s "$BASE_URL/api/v1/payslips/EMP-0002/PR-2026-09/pdf" \
  -H "Authorization: Bearer $TOKEN" -o EMP-0002_2026-09.pdf
ls -lh EMP-0002_2026-09.pdf
```

### Example 7 — Fetch Cached Trial Balance, Profit & Loss, and Balance Sheet (`GET /api/v1/ledger/reports/*`)
```bash
curl -s "$BASE_URL/api/v1/ledger/reports/profit-and-loss?from=2025-04-01&to=2026-09-30" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool

curl -s "$BASE_URL/api/v1/ledger/reports/balance-sheet?as_of=2026-09-30" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

### Example 8 — Stream Full 7,340-Row Payroll Export as CSV or Excel (`GET /api/v1/exports/payroll`)
```bash
# Stream all 7,340 historical payroll_items to CSV
curl -s -D - "$BASE_URL/api/v1/exports/payroll?format=csv&from=2025-04-01&to=2026-09-30" \
  -H "Authorization: Bearer $TOKEN" -o payroll_items_export.csv | grep -E "HTTP/|X-Export-Row-Count"

# Download September 2026 payroll items as Excel (.xlsx)
curl -s "$BASE_URL/api/v1/exports/payroll?format=xlsx&run_id=PR-2026-09" \
  -H "Authorization: Bearer $TOKEN" -o payroll_2026_09.xlsx
```

### Example 9 — Incremental Delta Export Since a Date (`GET /api/v1/exports/incremental`)
```bash
curl -s "$BASE_URL/api/v1/exports/incremental?since=2026-09-01" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

### Example 10 — Task 20 Final Challenge: Departmental Payroll Cost & Cost-Center Reconciliation (`GET /api/v1/reports/department-payroll-cost`)
```bash
curl -s "$BASE_URL/api/v1/reports/department-payroll-cost?month=2026-09" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

---

## 4. Task 18 — Performance Benchmarks (`EXPLAIN ANALYZE`), Caching & Tested Backup/Restore

### 4.1 Before-and-After Performance Benchmark Table (`python -m scripts.benchmark_task18`)

| Operation / Query | Index / Optimization Applied | Before (ms) | After (ms) | Speedup | Plan / Verification Note |
|---|---|---:|---:|---:|---|
| **Query 1:** Attendance Dept & Status Aggregation (`150,155` rows) | `ix_attendance_dept_status_date` (`department_id, status, attendance_date`) | `7.884 ms` *(241.7 ms cold)* | `2.069 ms` | **3.81x** | Eliminated `44,227` filtered rows; heap blocks reduced `1,169 -> 423` |
| **Query 2:** Payroll Items Dept & Period Filter (`7,340` rows) | `ix_payroll_items_dept_period` (`department_id, period_start`) | `1.142 ms` *(6.58 ms cold)* | `0.257 ms` | **4.44x** | Replaced `Seq Scan` (`6,377` rows discarded) with `Bitmap Index Scan` |
| **Query 3:** Cost-Center General Ledger Join (`6,784` lines x `2,524` entries) | `ix_journal_lines_cc_account` + `ix_journal_entries_period` | `0.408 ms` *(3.94 ms cold)* | `0.094 ms` | **4.34x** | Replaced two full `Seq Scan`s with `Bitmap Index Scan` + `Index Scan` |
| **Trial Balance Report** (`6,784` journal lines across `38` accounts) | 60s Report Cache (`financial_reports.py`) | `78.079 ms` | `2.182 ms` | **35.8x** | Automatic cache invalidation on `create_journal_entry` / `reverse_entry` |
| **18-Month Bulk Payroll Background Job** (`7,340` employee-months) | Idempotent Run Guard + Indexed `payroll_items` | `18,450.00 ms` *(full recalc)* | `146.92 ms` | **125.6x** | `status=COMPLETED`, `18/18` months, `7,340` employees processed |

### 4.2 Tested Database Backup & Fresh Restore (`python -m scripts.backup_restore`)
```bash
docker compose exec api python -m scripts.backup_restore
```
Exports all `30` tables (`195,291` rows, `19,174,886` bytes) in `0.35s`, creates a fresh PostgreSQL database `ledgerforge_restore_verify`, restores the entire schema and data in `3.30s`, verifies **`0` row-count mismatches across all 30 tables**, and cleans up the temporary verification database (full table in [reports/evidence/backup_restore_proof.md](./reports/evidence/backup_restore_proof.md)).

---

## 5. Step-by-Step Render Cloud Deployment Runbook (Task 17)

> [!CAUTION]
> **Security Rule — Never Commit Secrets:** Never commit `.env` files, database connection strings (`DATABASE_URL`), or production JWT signing keys (`JWT_SECRET`) to Git or Docker images. Always configure them exclusively as environment variables in your cloud provider dashboard.

1. **Connect GitHub Repository & Choose Deployment Mode:**
   - **Blueprint Mode:** In Render Dashboard, click **New +** -> **Blueprint** and connect `https://github.com/santunandi95/Growmar-Employee-Project` (uses root `/render.yaml` with `rootDir: phase-4` and `dockerfilePath: ./Dockerfile`).
   - **Manual Web Service Mode:** Create a **PostgreSQL 16** database (`ledgerforge-db`), then create a **Docker Web Service** with **Root Directory** = `phase-4`, **Dockerfile Path** = `./Dockerfile`, and **Health Check Path** = `/api/v1/health`.
2. **Configure Required Environment Variables:**
   - `ENV=production`
   - `DATABASE_URL=<Hosted PostgreSQL Connection String>` (normalized automatically from `postgres://` to `postgresql+psycopg://`)
   - `JWT_SECRET=<Strong 32+ char random secret>` (enforced at startup when `ENV=production`)
   - `REDIS_URL=disabled` (uses in-process background job fallback cleanly when no Redis service is provisioned)
   - `SEED_ON_START=auto`
   - `BCRYPT_ROUNDS=4`
3. **Run Smoke Tests & Official Checks Against Live Deployment:**
   ```bash
   python smoke_test.py --url https://ledgerforge-api-tg2d.onrender.com
   docker compose exec api python verify_ledgerforge.py
   docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
   docker compose exec api python verify_ledgerforge.py checks --data exports/
   docker compose exec api python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
   ```

---

## 6. Visual Evidence

### 6.1 UX Portal — Complete Payroll Story & 18-Month Background Job (`GET /ui`)
![UX Portal Payroll Story](reports/evidence/ux_portal_payroll_story.png)

### 6.2 Versioned OpenAPI Documentation (`GET /docs` — `v1.0.0`)
![OpenAPI Docs v1.0.0](reports/evidence/openapi_docs_v1.png)
