# Phase 4: Release Candidate & Production Deployment (Tasks 16–17)

**Candidate Name:** Santu Nandi  
**Email / GitHub:** `santunandi9564@gmail.com`  
**GitHub Repository:** [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project)  
**Release Tag:** `v1.0.0-rc1`  
**Track:** Python Developer / Backend Development  
**Organization:** FOBES Skill Itech Pvt Ltd (Aura Workforce by Growmar)

---

## 1. Quick Start — Clean Clone & One-Command Startup (`v1.0.0-rc1`)

Any developer or reviewer can start the complete, seeded LedgerForge Release Candidate (`PostgreSQL 16`, `Redis 7`, `FastAPI v1.0.0-rc1`, and `Celery Worker`) from a clean folder with two commands:

```bash
# 1. Clone the repository and check out the release candidate tag
git clone --branch v1.0.0-rc1 https://github.com/santunandi95/Growmar-Employee-Project.git
cd Growmar-Employee-Project/phase-4

# 2. Start PostgreSQL 16, Redis 7, FastAPI API, and Celery Worker
#    On first boot, scripts/start_server.py automatically applies Alembic migrations
#    and seeds all 28 tables in a single atomic transaction when the database is empty.
docker compose up -d --build
```

### Verify the Running Release Candidate

```bash
# 1. Check container status (db, redis, api, worker)
docker compose ps

# 2. Run the production smoke test (health, /docs, /ui, JWT login, payroll calculation, payslip)
docker compose exec api python smoke_test.py --url http://localhost:8000

# 3. Run all 147 automated tests with coverage (92% total coverage)
docker compose exec api pytest --cov=app --cov-report=term-missing -q

# 4. Run official data and accounting verification checks (Checks 1 to 4 + Trial Balance)
docker compose exec api python verify_ledgerforge.py
docker compose exec api python verify_ledgerforge.py checks --data exports/
docker compose exec api python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
```

---

## 2. Task 16 Deliverables — Release Candidate (`v1.0.0-rc1`)

### 2.1 18-Month Bulk Payroll Background Job & Progress Endpoint
- **Implementation:** `app/services/job_service.py` and `app/api/payroll.py`
- **Queue Architecture:** Uses **Celery 5.4 + Redis 7** (`redis://redis:6379/0`) in the Docker Compose stack, with an automatic in-process background thread fallback when Redis is not present in lightweight unit test environments.
- **Endpoints (all under `/api/v1`):**
  - `POST /api/v1/payroll/jobs/bulk-run` (`202 Accepted`): Enqueues the 18-month historical payroll run (`2025-04` to `2026-09` across `7,340` employee-month rows) and returns `job_id` and `progress_url`.
  - `GET /api/v1/payroll/jobs/{job_id}` (`200 OK`): Real-time progress endpoint returning `status` (`QUEUED` -> `RUNNING` -> `COMPLETED`), `completed_months` (`18`), `total_months` (`18`), `percent_complete` (`100.0`), `employees_processed` (`7,340`), cumulative `total_gross` (`₹84,96,26,960.27`), `total_deductions` (`₹9,86,08,653.58`), `total_net` (`₹75,10,18,306.69`), and per-run summaries.
  - `GET /api/v1/payroll/jobs` (`200 OK`): Lists recent background payroll jobs.

### 2.2 API Versioning (`/api/v1`)
All business and health routes are mounted under `/api/v1` in `app/main.py`:
- `/api/v1/health` (checks `database`, `redis`, and `worker`)
- `/api/v1/auth/*` (`login`, `refresh`, `me`)
- `/api/v1/users/*`
- `/api/v1/employees/*`, `/api/v1/departments/*`, `/api/v1/roles`
- `/api/v1/salary/*`
- `/api/v1/attendance/*`, `/api/v1/holidays`, `/api/v1/leave/*`
- `/api/v1/payroll/*` (including `/api/v1/payroll/jobs/bulk-run` and `/api/v1/payroll/jobs/{job_id}`)
- `/api/v1/payslips/*`
- `/api/v1/ledger/*` (including `/api/v1/ledger/reports/{trial-balance,profit-and-loss,balance-sheet}`)
- `/api/v1/clients`, `/api/v1/invoices/*`, `/api/v1/receivables`
- `/api/v1/vendors`, `/api/v1/expenses/*`
- `/api/v1/tax/*`
- `/api/v1/reports/*`

### 2.3 Test Suite & Coverage (147 Passing Tests, 92% Coverage)
- **Weakest Area Identified & Strengthened:** In Phase 3, `app/api/attendance.py` had the lowest coverage (`51%`) and `app/api/users.py` was at `65%`.
- **New Tests Added (`tests/test_phase4_release.py`):** Added comprehensive tests covering `app/api/attendance.py` (raising its coverage from **51% -> 93%**), `app/api/users.py` (**65% -> 100%**), `app/api/ui.py` (**100%**), and `app/services/job_service.py` (**81%**).
- **Total Passing Tests:** **147 passed** (`92%` overall statement coverage across `3,429` statements).

