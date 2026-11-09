# PHASE 2 PROJECT COMPLETION REPORT
## LedgerForge – Core Payroll, Accounting & Employee Data Engine

| Field | Details |
|---|---|
| **Submitted by** | Santu Nandi (Python Developer Intern) |
| **Track** | Python Developer — Aura Workforce by Growmar · LedgerForge |
| **Phase** | Phase 2 – Core Development (Tasks 6–10) |
| **Organization** | FOBES Skill Itech Pvt Ltd |
| **GitHub Repository** | [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project) |
| **Git Tag** | `phase-2` (earlier tags: `v0.0.1`, `handoff-day2`, `phase-1`) |
| **Technology Stack** | Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2.0, Alembic, WeasyPrint, Docker Compose, Pytest |

---

## 1. Project Overview
**LedgerForge** is an enterprise-grade workforce management, payroll, double-entry accounting, and employee data engine developed using **FastAPI** and **PostgreSQL 16**. It provides an integrated backend platform for attendance tracking, leave lifecycle management, statutory payroll processing, secure PDF payslip generation, double-entry bookkeeping, and client billing/receivables management.

The system follows a clean layered architecture (`API Routers -> Business Services -> SQLAlchemy ORM Models -> PostgreSQL 16`), backed by Alembic schema migrations, deterministic seed loading, automated Pytest suites, and standalone audit/reconciliation verifiers. The entire stack runs reproducibly via Docker Compose.

**Phase 2 Status:** **COMPLETED (Tasks 6 to 10)**

---

## 2. Phase 2 Task Completion Summary

