# LedgerForge API Contract v1...

Base path: `/api/v1`.
Response field names follow the column names of the workbook sheets.

## Conventions
- **Errors:** `{"error": {"code", "message", "details": [{"field","issue"}], "request_id"}}`. Codes: `VALIDATION_ERROR` 422, `UNAUTHENTICATED` 401, `FORBIDDEN` 403, `NOT_FOUND` 404, `CONFLICT` 409, `INTERNAL_ERROR` 500. No stack traces.
- **Pagination:** `page` (from 1), `size` (default 20, max 100). Response `{"items": [], "total": 441, "page": 1, "size": 20, "pages": 23}`.
- **Filters:** plain names (`department_id=D01`), `q` for name/e-mail search, `from`/`to` for dates, `sort=field` or `sort=-field`.
- **Money:** JSON string with 2 decimals (`"54788660.03"`). Dates are ISO. Ids are text (`EMP-0001`, `D01`, `R001`).
- **Delete** of an employee sets `is_active=false`; history stays.

## Endpoints
Status: **built** = implemented and tested, **planned** = in a later task.

| Area | Endpoint | Status |
|---|---|---|
| Auth | `POST /auth/login`, `GET /auth/me` | built (Task 8) |
| Employees | `GET /employees`, `POST /employees`, `GET /employees/{id}`, `PATCH /employees/{id}`, `DELETE /employees/{id}`, `GET /employees/{id}/team`, `GET /employees/{id}/assignments` | built (Task 3) |
| Organisation | `GET /departments`, `GET /departments/{id}`, `GET /departments/{id}/employees`, `GET /roles` | built (Task 3) |
| Salary | `GET /salary/components`, `GET /employees/{id}/salary?on_date=`, `GET /employees/{id}/salary/history`, `POST /employees/{id}/salary/revisions` | built (Task 5) |
| Attendance | `GET /attendance`, `GET /attendance/summary`, `GET /attendance/holidays` | built (Task 6) |
| Leave | `GET /attendance/leave/types`, `GET /attendance/leave/balance`, `GET/POST /attendance/leave/requests`, `POST /attendance/leave/requests/{id}/approve\|reject\|cancel` | built (Task 6) |
| Payroll | `POST /payroll/calculate`, `GET /payroll/runs`, `GET /payroll/runs/{id}`, `GET /payroll/runs/{id}/items`, `GET /payroll/items/{employee_id}` | built (Task 7) |
| Payslips | `GET /payslips/{employee_id}/{run_id}`, `GET /payslips/{employee_id}/{run_id}/pdf`, `POST /payslips/batch` | built (Task 8) |
| Ledger | `GET /ledger/accounts`, `GET /ledger/accounts/{code}/balance?as_of=`, `GET /ledger/trial-balance?as_of=`, `GET/POST /ledger/journal-entries`, `GET /ledger/journal-entries/{id}`, `POST /ledger/journal-entries/{id}/reverse`, `POST /ledger/payroll-runs/{run_id}/post` | built (Task 9) |
| Billing & Receivables | `GET /clients`, `GET/POST /invoices`, `GET /invoices/{id}`, `POST /invoices/{id}/send`, `POST /invoices/{id}/payments`, `POST /invoices/{id}/cancel`, `GET /receivables`, `GET /reports/receivables-reconciliation` | built (Task 10) |
| Vendors & Expenses | `GET/POST /vendors`, `GET /vendors/{id}`, `GET/POST /expenses`, `POST /expenses/{id}/approve\|pay`, `GET /expenses/spend-report`, `GET /expenses/duplicates`, `GET /reports/payables-reconciliation` | built (Task 11) |
| Payroll -> Ledger | `POST /payroll/runs/{id}/process\|approve\|pay\|reverse`, `GET /reports/payroll-ledger-reconciliation` | built (Task 12) |
| Users & RBAC | `POST /auth/refresh`, `GET/POST /users`, `PATCH /users/{id}` | built (Task 13) |
| Tax & Statutory | `GET /tax/slabs`, `PATCH /tax/slabs/{id}`, `GET /tax/rules`, `GET /tax/calculate`, `GET /tax/changes`, `GET /tax/reports/{pf\|esi\|tds}` | built (Task 14) |
| Financial Statements | `GET /ledger/reports/trial-balance`, `GET /ledger/reports/profit-and-loss`, `GET /ledger/reports/balance-sheet` | built (Task 15) |
| Health | `GET /health` | built (Task 1) |

## Built endpoints: details

### `GET /health` (no login)
```json
{"status": "ok", "service": "ledgerforge", "version": "0.1.0",
 "checks": {"database": "ok", "redis": "not_configured", "worker": "not_configured"}}
```

### `POST /auth/login` & `GET /auth/me`
Returns a signed JWT bearer token (`Authorization: Bearer <token>`) with `user_id`, `employee_id`, and `role`.

### `GET /payslips/{employee_id}/{run_id}` & `GET /payslips/{employee_id}/{run_id}/pdf`
- **Access control:** Only the employee who owns the payslip (`user.employee_id == employee_id`) or `HR`/`ADMIN` may fetch it; everyone else receives `403 FORBIDDEN`.
- **Source of truth:** Figures are calculated live by `calculate_employee_month()` from the payroll engine.
- **PDF layout:** Includes company header `"Zenith Nova Technologies Pvt Ltd"`, Indian number formatting (`1,23,456.00`), prominent Net Pay banner, employer PF/ESI note, and footer `"Computer generated. Sample values for training."`.
- **`POST /payslips/batch` (HR/Admin only):** Returns an `application/zip` archive of `<employee_id>_<YYYY-MM>.pdf` files for the requested payroll run.

