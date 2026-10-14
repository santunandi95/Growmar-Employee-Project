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
| Salary | `GET /salary/components`, `GET /employees/{id}/salary`, `GET /employees/{id}/salary/history`, `POST /employees/{id}/salary/revisions` | planned |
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
### `GET /employees/{id}/team`: direct reports (paged). `GET /employees/{id}/assignments`: role/department/manager history.
### `GET /departments`, `GET /departments/{id}`, `GET /departments/{id}/employees` (paged), `GET /roles?department_id=`