| Task | Description | Status | Evidence |
|---|---|:---:|---|
| **Task 6** | Attendance & Leave Management (`150,155` rows chunked loader, working-day rules, leave state flow, monthly summary) | **DONE** | [Attendance Hand-Count Evidence (`README.md`)](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/README.md#task-6-evidence-hand-count-table-vs-program-output-2026-09) · [`tests/test_attendance.py`](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/tests/test_attendance.py) |
| **Task 7** | Payroll Calculation Engine (13 statutory & company rules, `Decimal` arithmetic, historical verification) | **DONE** | [Payroll Verification – 7,340 Rows (`payroll_check.csv`)](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/payroll_check.csv) · [`payroll_mismatch_log.md`](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/payroll_mismatch_log.md) |
| **Task 8** | Payslip Generation (JSON, WeasyPrint PDF, Batch ZIP, Indian number formatting, JWT ownership check) | **DONE** | [Sample Payslip PDF (`EMP-0002_2026-09.pdf`)](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/EMP-0002_2026-09.pdf) · [Sample JSON](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/EMP-0002_2026-09.json) |
| **Task 9** | Double-Entry Accounting Ledger (Chart of Accounts, balanced entries, immutability triggers, reversals, payroll posting) | **DONE** | [Sample Payroll Journal Entry (`je_payroll_sample.txt`)](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/je_payroll_sample.txt) · [`tests/test_ledger.py`](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/tests/test_ledger.py) |
| **Task 10** | Billing & Receivables Management (Clients, GST invoices, partial/full payments, cancellations, Check 3 reconciliation) | **DONE** | [Accounting Verification Output (`checks_output.txt`)](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/checks_output.txt) · [`tests/test_billing.py`](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/tests/test_billing.py) |

---

## 3. Implementation Details

### Task 6 – Attendance & Leave Management
Implemented high-volume attendance loading (`150,155` records loaded in `5,000`-row chunks), monthly employee attendance summaries, and full leave request state workflows (`pending -> approved | rejected | cancelled`).

**Key Features:**
- **Attendance Tracking:** Tracks `PRESENT`, `WFH`, `PAID_LEAVE`, `ABSENT_LOP`, `HALF_DAY_UNPAID`, `WEEKEND`, and `HOLIDAY`, along with `late_arrivals` and `overtime_hours`.
- **Monthly Attendance Summary (`monthly_summary`):** Computes working days, present days, WFH days, paid leave, LOP days (`ABSENT_LOP = 1.0`, `HALF_DAY_UNPAID = 0.5`), late arrivals, and overtime hours for any employee and month.
- **Leave Lifecycle & Balance Enforcement:** Supports leave application, approval, rejection, and post-approval cancellation with automatic updates to `cl_balance`, `sl_balance`, and `el_balance`. Rejects requests when available balance is insufficient, blocks overlapping requests, and prevents self-approval (`requester != approver`).
- **Working-Day Calculation:** Automatically excludes Saturdays, Sundays, and official company holidays (`holidays` table).
- **Missing Check-Out Rule:** Documented in `README.md` — preserves recorded attendance status for the 198 rows flagged `MISSING_CHECKOUT` without penalizing `PRESENT`/`WFH` employees.

**Verification (September 2026 Hand-Count vs Program Output):**

| Employee | Present / WFH / Paid Leave / Absent LOP (Hand vs API) | Late / OT Hours / LOP Days (Hand vs API) | Result |
|---|---|---|:---:|
| **EMP-0002** | `3 / 18 / 0 / 0` vs `3 / 18 / 0 / 0` | `2 / 0.00 / 0.0` vs `2 / 0.00 / 0.0` | **MATCH** |
| **EMP-0013** | `18 / 1 / 1 / 1` vs `18 / 1 / 1 / 1` | `2 / 0.00 / 1.0` vs `2 / 0.00 / 1.0` | **MATCH** |
| **EMP-0092** | `8 / 1 / 12 / 0` vs `8 / 1 / 12 / 0` | `1 / 8.00 / 0.0` vs `1 / 8.00 / 0.0` | **MATCH** |

---

### Task 7 – Payroll Calculation Engine
Implemented a deterministic 13-rule payroll calculation engine (`app/services/payroll_engine.py`) using Python `Decimal` (`ROUND_HALF_UP`) and PostgreSQL `NUMERIC` columns to eliminate binary floating-point drift.

**Key Features:**
- **Proration & Earnings:** Prorates fixed salary components (`Basic`, `HRA`, `Conveyance`, `Medical`, `Special Allowance`) by `payable_days / calendar_days`, adds role-eligible Overtime Pay (`monthly_fixed_gross / 208 * hours * 2`, capped at `50` hours), and includes run-specific `variable_pay` adjustments.
- **Statutory Deductions:** Computes Employee & Employer PF (`12%` of earned Basic capped at `₹15,000`), Employee (`0.75%`) & Employer (`3.25%`) ESI (when `monthly_fixed_gross <= ₹21,000`), Professional Tax (`₹200` when `gross_pay >= ₹25,000`), and New-Regime TDS (`₹75,000` standard deduction, Section 87A rebate up to `₹12,00,000` taxable income, marginal relief, and `4%` cess).
- **85% Salary Protection Cap:** Guarantees total deductions never exceed `85%` of gross pay by deferring loan recoveries (`other_deductions`) and capping TDS when needed.

**Verification Results:**
- **Total historical payroll rows checked:** `7,340 / 7,340` across all `18` payroll runs (`PR-2025-04` to `PR-2026-09`)
- **Row match rate:** **`100.00%`** (`0` mismatches)
- **Payroll run totals reconciled:** **`18 / 18`** (`0.00` difference)

---

### Task 8 – Payslip PDF Generation
Implemented JSON, single PDF, and HR batch ZIP payslip endpoints (`app/services/payslip_service.py`, `app/api/payslips.py`, `app/templates/payslip.html`) powered directly by the payroll engine.

**Key Features:**
- **Single Source of Truth:** Figures are computed live by `calculate_employee_month()` rather than copied from static tables, ensuring the JSON, PDF, and ledger books never disagree.
- **Professional WeasyPrint PDF Layout:** Displays `"Zenith Nova Technologies Pvt Ltd"` header, employee metadata, attendance/payable days, itemized earnings and deductions, prominent Net Pay callout, employer PF/ESI contribution note, and mandatory training footer.
- **Indian Number Formatting (`inr()`):** Formats all currency values in the Indian lakh/crore system (`1,23,456.00`).
- **Role & Ownership Access Control:** Enforces JWT authentication (`POST /api/v1/auth/login`) where only the payslip owner (`user.employee_id == employee_id`), `HR`, or `ADMIN` can access a payslip; strangers receive `403 FORBIDDEN`.

**Verification (3 Sample PDFs vs `payroll_items.csv` for `PR-2026-09`):**

| Employee | Name | Gross Pay (PDF vs CSV) | Deductions (PDF vs CSV) | Net Pay (PDF vs CSV) | Result |
|---|---|---:|---:|---:|:---:|
| **EMP-0002** | Jatin Jayaraman | `₹1,59,050.00` | `₹16,449.07` | `₹1,42,600.93` | **MATCH** |
| **EMP-0013** | Mohan Annamalai | `₹1,41,568.60` | `₹2,000.00` | `₹1,39,568.60` | **MATCH** |
| **EMP-0092** | Keerthi Karthikeyan | `₹79,587.85` | `₹2,000.00` | `₹77,587.85` | **MATCH** |

Sample Evidence: [`reports/evidence/EMP-0002_2026-09.pdf`](https://github.com/santunandi95/Growmar-Employee-Project/blob/main/reports/evidence/EMP-0002_2026-09.pdf)

---

### Task 9 – Double-Entry Accounting Ledger
Implemented a double-entry general ledger (`app/models/ledger.py`, `app/services/ledger_service.py`, `app/api/ledger.py`) with `47` chart-of-accounts rows, `2,524` journal entries, and `6,784` journal lines.

**Key Features:**
- **Strict Double-Entry Validation:** Every journal entry requires at least two lines posted to active detail accounts (`is_group = 'N'`) where `sum(debit) == sum(credit)` to the exact paisa. Unbalanced entries are rejected with `422 VALIDATION_ERROR` inside a database savepoint.
- **3-Layer Immutability & Reversals:** Posted journal entries cannot be edited or deleted — enforced via HTTP `409 CONFLICT` routes, SQLAlchemy `before_update`/`before_delete` hooks, and PostgreSQL row-level triggers (`forbid_posted_change()`). Mistakes are corrected exclusively by posting a reversing entry (`POST /api/v1/ledger/journal-entries/{id}/reverse`).
- **Payroll-to-Ledger Posting (`post_payroll_run`):** Posts department cost-centre debits (`5001` Salaries & Wages, `5002` Overtime, `5003` Incentives & Bonus, `5004` Employer PF, `5005` Employer ESI) against liability/asset credits (`2100` Salaries Payable, `2110` PF Payable, `2120` ESI Payable, `2130` TDS Payable, `2140` PT Payable, `1300` Employee Advances & Loans).

**Verification:**
- **Trial Balance (`Check 1`):** `2,524` entries, `6,784` lines, **`total_debit = ₹5,29,81,04,813.57`**, **`total_credit = ₹5,29,81,04,813.57`**, `0` unbalanced entries.
- **Payroll Run Reconciliation (`Check 2`):** All `18 / 18` payroll runs match their `PAYROLL_RUN` journal entries to `₹0.00` (e.g., `JE-000105` for `PR-2025-04` = `₹5,33,63,392.08`).

---

### Task 10 – Billing & Receivables Management
Implemented client billing, GST calculation, payment receipts, and accounts receivable reconciliation (`app/models/billing.py`, `app/services/billing_service.py`, `app/api/billing.py`).

**Key Features:**
- **Invoice Lifecycle:** Manages `DRAFT -> SENT -> PARTIALLY_PAID -> PAID`, `OVERDUE`, and `CANCELLED` across `28` clients, `743` invoices, `1,542` invoice items, and `709` invoice payments.
- **GST & Financial Year Numbering:** Applies `18%` GST for `DOMESTIC` clients and `0%` GST for `EXPORT` clients, with sequential financial-year invoice numbers (`INV/YYYY-YY/NNNN`).
- **Ledger Integration:**
  - `DRAFT` invoices post nothing to the ledger.
  - Sending an invoice (`POST /api/v1/invoices/{id}/send`) posts `Dr 1100 Accounts Receivable` and `Cr 4001..4004 Revenue` + `Cr 2200 GST Output`.
  - Recording a payment (`POST /api/v1/invoices/{id}/payments`) posts `Dr 1001 Bank` and `Cr 1100 Accounts Receivable`, updating `amount_paid`, `balance_due`, and invoice status.
  - Cancelling an unpaid `SENT`/`OVERDUE` invoice (`POST /api/v1/invoices/{id}/cancel`) posts a reversing journal entry so `1100` is reduced without mutating historical entries.

**Verification (`Check 3 – Receivables Reconciliation`):**
- **Ledger Account `1100` (Accounts Receivable) Balance:** `₹13,93,94,278.00` (`139,394,278.00`)
- **Open Invoices (`SENT`, `PARTIALLY_PAID`, `OVERDUE` — 62 invoices) Balance Due:** `₹13,93,94,278.00` (`139,394,278.00`)
- **Reconciliation Difference:** **`₹0.00`** (`draft_or_cancelled_posted = 0`)

---

## 4. Overall Testing and Verification Results

### Automated Pytest Suite (`docker compose exec api pytest -v`)
- **Total Tests Executed:** `114`
- **Passed:** `114` (`100%`)
- **Failed:** `0`

### Database & Accounting Verifier Output
```text
$ docker compose exec api python -m scripts.verify_data
PASS  COUNTS     all tables match the sheets
PASS  ORG LINKS  0 broken or self manager links
PASS  DATES      0 rows with end before start
PASS  PAY        0 employees without pay, 0 overlaps, 0 gaps
PASS  MONEY      0 negative amounts, 0 wrong pct_change

$ docker compose exec api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
PASS  PAYROLL ROWS   7340/7340 rows match within 0.01 (100.00%, target >= 99.00%)
PASS  RUN TOTALS     18/18 payroll runs match official totals within 1.00

$ docker compose exec api python verify_ledgerforge.py checks --data exports/
PASS  CHECK 1 (LEDGER TRIAL BALANCE)  entries=2524, lines=6784, total_debit=5,298,104,813.57, total_credit=5,298,104,813.57, unbalanced_entries=0
PASS  CHECK 2 (PAYROLL -> LEDGER)     18/18 payroll runs reconcile with PAYROLL_RUN journal entries (diff=0.00)
PASS  CHECK 3 (RECEIVABLES -> 1100)   ledger_1100=139,394,278.00, open_invoices_due=139,394,278.00 (62 open), diff=0.00, draft_or_cancelled_posted=0
```

| Verification Check | Scope | Result |
|---|---|---:|
| **Check 1 – Ledger Trial Balance** | `2,524` entries, `6,784` lines (`₹5,29,81,04,813.57` Dr == Cr) | **PASS** |
| **Check 2 – Payroll to Ledger** | `18 / 18` payroll runs match `PAYROLL_RUN` journal entries (`diff = 0.00`) | **PASS** |
| **Check 3 – Receivables to Ledger (`1100`)** | `62` open invoices (`₹13,93,94,278.00`) match Account `1100` (`diff = 0.00`) | **PASS** |

---

## 5. What I Learned
1. **Precision Financial Engineering:** Learned why binary floating-point (`float`) cannot represent base-10 paise accurately and how to enforce `Decimal` with `ROUND_HALF_UP` across statutory payroll calculations (PF, ESI, PT, New-Regime TDS with marginal relief, and the 85% deduction cap).
2. **Double-Entry Bookkeeping & Immutability:** Gained hands-on experience designing a self-balancing general ledger where every financial event posts equal debits and credits, and where immutability is enforced at the API, ORM, and PostgreSQL trigger layers using reversing entries for corrections.
3. **Sub-Ledger Reconciliation:** Learned how operational sub-ledgers (payroll runs and customer invoices/payments) tie directly to control accounts (`2100` Salaries Payable and `1100` Accounts Receivable) and how automated reconciliation scripts (`Check 1–3`) prove accounting integrity.
4. **Secure Document Generation:** Built dynamic HTML-to-PDF rendering with WeasyPrint, custom Jinja2 filters for Indian currency formatting (`1,23,456.00`), and JWT role/ownership authorization.

---

## 6. Problems Faced and Solutions

| # | Challenge Encountered | Root Cause & Solution Implemented |
|---|---|---|
| **1** | **Financial Calculation & Rounding Precision** | Binary `float` arithmetic introduces rounding drift across multi-component proration and tax slabs. Solved by using `Decimal` with `ROUND_HALF_UP` at every intermediate step and `NUMERIC(16,2)` columns in PostgreSQL, achieving a `100.00%` match across all `7,340` historical payroll rows. |
| **2** | **Attendance Edge Cases & Missing Check-Outs** | `attendance.csv` contained `198` rows flagged `MISSING_CHECKOUT` plus weekend/holiday overlaps in leave requests. Solved by writing a deterministic working-day counter that excludes weekends and company holidays, and preserving recorded `PRESENT`/`WFH` statuses on missing check-outs. |
| **3** | **Enforcing Ledger Immutability Without Breaking Test Isolation** | PostgreSQL `BEFORE UPDATE OR DELETE FOR EACH ROW` triggers rightly blocked row deletions on `journal_entries` and `journal_lines`. Solved by pairing row-level triggers with `TRUNCATE ... CASCADE` in the test cleanup and seed loader (`TRUNCATE` is DDL-level and preserves row-level immutability in production). |
| **4** | **Chart of Accounts Parent Key Formatting During Seed Load** | Pandas read nullable numeric codes in `chart_of_accounts.parent_code` as `float64` (`"1000.0"`), violating the self-referential FK to `account_code` (`"1000"`). Solved by normalizing non-null parent codes via `str(int(v))` in `scripts/seed.py`. |

---

## 7. Plan for the Next Phase (Phase 3)
In **Phase 3 (Tasks 11–15)**, I plan to extend LedgerForge with:
1. **Vendors, Expenses & Accounts Payable (`Check 4`):** Implement vendor onboarding, expense approvals, bill payments, and reconciliation against Ledger Account `2001` (Accounts Payable).
2. **Financial Statements (`Trial Balance`, `Profit & Loss`, `Balance Sheet`):** Build real-time financial statement endpoints where `Assets = Liabilities + Equity + Current Period Net Profit`.
3. **Configurable Tax Slabs & Statutory Compliance Reports:** Build database-driven tax slab endpoints and monthly PF, ESI, PT, and TDS compliance schedules.
4. **Redis Caching, Background Worker Jobs & Audit Logging:** Add asynchronous batch processing and comprehensive audit trails while maintaining `100%` test and reconciliation coverage.

---

## 8. Final Declaration
I hereby declare that I have completed the implementation and verification of **Phase 2 (Tasks 6–10)** of the **LedgerForge** project. The application runs end-to-end in Docker Compose, passes all `114` automated tests, achieves `100.00%` accuracy across `7,340` payroll records, and passes all three accounting reconciliation checks (`Check 1`, `Check 2`, and `Check 3`).

- **GitHub Repository:** [https://github.com/santunandi95/Growmar-Employee-Project](https://github.com/santunandi95/Growmar-Employee-Project)
- **Git Tag:** `phase-2`
- **Submitted by:** Santu Nandi — *Python Developer Intern, FOBES Skill Itech Pvt Ltd*