### `GET/POST /ledger/journal-entries` & `POST /ledger/journal-entries/{id}/reverse`
- **Balanced rule:** Every entry requires at least 2 lines to active detail accounts (`is_group='N'`), and `sum(debit) == sum(credit)` to the paisa. Unbalanced entries are refused with `422 VALIDATION_ERROR` and nothing is saved.
- **Immutability:** Posted entries are read-only (`PATCH`/`PUT`/`DELETE` return `409 CONFLICT`, backed by ORM listeners and PostgreSQL triggers). Corrections use `POST /ledger/journal-entries/{id}/reverse`.
- **Payroll posting (`POST /ledger/payroll-runs/{run_id}/post`):** Posts department cost-centre debits (`5001`–`5005`) and liability/recovery credits (`2100`, `2110`, `2120`, `2130`, `2140`, `1300`). Idempotent per run.

### `POST /invoices`, `POST /invoices/{id}/send`, `POST /invoices/{id}/payments`, `POST /invoices/{id}/cancel`
- **GST rule:** `18%` for `DOMESTIC` clients, `0%` for `EXPORT` clients. Numbering follows `INV/YYYY-YY/NNNN`.
- **Posting rule:**
  - `DRAFT` invoices post nothing to the ledger.
  - `POST /invoices/{id}/send` transitions `DRAFT -> SENT` and posts `Dr 1100 Accounts Receivable` / `Cr 4001..4004 Revenue` / `Cr 2200 GST Output`.
  - `POST /invoices/{id}/payments` posts `Dr 1001 Bank` / `Cr 1100 Accounts Receivable`, updates `amount_paid` and `balance_due`, and transitions to `PARTIALLY_PAID` or `PAID`.
  - `POST /invoices/{id}/cancel` cancels a `DRAFT` invoice directly, or reverses the ledger entry of a `SENT`/`OVERDUE` unpaid invoice before marking it `CANCELLED`.
- **Receivables (`GET /receivables` & `GET /reports/receivables-reconciliation`):** Lists open invoices by client (`SENT`, `PARTIALLY_PAID`, `OVERDUE`) and verifies Check 3 (`ledger_1100 == open_invoices_due`).

---

## Vendors & Expenses (`app/api/expenses.py`) — Task 11
- **Vendors (`GET /vendors`, `POST /vendors`, `GET /vendors/{vendor_id}`):** Vendor master directory (30 seeded vendors).
- **Bill Flow (`SUBMITTED -> APPROVED -> PAID`):**
  - `POST /expenses` creates a `SUBMITTED` bill (supports `check_duplicates=true` to block suspected duplicates with `409 DUPLICATE_BILL`).
  - `POST /expenses/{expense_id}/approve` enforces **separation of duties** (`submitted_by != approved_by`) and posts `Dr category_account (amount_excl_gst, cost_center=department_id) + Dr 1200 GST ITC (gst_amount) / Cr 2001 Accounts Payable - Vendors (total_amount)`.
  - `POST /expenses/{expense_id}/pay` rejects unapproved bills (`422`) and posts `Dr 2001 / Cr 1001` to clear the payable without double-counting the expense.
- **Spend Report, Duplicates & Check 4:**
  - `GET /expenses/spend-report` aggregates bills by month and vendor (`197,476,837.90` across 501 bills and 18 months).
  - `GET /expenses/duplicates` detects exact (`vendor_id` + `bill_reference`) and fuzzy (`vendor_id` + `amount_excl_gst` within `±7` days) duplicate bills.
  - `GET /reports/payables-reconciliation` verifies Check 4 (`ledger_2001 == unpaid_expenses_due == 11,646,021.20`, `diff == 0.00`).

---

## Payroll-to-Ledger Integration (`app/api/payroll.py`) — Task 12
- **Run Lifecycle (`DRAFT -> PROCESSED -> APPROVED -> PAID` + `REVERSED`):**
  - `POST /payroll/runs/{run_id}/process` runs the Task 7 calculation engine (`calculate_employee_month`) across active employees.
  - `POST /payroll/runs/{run_id}/approve` wraps run approval and ledger posting inside an **atomic database savepoint (`with db.begin_nested():`)** using idempotency key `payroll:YYYY-MM:ZNT` (`source_type='PAYROLL_RUN'`) and links `journal_entry_id` on the run. Double-clicking approve never posts twice (`post_created=false`), and a mid-run ledger failure rolls back both the run status and the journal entry.
  - `POST /payroll/runs/{run_id}/reverse` cancels an approved/paid run (`status='REVERSED'`) and posts an opposite reversing journal entry.
  - `GET /reports/payroll-ledger-reconciliation` verifies Check 2 across all 18 months (`PR-2025-04` to `PR-2026-09`, `diff == 0.00`).

---

## Authentication, Users & Role Guard (`app/api/auth.py`, `app/api/users.py`) — Task 13
- See [docs/auth.md](auth.md) for demo credentials (`ADMIN`, `HR`, `EMPLOYEE`), 30-minute JWT lifecycle (`POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`), user management (`GET/POST/PATCH /users`), deactivated user immediate token refusal (`401`), and the full route role-permission matrix.
