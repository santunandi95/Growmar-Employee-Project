# LedgerForge: Core Payroll, Accounting & Employee Data Engine

WorkforceOS · Section 1 · Zenith Nova Technologies Pvt Ltd (fictional, fake data only).
FastAPI + PostgreSQL 16, run with Docker Compose. Status: **Phase 1 (Tasks 1-4)**.

## Run (one command)
```bash
cp .env.example .env            # Windows PowerShell: Copy-Item .env.example .env
docker compose up --build       # API on http://localhost:8000, Postgres on localhost:5432
```
- Interactive docs: http://localhost:8000/docs
- Health: http://localhost:8000/api/v1/health
- The DB host inside Compose is `db` (the service name), not `localhost`. From your PC use `localhost:5432` (user `wos`, db `ledgerforge`), e.g. in DBeaver.

## Load the master dataset
```bash
docker compose exec api python -m scripts.seed --reset      # rebuild schema + load workbook 01 (safe to re-run)
docker compose exec api python -m scripts.seed --reset --with-extra   # + 50 Faker employees (seed 2026)
docker compose exec api python -m scripts.export_csv        # exports/employees|salary_structures|attendance.csv
```
Row counts after seeding are written to [docs/seed-report.md](docs/seed-report.md). Re-running without `--reset` adds nothing (`ON CONFLICT DO NOTHING`).

## Tests
```bash
docker compose exec api pytest -q
```
Tests use a throw-away database `ledgerforge_test`; your data is untouched.

## Handoff package
- [API contract (draft v1)](docs/api-contract.md)
- [Sample employee data (10 records)](scripts/sample_employees.json)
- [ER diagram](docs/er-diagram.md)
- Master dataset: `data/seed/01_LedgerForge_Python_Master_Dataset.xlsx`, loaded by `scripts/seed.py`
- [Seed report](docs/seed-report.md), CSV files in `exports/`

## Layout
`app/{api,services,models,schemas,core}` layered code · `migrations/` Alembic · `scripts/` seed and export · `tests/` · `docs/`

## Settings
All settings come from environment variables (see `.env.example`): `ENV`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`, `DEMO_TODAY`, `SEED_ON_START`. `.env` is never committed.

## Data sources
Workbook 01 is the master dataset (fictional). Faker (`scripts/extra_fake.py`, `Faker.seed(2026)`) adds 50 optional extra employees, kept in `data/extra/`. No Kaggle dataset was used (optional per the guide).

## Assumptions
- **One current role per person**; history is in `employee_assignments` (see [ER diagram](docs/er-diagram.md)).
- `is_active` for seeded employees = no `exit_date`. Employee ids for Faker extras start at `EMP-9001` so they never clash.
- Seeded users get password `Zenith#<employee_id>` hashed with bcrypt (10 rounds, `BCRYPT_ROUNDS` to change). Login arrives in Task 5; endpoints are open until then.
- Tables beyond the core HR model (salary, attendance, leave, tax, holidays, etc.) are loaded as staging tables typed from the sheet columns; Tasks 6-8 and 17 will give them full models and constraints. Money columns are `NUMERIC(14,2)` and loaded as `Decimal`.
- Health reports `redis` and `worker` as `not_configured` until Task 15.
- Python 3.12 is used inside Docker (local PC Python is not required).
