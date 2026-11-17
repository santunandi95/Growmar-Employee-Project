# LedgerForge: Core Payroll, Accounting & Employee Data Engine

WorkforceOS · Section 1 · Zenith Nova Technologies Pvt Ltd (fictional, fake data only).
FastAPI + PostgreSQL 16, run with Docker Compose. Status: **Phase 3 Complete (Tasks 1–15: Foundation, Attendance, Leave, Payroll Engine, Payslip PDFs, Double-Entry Ledger, Billing/Receivables, Vendors/Expenses, Payroll-to-Ledger Sync, JWT RBAC, Configurable Tax Rules & Statutory Reports, and Financial Statements)**.

## Run this project in 10 steps
1. Install Git, Docker Desktop (running) and VS Code.
2. `git clone https://github.com/santunandi95/Growmar-Employee-Project.git`
3. `cd Growmar-Employee-Project/phase-3`
4. `Copy-Item .env.example .env` (Linux/Mac: `cp .env.example .env`). `.env` is never committed.
5. `docker compose up --build` (leave it running; API on port 8000, Postgres on 5432).
6. In a second terminal: `docker compose exec api python -m scripts.seed --reset` (loads all 28 tables, ~42 s).
7. `docker compose exec api python -m scripts.verify_data` (five integrity checks across all 27 verified tables, all say PASS).
8. `docker compose exec api python -m scripts.run_payroll_history` and `docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv` (verifies all 7,340 payroll rows).
9. `docker compose exec api python -m scripts.export_csv` and `docker compose exec api python verify_ledgerforge.py checks --data exports/` (runs Checks 1–4 — all say PASS).
10. `docker compose exec api pytest -q` (all 142 tests pass). Stop with `docker compose down`.

Details:
- The DB host inside Compose is `db` (the service name), not `localhost`. From your PC use `localhost:5432` (user `wos`, db `ledgerforge`), e.g. in DBeaver.
- Health: http://localhost:8000/api/v1/health

## Load the master dataset & run all verifications
```bash
docker compose exec api python -m scripts.seed --reset      # rebuild schema + load all sheets from workbook 01
docker compose exec api python -m scripts.verify_data       # 5 data-integrity checks across all 27 verified tables
docker compose exec api python -m scripts.run_payroll_history
docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
docker compose exec api python -m scripts.export_csv
docker compose exec api python verify_ledgerforge.py checks --data exports/
docker compose exec api python verify_ledgerforge.py summary --data exports/
docker compose exec api python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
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
>>> 0.1 + 0.2 == 0.3
False
>>> from decimal import Decimal
>>> Decimal("0.1") + Decimal("0.2") == Decimal("0.3")
True
```
LedgerForge uses `Decimal` with `ROUND_HALF_UP` (`NUMERIC` in PostgreSQL) for every currency calculation.

---

## Task 8 Evidence: Payslip PDFs vs `payroll_items.csv` (`PR-2026-09`)

Verified across 3 employees (`EMP-0002`, `EMP-0013`, `EMP-0092`) comparing rendered WeasyPrint PDFs against `payroll_items.csv`:

| Employee | Name | Gross Pay (PDF / CSV) | Total Deductions (PDF / CSV) | Net Pay (PDF / CSV) | Match |
|---|---|---:|---:|---:|:---:|
| **EMP-0002** | Jatin Jayaraman | `₹ 1,59,050.00` / `1,59,050.00` | `₹ 16,449.07` / `16,449.07` | `₹ 1,42,600.93` / `1,42,600.93` | YES |
| **EMP-0013** | Mohan Annamalai | `₹ 1,41,568.60` / `1,41,568.60` | `₹ 2,000.00` / `2,000.00` | `₹ 1,39,568.60` / `1,39,568.60` | YES |
| **EMP-0092** | Keerthi Karthikeyan | `₹ 79,587.85` / `79,587.85` | `₹ 2,000.00` / `2,000.00` | `₹ 77,587.85` / `77,587.85` | YES |

Sample files saved in [`reports/evidence/EMP-0002_2026-09.pdf`](reports/evidence/EMP-0002_2026-09.pdf) and [`reports/evidence/EMP-0002_2026-09.json`](reports/evidence/EMP-0002_2026-09.json).

---

## Task 9 Notes: Double-Entry Bookkeeping in 5 Lines & Why Posted Entries Are Immutable

### Explaining Debit and Credit in 5 Lines
1. Every financial event touches at least two accounts: where value came from (**Credit**) and where value went (**Debit**).
2. **Assets** (like Bank `1001` or Receivables `1100`) and **Expenses** (like Salaries `5001`–`5005`) increase with a **Debit** and decrease with a **Credit**.
3. **Liabilities** (like Salaries Payable `2100`, PF `2110`, GST `2200`), **Equity** (`3000`), and **Income/Revenue** (`4001`–`4004`) increase with a **Credit** and decrease with a **Debit**.
4. In every single journal entry, the sum of all Debit lines must equal the sum of all Credit lines to the exact paisa (`total_debit == total_credit`).
5. Because every entry is balanced, the sum of all debits across the entire company ledger always equals the sum of all credits (**Trial Balance** = `₹ 5,29,81,04,813.57`).

