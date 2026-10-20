# LedgerForge API Contract v1 (draft, Day-2 handoff)

Base path: `/api/v1`. Every endpoint needs a login except `/health` and `/auth/login` (auth arrives in Task 5; until then endpoints are open).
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
| Auth | `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me` | planned (Task 5) |
| Employees | `GET /employees`, `POST /employees`, `GET /employees/{id}`, `PATCH /employees/{id}`, `DELETE /employees/{id}`, `GET /employees/{id}/team`, `GET /employees/{id}/assignments` | built (Task 3) |
| Employees | `GET /employees/me` | planned (Task 5, needs login) |
| Organisation | `GET /departments`, `GET /departments/{id}`, `GET /departments/{id}/employees`, `GET /roles` | built (Task 3) |
| Users (admin) | `GET /users`, `POST /users`, `PATCH /users/{id}` | planned |
| Salary | `GET /salary/components`, `GET /employees/{id}/salary?on_date=`, `GET /employees/{id}/salary/history`, `POST /employees/{id}/salary/revisions` | built (Task 5) |
| Attendance | `GET /attendance`, `POST /attendance`, `GET /attendance/summary?employee=me&month=2026-09` | planned |
| Leave | `GET /leave/types`, `GET /leave/balance?employee=me`, `GET/POST /leave/requests`, `POST /leave/requests/{id}/approve\|reject\|cancel`, `GET /holidays` | planned |
| Payroll | `POST /payroll/calculate`, `POST/GET /payroll/runs`, `GET /payroll/runs/{id}`, `GET /payroll/runs/{id}/items`, `POST /payroll/runs/{id}/approve`, `GET/POST /payroll/adjustments` | planned |
| Payslips | `GET /payslips/{employee_id}/{month}`, `.../pdf`, `POST /payslips/batch` | planned |
| Accounting | `GET /accounting/accounts`, `GET /accounting/accounts/{code}/balance?as_of=`, `GET/POST /accounting/journal-entries`, `GET /accounting/journal-entries/{id}`, `POST .../reverse` | planned |
| Business | `GET/POST /clients`, `/vendors`, `/expenses`, `POST /expenses/{id}/pay`, `GET/POST /invoices`, `GET /invoices/{id}`, `POST /invoices/{id}/send`, `POST /invoices/{id}/payments` | planned |
| Reports | `GET /reports/trial-balance?as_of=`, `/reports/profit-and-loss?from=&to=`, `/reports/balance-sheet?as_of=`, `/reports/payroll-ledger-reconciliation?month=` | planned |
| Tax & compliance | `GET/POST /tax/slabs`, `PUT /tax/slabs/{id}`, `GET /tax/calculate?annual=`, `GET /compliance/pf\|esi\|tds?month=` | planned |
| Exports | `GET /exports/{dataset}?format=csv\|xlsx&updated_since=` | planned |
| Jobs & health | `GET /jobs/{job_id}`, `GET /health` | health built (Task 1) |

## Built endpoints: details

### `GET /health` (no login)
```json
{"status": "ok", "service": "ledgerforge", "version": "0.1.0",
 "checks": {"database": "ok", "redis": "not_configured", "worker": "not_configured"}}
```
Redis and worker report `ok` from Task 15.

### `GET /employees`
Query: `page`, `size`, `sort`, `q`, `department_id`, `role_id`, `employment_status`, `work_location`, `work_mode`, `manager_id`, `hire_date_from`, `hire_date_to`, `is_active`.
Sortable fields: `employee_id`, `full_name`, `hire_date`, `work_email`, `department_id`, `employment_status`.

### `POST /employees` -> 201
```json
{"first_name": "Kiran", "last_name": "Das", "work_email": "kiran.das@znova-demo.example",
 "hire_date": "2026-09-01", "department_id": "D01", "role_id": "R001", "manager_id": "EMP-0001"}
```
Rules: valid e-mail, non-empty names, `hire_date` not after `DEMO_TODAY` (2026-09-30), department/role/manager must exist (422), duplicate e-mail gives 409. The id is generated (`EMP-####`).

### `PATCH /employees/{id}`
Any subset of: names, `work_email`, `hire_date`, `exit_date`, `department_id`, `role_id`, `manager_id`, `employment_status`, `employment_type`, `work_location`, `work_mode`.

### `DELETE /employees/{id}` -> 204 (soft delete)
Sets `is_active=false` and `exit_date` (today = `DEMO_TODAY`, kept if already set). The row stays because payroll needs history.

### Lists hide sensitive fields
`GET /employees`, `/employees/{id}/team` and `/departments/{id}/employees` return a summary (no `date_of_birth`, `gender`, `highest_education`, `commute_distance_km`, `notice_period_days`). Only `GET /employees/{id}` returns the full record.

### `GET /employees/{id}/team?include_left=false`
Direct reports (paged). People who have left are hidden unless `include_left=true`: a team screen should show who is working today, while history views can ask for everyone.

### `GET /employees/{id}/salary?on_date=2026-01-01`
Default date is `DEMO_TODAY`. Both ends of a pay period are inclusive.
```json
{"employee_id": "EMP-0002", "on_date": "2026-01-01", "revision_id": "SR-00002", "effective_from": "2026-01-01",
 "effective_to": null, "monthly_fixed_gross": "60000.00",
 "components": [{"component_id": "BASIC", "monthly_amount": "24000.00", "...": "..."}]}
```
### `GET /employees/{id}/salary/history`
Every revision with `revision_reason`, `previous_annual_fixed`, `new_annual_fixed`, `pct_change`.

### `POST /employees/{id}/salary/revisions` -> 201
```json
{"effective_from": "2026-04-01", "new_annual_fixed": "792000.00", "revision_reason": "Promotion", "approved_by": "U-0001"}
```
Closes the current rows on 2026-03-31 and opens BASIC 40%, HRA 50% of basic, CONV 1,600 (800 below 20,000), MED 1,250 (0 below 20,000), SPECIAL = balance. Errors: 422 (not the 1st of a month, before hire, after exit, amount <= 0, empty reason), 409 (overlaps an existing period), 404 (unknown employee).
### `GET /employees/{id}/team`: direct reports (paged). `GET /employees/{id}/assignments`: role/department/manager history.
### `GET /departments`, `GET /departments/{id}`, `GET /departments/{id}/employees` (paged), `GET /roles?department_id=`
