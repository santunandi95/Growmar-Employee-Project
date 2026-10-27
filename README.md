# LedgerForge: Core Payroll, Accounting & Employee Data Engine

WorkforceOS · Section 1 · Zenith Nova Technologies Pvt Ltd (fictional, fake data only).
FastAPI + PostgreSQL 16, run with Docker Compose. Status: **Phase 2 (Tasks 6–7 complete: Attendance, Leave & Payroll Engine)**.

## Run this project in 10 steps
1. Install Git, Docker Desktop (running) and VS Code.
2. `git clone https://github.com/santunandi95/Growmar-Employee-Project.git`
3. `cd Growmar-Employee-Project`
4. `Copy-Item .env.example .env` (Linux/Mac: `cp .env.example .env`). `.env` is never committed.
5. `docker compose up --build` (leave it running; API on port 8000, Postgres on 5432).
6. In a second terminal: `docker compose exec api python -m scripts.seed --reset` (loads the whole company, ~41 s).
7. `docker compose exec api python -m scripts.verify_data` (five integrity checks, all say PASS).
8. `docker compose exec api python -m scripts.run_payroll_history` and `docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv` (verifies all 7,340 payroll rows).
9. `docker compose exec api pytest -q` (all 101 tests pass).
10. Stop with `docker compose down` (add `-v` to also delete the database).

Details:
- The DB host inside Compose is `db` (the service name), not `localhost`. From your PC use `localhost:5432` (user `wos`, db `ledgerforge`), e.g. in DBeaver.
- Health: http://localhost:8000/api/v1/health

## Load the master dataset & verify payroll
```bash
docker compose exec api python -m scripts.seed --reset      # rebuild schema + load workbook 01
docker compose exec api python -m scripts.seed              # safe to run again: clears and reloads, same counts
docker compose exec api python -m scripts.seed --reset --with-extra   # + 50 Faker employees (seed 2026)
docker compose exec api python -m scripts.run_payroll_history         # runs all 7,340 rows -> reports/evidence/payroll_check.csv
docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
```
The loader runs in **one transaction** (clear every table, then load in foreign-key order: departments, roles, employees, users, assignments, salary components, revisions, structures, holidays, leave types, leave requests, leave balances, attendance in 5,000-row chunks, payroll runs, adjustments, ...). If anything fails the transaction rolls back, so there is never a half-loaded table. Row counts are written to [docs/seed-report.md](docs/seed-report.md).

## Tests
```bash
docker compose exec api pytest -v
```
Tests use a throw-away database `ledgerforge_test`; your live data is untouched.

---

## Task 6 Evidence: Hand-Count Table vs Program Output (`2026-09`)

Counted directly from `data/seed/csv/attendance.csv` for September 2026 (21 working days: 22 Mon–Fri minus 14 Sep Ganesh Chaturthi holiday) and verified by `TestMonthlySummaryHandCount::test_real_csv_three_employees_2026_09`:

| Employee | Metric | Hand Count (`attendance.csv`) | `monthly_summary()` Output | Match |
|---|---|---:|---:|:---:|
| **EMP-0002** | `PRESENT` / `WFH` / `PAID_LEAVE` / `ABSENT_LOP` | `3` / `18` / `0` / `0` | `3` / `18` / `0` / `0` | YES |
| **EMP-0002** | `late_arrivals` / `overtime_hours` / `lop_days` | `2` / `0.00` / `0.0` | `2` / `0.00` / `0.0` | YES |
| **EMP-0013** | `PRESENT` / `WFH` / `PAID_LEAVE` / `ABSENT_LOP` | `18` / `1` / `1` / `1` | `18` / `1` / `1` / `1` | YES |
| **EMP-0013** | `late_arrivals` / `overtime_hours` / `lop_days` | `2` / `0.00` / `1.0` | `2` / `0.00` / `1.0` | YES |
| **EMP-0092** | `PRESENT` / `WFH` / `PAID_LEAVE` / `ABSENT_LOP` | `8` / `1` / `12` / `0` | `8` / `1` / `12` / `0` | YES |
| **EMP-0092** | `late_arrivals` / `overtime_hours` / `lop_days` | `1` / `8.00` / `0.0` | `1` / `8.00` / `0.0` | YES |

---

## Task 7 Notes: Deductions in Plain English & Why `Decimal` Matters