### Think for Yourself: Why Posted Entries Are Never Edited or Deleted
In real accounting systems, editing or deleting a posted journal entry would silently rewrite history after tax filings, bank reconciliations, or audits have already relied on those numbers. Instead, LedgerForge enforces immutability at three levels (HTTP `409 CONFLICT`, SQLAlchemy `before_update`/`before_delete` hooks, and PostgreSQL `BEFORE UPDATE OR DELETE` triggers) and fixes mistakes exclusively by posting a **reversing entry** (`POST /api/v1/ledger/journal-entries/{id}/reverse`) with debits and credits swapped, preserving a complete, tamper-proof audit trail.

---

## Task 10 Notes: Invoices, Receivables & Cancelling a `SENT` Invoice

### Think for Yourself: What Happens When a `SENT` Invoice Is Cancelled?
- A `DRAFT` invoice has not been sent to the client and has no ledger entry (`ledger_entry_id IS NULL`), so cancelling it simply sets `status = 'CANCELLED'` and `balance_due = 0.00`.
- Once an invoice is `SENT`, it has already posted a journal entry debiting `1100 Accounts Receivable` and crediting Revenue (`4001`–`4004`) + `2200 GST Output`. Because posted journal entries are immutable, cancelling an unpaid `SENT` (or `OVERDUE`) invoice automatically posts a **reversing journal entry** (`reverses_entry_id = invoice.ledger_entry_id`) that credits `1100` and debits Revenue + GST Output, bringing the customer's receivable balance back to `0.00` without altering historical entries.
- If an invoice already has payments recorded against it (`PARTIALLY_PAID` or `PAID`), direct cancellation is refused (`422`); a credit note or refund must be issued instead.

### Verification Output (`verify_ledgerforge.py checks --data exports/`)
```text
PASS  CHECK 1 (LEDGER TRIAL BALANCE)  entries=2524, lines=6784, total_debit=5,298,104,813.57, total_credit=5,298,104,813.57, unbalanced_entries=0
PASS  CHECK 2 (PAYROLL -> LEDGER)     18/18 payroll runs reconcile with PAYROLL_RUN journal entries (diff=0.00)
PASS  CHECK 3 (RECEIVABLES -> 1100)   ledger_1100=139,394,278.00, open_invoices_due=139,394,278.00 (62 open), diff=0.00, draft_or_cancelled_posted=0
PASS  CHECK 4 (PAYABLES -> 2001)      ledger_2001=11,646,021.20, unpaid_expenses_due=11,646,021.20 (23 unpaid), diff=0.00, unapproved_posted=0
```

---

## Phase 3 Notes (Tasks 11–13)

### Task 11: Vendors, Expense Bills & Separation of Duties
- **Separation of Duties ("Think for Yourself"):** In `approve_expense()` (`app/services/expense_service.py`), the service compares `bill.submitted_by` against `approved_by` and raises `422 SELF_APPROVAL_FORBIDDEN` if the same employee tries to create and approve a bill.
- **Ledger Posting Pattern:**
  - Approval (`SUBMITTED -> APPROVED`): Posts `Dr category_account` (`amount_excl_gst`, tagged with `cost_center_department_id`) + `Dr 1200 GST Input Tax Credit` (`gst_amount`) / `Cr 2001 Accounts Payable - Vendors` (`total_amount`) with idempotency key `expense-approve:{expense_id}`.
  - Payment (`APPROVED/UNPAID -> PAID`): Rejects unapproved bills (`422`) and posts `Dr 2001 / Cr 1001 Bank` (`total_amount`) with idempotency key `expense-pay:{expense_id}`, clearing the payable without double-counting the expense.
- **Duplicate Bill Detector Challenge:** `find_duplicate_bills()` and `GET /api/v1/expenses/duplicates` flag both exact duplicates (same `vendor_id` + `bill_reference`) and fuzzy duplicates (same `vendor_id` + `amount_excl_gst` within `±7` days).

### Task 12: Payroll-to-Books Connection Across All 18 Months
- **Mid-Run Failure Rollback ("Think for Yourself"):** `POST /api/v1/payroll/runs/{run_id}/approve` executes run approval and `post_payroll_run_to_ledger()` inside an atomic database savepoint (`with db.begin_nested():`). If the ledger posting fails halfway through, the savepoint rolls back both the journal entry and the payroll run status change so the run is never left approved without a matching ledger entry.
- **Idempotency & Reversal Challenge:** Uses `idempotency_key = "payroll:YYYY-MM:ZNT"` so approving or posting the same month twice never double-posts (`post_created=False`). `POST /api/v1/payroll/runs/{run_id}/reverse` cancels a posted run (`status='REVERSED'`) and posts an opposite reversing entry (`reverse_entry()`).

