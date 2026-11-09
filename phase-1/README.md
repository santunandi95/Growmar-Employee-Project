# LedgerForge: Core Payroll, Accounting & Employee Data Engine...

WorkforceOS · Section 1 · Zenith Nova Technologies Pvt Ltd (fictional, fake data only).
FastAPI + PostgreSQL 16, run with Docker Compose. Status: **Phase 1 (Tasks 1-4)**.

## Run this project in 10 steps
1. Install Git, Docker Desktop (running) and VS Code.
2. `git clone https://github.com/santunandi95/Growmar-Employee-Project.git`
3. `cd Growmar-Employee-Project`
4. `Copy-Item .env.example .env` (Linux/Mac: `cp .env.example .env`). `.env` is never committed.
5. `docker compose up --build` (leave it running; API on port 8000, Postgres on 5432).
6. In a second terminal: `docker compose exec api python -m scripts.seed --reset` (loads the whole company, about 45 s).
7. `docker compose exec api python -m scripts.verify_data` (five integrity checks, all should say PASS).
8. Open http://localhost:8000/docs and call `GET /api/v1/departments` (11 departments).
9. `docker compose exec api pytest -q` (all tests pass).
10. Stop with `docker compose down` (add `-v` to also delete the database).

Details:
- The DB host inside Compose is `db` (the service name), not `localhost`. From your PC use `localhost:5432` (user `wos`, db `ledgerforge`), e.g. in DBeaver.
- Health: http://localhost:8000/api/v1/health

## Load the master dataset
```bash
docker compose exec api python -m scripts.seed --reset      # rebuild schema + load workbook 01
docker compose exec api python -m scripts.seed              # safe to run again: clears and reloads, same counts
docker compose exec api python -m scripts.seed --reset --with-extra   # + 50 Faker employees (seed 2026)
docker compose exec api python -m scripts.export_csv        # exports/employees|salary_structures|attendance.csv
```
The loader runs in **one transaction** (clear every table, then load in foreign-key order: departments, roles, employees, users, assignments, salary components, revisions, structures, ...). If anything fails the transaction rolls back, so there is never a half-loaded table. Row counts are written to [docs/seed-report.md](docs/seed-report.md).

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
- Salary tables (`salary_components`, `salary_revisions`, `salary_structures`) are real models with constraints; the other tables (attendance, leave, tax, holidays, reviews) are still staging tables typed from the sheet columns. Money columns are `NUMERIC(14,2)` and loaded as `Decimal`.
- A salary revision takes effective on the 1st of a month (or the hire date for joining pay), must be later than the latest existing period (else 409), and monthly pay is `annual / 12` split by the guide's rule (BASIC 40%, HRA 50% of basic, CONV 1,600 or 800, MED 1,250 or 0, SPECIAL balance).
- Delete sets `exit_date` (to `DEMO_TODAY`) and `is_active=false`; payroll needs the history. A team list hides people who left unless `include_left=true`.
- The company's `verify_ledgerforge.py` was not in the repository, so `scripts/verify_data.py` implements five equivalent checks (counts, org links, dates, pay periods, money), each explained in its docstring.
- Health reports `redis` and `worker` as `not_configured` until Task 15.
- Python 3.12 is used inside Docker (local PC Python is not required).