### Explaining Every Deduction to a Non-Technical Person
1. **Loss of Pay (LOP):** If an employee is absent without paid leave, their fixed monthly salary components are scaled down strictly by the fraction of calendar days they were payable (`payable_days / calendar_days`).
2. **Provident Fund (PF — 12%):** For permanent employees, 12% of earned Basic salary (capped at ₹15,000/month basic, so at most ₹1,800/month) goes into the employee's retirement fund, and the company matches another ₹1,800.
3. **Employee State Insurance (ESI — 0.75%):** For permanent staff whose monthly fixed gross salary is ₹21,000 or less, 0.75% of gross pay is deducted for medical and social security coverage (while the company contributes 3.25%).
4. **Professional Tax (PT — ₹200):** A state-level flat tax of ₹200 deducted in any month where the employee's gross pay is ₹25,000 or more (₹0 below ₹25,000).
5. **Tax Deducted at Source (TDS):** Income tax under the New Regime after a ₹75,000 annual standard deduction. Employees with taxable income up to ₹12,00,000 pay ₹0 tax (rebate), with marginal relief just above ₹12,00,000, plus 4% health & education cess.
6. **85% Safety Rule:** To protect take-home pay, total deductions in a month can never exceed 85% of gross pay; if they do, loan recoveries are deferred to ₹0 and TDS is capped so the employee always takes home at least 15% of gross pay.

### Think for Yourself: Why `0.1 + 0.2` Fails in Binary Floating-Point
Binary floating-point (`float`) represents numbers in base-2 fractions (`1/2, 1/4, 1/8...`). Neither `0.1` (`1/10`) nor `0.2` (`1/5`) has a finite representation in base 2, causing rounding drift that accumulates across thousands of payslips:
```python
>>> 0.1 + 0.2
0.30000000000000004
>>> 0.1 + 0.2 == 0.3
False

>>> from decimal import Decimal, ROUND_HALF_UP
>>> Decimal("0.1") + Decimal("0.2")
Decimal('0.3')
>>> Decimal("0.1") + Decimal("0.2") == Decimal("0.3")
True
```
LedgerForge uses `Decimal` with `ROUND_HALF_UP` (`NUMERIC(14,2)` in PostgreSQL) for every currency calculation.

---

## Handoff package
- [API contract (v1)](docs/api-contract.md)
- [Sample employee data (10 records)](scripts/sample_employees.json)
- [ER diagram](docs/er-diagram.md)
- [Seed report](docs/seed-report.md)
- [Payroll mismatch log](reports/payroll_mismatch_log.md) (**100.00% exact match** over 7,340 rows)
- [Historical payroll check evidence](reports/evidence/payroll_check.csv)

## Assumptions
- **Missing check-out rule (Task 6):** In `attendance.csv`, 198 rows have `data_quality_flag = 'MISSING_CHECKOUT'` (120 `PRESENT`, 77 `WFH`, and 1 `HALF_DAY_UNPAID` for `EMP-0126` on `2026-08-03`). We preserve the recorded `status` column as-is (so `PRESENT` and `WFH` days are paid in full without penalty, and `HALF_DAY_UNPAID` retains its 0.5 LOP), while defaulting any blank `status` or `'MISSING_CHECKOUT'` status to full-day `PRESENT`.
- **Half-day leave design sketch (Task 6):**
  - Schema change: Add `session: VARCHAR(15)` (`'FULL'`, `'FIRST_HALF'`, `'SECOND_HALF'`) to `leave_requests` and `attendance`, and change `leave_requests.days` and `leave_balances.*` from `INTEGER` to `NUMERIC(5,1)`.
  - Day count: A half-day request on a working day counts as `0.5` days (still `0.0` on weekends/holidays). Two half-day requests on the same date are allowed only if one is `FIRST_HALF` and the other is `SECOND_HALF`.
  - Balance & LOP: Approving a half-day paid leave deducts `0.5` from `cl_balance`/`sl_balance`/`el_balance`; an unpaid half-day records `HALF_DAY_UNPAID` in `attendance`, which adds `0.5` to `lop_days`.
- **Leave state flow (Task 6):** Requests begin in `pending` and move to `approved`, `rejected`, or `cancelled`. Approvers cannot approve their own request (`requester != approver`). Overlapping active requests are rejected. Approving deducts from `LeaveBalance`, rejecting releases `pending_days`, and cancelling an approved request restores the balance.
- **Delete sets `exit_date`** (to `DEMO_TODAY`) and `is_active=false`; payroll preserves all history.