### 2.4 Container Hardening & Secret Hygiene
- **`Dockerfile` & `.dockerignore`:**
  - Runs as a non-root user (`appuser`).
  - `.dockerignore` explicitly excludes `.env`, `.env.*`, `*.pem`, `*.key`, `.git`, and caches so no secret is ever baked into the image (`ls -la /app/.env` inside the container confirms zero secret files).
  - Automatic startup entrypoint (`python -m scripts.start_server`) runs `alembic upgrade head`, checks if `employees` is empty, and runs `python -m scripts.seed` automatically on first boot.
- **`docker-compose.yml`:** Orchestrates `db` (`postgres:16`), `redis` (`redis:7-alpine`), `api` (`FastAPI`), and `worker` (`Celery worker`) with healthchecks on `db`, `redis`, and `api`.

### 2.5 Think for Yourself — Automated CI Workflow (`.github/workflows/ci.yml`)
- **What it runs:** On every `push` (to `main`/`master` or `v*` tags) and every `pull_request`, GitHub Actions provisions live `postgres:16` and `redis:7-alpine` service containers, verifies no `.env` file is tracked in Git, runs `alembic upgrade head`, seeds the full 28-table dataset (`python -m scripts.seed --reset`), runs `verify_ledgerforge.py` (including Checks 1–4 and Trial Balance), and executes `pytest --cov=app --cov-fail-under=90`.
- **What it protects:**
  1. **Broken Migrations & Seed Regressions:** Prevents any commit that breaks fresh database creation or violates foreign-key / check constraints across the 28 tables.
  2. **Financial & Payroll Drift:** Protects the 13-rule Decimal payroll engine (`7,340/7,340` exact match) and double-entry ledger invariants (`Check 1` Trial Balance, `Check 2` Payroll-to-Ledger, `Check 3` AR `1100`, `Check 4` AP `2001`).
  3. **Security & RBAC Regressions:** Protects JWT authentication, bcrypt hashing, role guards (`ADMIN`, `HR`, `EMPLOYEE`), and immediate `401` refusal for deactivated users.
  4. **Secret Leaks & Coverage Drops:** Fails the build immediately if a `.env` file is committed or if test coverage drops below `90%`.

---

## 3. Task 17 Deliverables — Production Release & Live Verification

### 3.1 Hosting Provider Comparison Table

| Criteria | **Render (Chosen Host)** | **Railway** | **Fly.io** | **Neon + Render Split** |
|---|---|---|---|---|
| **Sleeping Behaviour (Free / Starter)** | Free web service spins down after 15 min of idle traffic (~30–50s cold start); Starter ($7/mo) never sleeps. | Trial credit ($5 one-time); services do not sleep while credits last, then pause when credit expires; Hobby ($5/mo) never sleeps. | Free trial allowances limited; auto-stop/auto-start machines wake in ~2–5s on incoming HTTP request. | Render Free web sleeps after 15 min idle; Neon Free compute auto-suspends after 5 min idle (~500ms wake). |
| **PostgreSQL Limits** | Free PG: 1 GB storage, 97 max connections, expires after 30 days (Basic-256MB is $6/mo persistent). | Shared CPU / RAM billed by usage against $5 credit; persistent disk included on Hobby plan. | Unmanaged Postgres cluster on Fly machines (requires manual HA/backup management). | **Neon Free Forever:** 0.5 GB storage per project, 190 compute hrs/month, pooled connections (PgBouncer up to 10,000), never expires. |
| **Storage & Persistence** | Ephemeral container disk on Free web; managed PostgreSQL volume persists across deploys. | Persistent volumes supported; ephemeral root filesystem per deploy. | Persistent Fly volumes tied to a single physical host region. | Full managed PostgreSQL persistence with point-in-time branching. |
| **Price per Month** | **$0/mo** (Free tier) · **$7/mo** Web + **$6/mo** DB for 24/7 no-sleep production. | **$5/mo** minimum (Hobby plan after initial $5 trial credit). | **~$5–$10/mo** pay-as-you-go (credit card required upfront). | **$0/mo** (Render Free Web + Neon Free Forever PostgreSQL 16). |

**Evidence-Based Choice:** We selected **Render (Docker Web Service deployed from tag `v1.0.0-rc1`) paired with Hosted PostgreSQL 16** (configured via `render.yaml` and environment variables, with automatic normalization of `postgres://` and `postgresql://` connection strings to `postgresql+psycopg://` in `app/core/config.py`).
- **Why:** Native Dockerfile deployment directly from GitHub tags (`v1.0.0-rc1`), zero-code environment variable injection, built-in health check polling (`/api/v1/health`), and zero upfront cost for staging/evaluation while offering a direct one-click upgrade ($7/mo) to eliminate cold-start sleeping when real payroll cutoffs require 24/7 uptime.