### Task 13: Authentication, Roles, Permissions & Deactivated Users
- **Deactivated User Token Rule ("Think for Yourself"):** `get_current_user()` (`app/core/security.py`) reloads the `User` row from PostgreSQL on every authenticated request and checks `user.is_active`. If an `ADMIN` deactivates a user (`PATCH /api/v1/users/{user_id}` with `{"is_active": false}`) while they hold an unexpired 30-minute JWT, their very next API call is immediately refused with `401 UNAUTHENTICATED`.
- See [Authentication & Role Matrix (`docs/auth.md`)](docs/auth.md) for demo accounts and the complete route permission table.

---

## Handoff package
- [API contract (v1)](docs/api-contract.md)
- [Sample employee data (10 records)](scripts/sample_employees.json)
- [ER diagram](docs/er-diagram.md)
- [Seed report](docs/seed-report.md)
- [Payroll mismatch log](reports/payroll_mismatch_log.md) (**100.00% exact match** over 7,340 rows)
- [Historical payroll check evidence](reports/evidence/payroll_check.csv)
- [Sample Payslip PDF (`EMP-0002`, `2026-09`)](reports/evidence/EMP-0002_2026-09.pdf) & [JSON](reports/evidence/EMP-0002_2026-09.json)
- [Sample Payroll Journal Entry (`JE-000105` / `PR-2025-04`)](reports/evidence/je_payroll_sample.txt)
- [Checks 1–3 & Receivables Evidence](reports/evidence/checks_output.txt)

## Assumptions
- **Missing check-out rule (Task 6):** In `attendance.csv`, 198 rows have `data_quality_flag = 'MISSING_CHECKOUT'` (120 `PRESENT`, 77 `WFH`, and 1 `HALF_DAY_UNPAID` for `EMP-0126` on `2026-08-03`). We preserve the recorded `status` column as-is (so `PRESENT` and `WFH` days are paid in full without penalty, and `HALF_DAY_UNPAID` retains its 0.5 LOP), while defaulting any blank `status` or `'MISSING_CHECKOUT'` status to full-day `PRESENT`.
- **Half-day leave design sketch (Task 6):**
  - Schema change: Add `session: VARCHAR(15)` (`'FULL'`, `'FIRST_HALF'`, `'SECOND_HALF'`) to `leave_requests` and `attendance`, and change `leave_requests.days` and `leave_balances.*` from `INTEGER` to `NUMERIC(5,1)`.
  - Day count: A half-day request on a working day counts as `0.5` days (still `0.0` on weekends/holidays). Two half-day requests on the same date are allowed only if one is `FIRST_HALF` and the other is `SECOND_HALF`.
  - Balance & LOP: Approving a half-day paid leave deducts `0.5` from `cl_balance`/`sl_balance`/`el_balance`; an unpaid half-day records `HALF_DAY_UNPAID` in `attendance`, which adds `0.5` to `lop_days`.
- **Leave state flow (Task 6):** Requests begin in `pending` and move to `approved`, `rejected`, or `cancelled`. Approvers cannot approve their own request (`requester != approver`). Overlapping active requests are rejected. Approving deducts from `LeaveBalance`, rejecting releases `pending_days`, and cancelling an approved request restores the balance.
- **Delete sets `exit_date`** (to `DEMO_TODAY`) and `is_active=false`; payroll preserves all history.

---

## Phase 3 Notes: Tasks 14 & 15

### Task 14: Tax rules as data
**How Task 7 found tax before:** module constants (`STANDARD_DEDUCTION`, `REBATE_THRESHOLD`, `CESS_RATE`, `PF_*`, `ESI_*`, `PT_*`, `OT_*`) and a hard-coded `_SLABS` list in `payroll_engine.py`. The `tax_slabs`, `tax_parameters` and `statutory_rates` sheets were loaded but never read.

**Now:** `app/services/tax_rules.py` reads those three tables (typed by migration `0006`). `load_rules(db, month)` returns the rules **in force on that date** (latest `effective_from` on or before it), so a new tax year never changes last year's maths. Built-in defaults equal the sheet values and apply only if the tables are empty. Only the 85% safety cap (Rule 12, a business rule) stays in code.

**Tax in steps** (`GET /api/v1/tax/calculate?annual_pay=...` shows every step): taxable = pay - standard deduction; slab tax; rebate (taxable <= 12,00,000 gives 0) or marginal relief above it; cess 4%; annual tax; **monthly TDS = annual / 12** (unrounded annual before dividing; see below).

