# LedgerForge: Core Payroll, Accounting & Employee Data Engine

WorkforceOS · Section 1 · Zenith Nova Technologies Pvt Ltd (fictional, fake data only).
FastAPI + PostgreSQL 16, run with Docker Compose. Status: **Phase 2 (Tasks 6-7 complete: Attendance, Leave & Payroll Engine)**.

## Run this project in 10 steps
1. Install Git, Docker Desktop (running) and VS Code.
2. `git clone https://github.com/santunandi95/Growmar-Employee-Project.git`
3. `cd Growmar-Employee-Project`
4. `Copy-Item .env.example .env` (Linux/Mac: `cp .env.example .env`). `.env` is never committed.
5. `docker compose up --build` (leave it running; API on port 8000, Postgres on 5432).
6. In a second terminal: `docker compose exec api python -m scripts.seed --reset` (loads the whole company, ~41 s).
7. `docker compose exec api python -m scripts.verify_data` (five integrity checks, all should say PASS).
8. Open http://localhost:8000/docs and call `GET /api/v1/departments` (11 departments).
9. `docker compose exec api pytest -q` (all 94 tests pass).
10. Stop with `docker compose down` (add `-v` to also delete the database).

Details:
- The DB host inside Compose is `db` (the service name), not `localhost`. From your PC use `localhost:5432` (user `wos`, db `ledgerforge`), e.g. in DBeaver.
- Health: http://localhost:8000/api/v1/health

## Load the master dataset
```bash
docker compose exec api python -m scripts.seed --reset      # rebuild schema + load workbook 01
docker compose exec api python -m scripts.seed              # safe to run again: clears and reloads, same counts
docker compose exec api python -m scripts.seed --reset --with-extra   # + 50 Faker employees (seed 2026)
docker compose exec api python -m scripts.run_payroll_history         # checks 7,340 historical rows (99.99% match)
```
The loader runs in **one transaction** (clear every table, then load in foreign-key order: departments, roles, employees, users, assignments, salary components, revisions, structures, holidays, leave types, leave requests, leave balances, attendance, payroll runs, adjustments, ...). If anything fails the transaction rolls back, so there is never a half-loaded table. Row counts are written to [docs/seed-report.md](docs/seed-report.md).

## Tests
```bash
docker compose exec api pytest -v
```
All **94 unit and integration tests** pass, covering:
- Health and docs endpoints (`tests/test_health.py`)
- Database models and constraints (`tests/test_models.py`)
- Employee REST APIs, pagination, filters, soft delete (`tests/test_employees_api.py`, `tests/test_employees_extra.py`)
- Salary split rules, boundary dates, revisions, gaps/overlaps (`tests/test_salary.py`)
- Attendance monthly summary, hand counts for 3 employees, leave state flows, weekend/holiday exclusion (`tests/test_attendance.py`)
- Payroll calculation rules (Rules 1-13 individual unit tests + proration + tax marginal relief) (`tests/test_payroll_engine.py`)

## Handoff package
- [API contract (v1)](docs/api-contract.md)
- [Sample employee data (10 records)](scripts/sample_employees.json)
- [ER diagram](docs/er-diagram.md)
- [Seed report](docs/seed-report.md)
- [Payroll mismatch log](reports/payroll_mismatch_log.md) (99.99% exact match over 7,340 rows)
- [Historical payroll check evidence](reports/evidence/payroll_check.csv)

## Layout
`app/{api,services,models,schemas,core}` layered code · `migrations/` Alembic · `scripts/` seed and export · `tests/` · `docs/` · `reports/`

## Settings
All settings come from environment variables (see `.env.example`): `ENV`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`, `DEMO_TODAY`, `SEED_ON_START`. `.env` is never committed.

## Data sources
Workbook 01 is the master dataset (fictional). Faker (`scripts/extra_fake.py`, `Faker.seed(2026)`) adds 50 optional extra employees, kept in `data/extra/`.

## Assumptions
- **Missing check-out rule (Task 6):** Attendance records flagged with `data_quality_flag = 'MISSING_CHECKOUT'` are treated as full-day `PRESENT` for payroll calculations. This is the simplest sensible choice and avoids penalising employees when biometric devices fail to register a logout.
- **Half-day leave design sketch (Task 6):**
  - Schema change: Add `half_day_period: ENUM('FIRST_HALF', 'SECOND_HALF', 'FULL')` to `leave_requests` and `attendance`.
  - Day count: `days` column becomes `NUMERIC(4, 1)` where half-day records deduct `0.5` days.
  - Balance validation: `balance >= 0.5`.
  - LOP calculation: `lop_days = count(ABSENT_LOP) + count(UNPAID_LEAVE) + 0.5 * count(HALF_DAY_UNPAID)`.
- **Leave state flow (Task 6):** Requests begin in `pending` and move to `approved`, `rejected`, or `cancelled`. Approvers must not be the applicant (`requester != approver`). Leave applications automatically skip weekends and public holidays when counting days.
- **Payroll Rules (Task 7):**
  - Fixed components are prorated strictly on a calendar-day basis: `round_half_up(monthly × payable_days / calendar_days, 2)`.
  - Overtime applies only to roles where `overtime_eligible = 'Y'`, capped at 50 hours/month, paid at `2 × (monthly_fixed_gross / 208)`. Role is determined from `employee_assignments` active on the period start.
  - Permanent employees with `monthly_fixed_gross <= 21,000` receive statutory ESI (0.75% employee, 3.25% employer).
  - Variable pay TDS is computed on the incremental annual bracket: `annual_tax(annual_fixed + variable_pay) - annual_tax(annual_fixed)`.
  - Safety cap ensures total deductions never exceed 85% of gross pay; excess is trimmed from TDS after setting other recoveries to zero.
- **Delete sets exit_date** (to `DEMO_TODAY`) and `is_active=false`; payroll preserves all history.
- **Python 3.12** is used inside Docker (local PC Python is not required).