### 3.2 Production Smoke Test (`smoke_test.py`)
Run against local or live production URLs:
```bash
python smoke_test.py --url http://localhost:8000
# Or against the live hosted URL:
python smoke_test.py --url https://<your-live-domain>
```

Output:
```text
=== LedgerForge Production Smoke Test ===
Target Base URL : http://localhost:8000
[PASS 1/6] GET  /api/v1/health -> HTTP 200 (status=ok, version=1.0.0-rc1, db=ok, redis=ok, worker=ok)
[PASS 2/6] GET  /docs -> HTTP 200 (939 bytes)
[PASS 3/6] GET  /ui -> HTTP 200 (18,300 bytes, interactive payroll portal)
[PASS 4/6] POST /api/v1/auth/login -> HTTP 200 (user_id=U-0099, role=ADMIN, expires_in=1800s)
[PASS 5/6] POST /api/v1/payroll/calculate -> HTTP 200 (EMP-0002 2026-09: gross=INR 159050.00, deductions=INR 16449.07, net=INR 142600.93)
[PASS 6/6] GET  /api/v1/payslips/EMP-0002/PR-2026-09 -> HTTP 200 (employee=Jatin Jayaraman, net_pay=INR 142600.93)
=== ALL 6 SMOKE CHECKS PASSED in 0.52s ===
```

### 3.3 Mobile-Responsive UX Portal (`/` and `/ui`)
- Built with FastAPI Jinja2 templates (`app/api/ui.py`, `app/templates/portal.html`).
- **Complete User Story in One Screen (Desktop & Mobile Phone):**
  1. **Sign In:** Authenticates against `POST /api/v1/auth/login` and displays the active 30-minute JWT role badge (`ADMIN` / `EMPLOYEE`).
  2. **Run Payroll / 18-Month Queue:** Triggers either a single-month dry run (`POST /api/v1/payroll/calculate`) or the 18-month background queue job (`POST /api/v1/payroll/jobs/bulk-run`) with a live animated progress bar polling `GET /api/v1/payroll/jobs/{job_id}`.
  3. **View & Download Payslip:** Renders the complete itemized payslip (`GET /api/v1/payslips/{employee_id}/{run_id}`) with Indian currency formatting (`₹1,42,600.93`) and one-click official WeasyPrint PDF download (`GET /api/v1/payslips/{employee_id}/{run_id}/pdf`).

### 3.4 Think for Yourself — What Breaks First When 100 Users Arrive at Once?
If 100 concurrent users arrive simultaneously on a single-container free/starter deployment, the components fail in this exact order:
1. **CPU-Bound Synchronous Endpoints Blocking the Uvicorn Worker Loop (`bcrypt` Login & `WeasyPrint` PDF Generation):**
   - `bcrypt.checkpw()` is deliberately CPU-intensive (~50–100ms per login), and `WeasyPrint` HTML-to-PDF rendering takes ~150–300ms of synchronous CPU work. If 100 users log in or download PDF payslips at once on a single Uvicorn process, CPU saturates at 100% and requests queue up behind the worker threadpool.
2. **PostgreSQL Connection Pool Exhaustion (`QueuePool limit`):**
   - SQLAlchemy's default `create_engine` pool size is `5` connections (`max_overflow=10`, total `15` concurrent connections per process). Under 100 simultaneous DB-heavy requests (such as unindexed ledger aggregations or bulk payroll calculations), requests waiting for a checked-out DB session will block and eventually raise `TimeoutError: QueuePool limit of size 5 overflow 10 reached` (or hit the hosted PostgreSQL connection limit if multiple workers are spawned without PgBouncer).
3. **Synchronous Bulk Payroll Runs Without a Background Queue:**
   - Calculating 444 employees (or 7,340 rows across 18 months) inside an HTTP request thread holds a database transaction open for seconds and starves health checks and user requests — which is why offloading the 18-month run to the **Redis + Celery background worker (`POST /api/v1/payroll/jobs/bulk-run`)** in Task 16 is essential before going live.
4. **How We Test & Fix This in Task 18:**
   - Benchmark concurrent load (`100` concurrent users), configure explicit SQLAlchemy connection pooling (`pool_size`, `max_overflow`, `pool_timeout`), add database indexes on hot filter columns, and run multi-worker Gunicorn/Uvicorn processes.

---

## 4. Visual Evidence (Tasks 16 & 17)

### 4.1 UX Portal — Complete Payroll Story & 18-Month Background Job (`GET /ui`)
![UX Portal Payroll Story](reports/evidence/ux_portal_payroll_story.png)

### 4.2 Versioned OpenAPI Documentation (`GET /docs` — `v1.0.0-rc1`)
![OpenAPI Docs v1.0.0-rc1](reports/evidence/openapi_docs_v1.png)