**Endpoints** (`/api/v1/tax`): `GET /slabs`, `GET /rules`, `GET /calculate` (HR/Admin); `PATCH /slabs/{id}` and `GET /changes` (**ADMIN only**, strict: no token gives 401, HR gives 403). Every change is validated (bands must start at 0 and touch with no gap or overlap, rate 0-100) and written to `tax_rule_changes` (who, old, new, reason). Reports: `GET /tax/reports/{pf|esi|tds}?month=YYYY-MM[&department_id=]`, each with a reconciliation block against payroll sums and ledger accounts 2110/2120/2130.

**Past months:** approved/paid runs keep their saved items (`test_saved_payroll_items_are_not_altered_by_a_later_slab_change`). A dry run or re-process of an open month uses current rules; rules are dated, so add a row with a new `effective_from` for a new year rather than editing history.

**Evidence:** [before/after tax](reports/evidence/tax_change_before_after.txt) (EMP-0002, 2026-09: TDS 14,449.07, then 15,489.07 at 18%, then 14,449.07 restored) and [PF/ESI/TDS report](reports/evidence/statutory_report_2026-09.txt) (all three equal payroll sums and the ledger).

**Correction found while doing this task:** earlier notes said payroll matched "to the paisa", but the check only allowed 0.01 per row, and 116 of 7,340 rows were really 0.01 off (TDS summed 4 paise away from the ledger for PR-2026-09). Cause: the annual tax was rounded to paise before dividing by 12. Dividing the unrounded annual tax now gives **0 rows off at 0.00** and TDS equal to ledger account 2130 in every run.

**Think for yourself: old and new tax regime together, what would change?**
- `tax_slabs` already has a `regime` column; add `OLD` slabs, and a per-employee regime choice (`employee_tax_regime`: employee, financial year, regime, chosen on).
- The old regime has deductions (80C, HRA exemption, home-loan interest, 80D...), so we would need a declarations and proof table; the standard deduction differs (50,000 vs 75,000), and rebate threshold and cess may differ per regime. Parameters would need a regime column too.
- Questions to ask: Can employees switch mid-year? Who approves declarations and proofs, and what if proof is late? How is TDS spread when the choice changes? Is the choice per financial year? What does a payslip show? What happens to a leaver's projection? Which regime is the default if nobody chooses?

### Task 15: Trial balance, profit and loss, balance sheet
`app/services/financial_reports.py` (pure functions plus DB feeders). Endpoints (ADMIN, under `/api/v1/ledger/reports`): `trial-balance?from=&to=` (opening, movement, closing, mismatches), `profit-and-loss?from=&to=`, `balance-sheet?as_of=`. Group accounts (1000, 2000, 3000, 4000, 5000) are headings whose figure is rolled up from detail accounts, so nothing is counted twice; the contra account 1590 reduces assets. There are no year-end closing entries, so **Assets = Liabilities + Equity + current profit**.

Run `python verify_ledgerforge.py summary --data exports/` (headline figures from the source CSVs) and `python -m scripts.export_reports` then `python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/`. Result: revenue 1,260,930,052.00, expenses 1,036,246,464.42, profit 224,683,587.58; assets 463,762,958.65 = liabilities 77,499,607.07 + equity 161,579,764.00 + profit 224,683,587.58; trial balance 0 mismatches. The `summary` command is my own check built from the CSVs because the official `verify_ledgerforge.py` was never in the repo, so please compare with the official `summary` output when you have it.

**Think for yourself: one department's profit without code?** Income is not tagged to departments (invoice lines post revenue without a cost centre), but expenses and payroll are (`cost_center_department_id`). Sum that department's expense lines, then decide how to assign revenue (by client owner, by invoice item type, or a split). Missing: revenue by department, shared costs (rent, cloud) allocation rules, and inter-department charges.

**Mini challenge: invoice and payroll run to the balance sheet**
```mermaid
flowchart LR
  I[Invoice sent] --> J1["Dr 1100 Receivable / Cr 4001-4004 Revenue / Cr 2200 GST"]
  P[Payment received] --> J2["Dr 1001 Bank / Cr 1100"]
  R[Payroll run approved] --> J3["Dr 5001-5005 expense / Cr 2100 net pay, 2110 PF, 2120 ESI, 2130 TDS, 2140 PT"]
  J1 & J2 & J3 --> L[(journal_lines)]
  L --> TB[Trial balance] --> PL[Profit and loss: 4xxx minus 5xxx]
  TB --> BS["Balance sheet: 1100, 1001 assets; 2100-2200 liabilities; plus profit in equity"]
  PL --> BS
```
An invoice raises an asset (receivable) and income; payment swaps receivable for cash. Payroll raises expenses and liabilities until salaries, PF, ESI and TDS are paid out.
