# Authentication, Roles & Permissions (`docs/auth.md`)

LedgerForge implements JWT-based authentication with bcrypt password hashing (`passlib[bcrypt]`), 30-minute access tokens, 7-day refresh tokens, role-based access control (`ADMIN`, `HR`, `EMPLOYEE`), employee ownership enforcement, and immediate token revocation on account deactivation.

---

## 1. Password Storage & Token Lifecycle

- **Password hashing:** Plain-text passwords are never stored in the database or in `data/seed/csv/users.csv`. During `python -m scripts.seed --reset`, every user row is hashed with **bcrypt** (`$2b$12$...`) using the deterministic demo pattern `Zenith#<employee_id>`.
- **Login (`POST /api/v1/auth/login`):** Validates username + password against the bcrypt hash, verifies `user.is_active == True`, updates `last_login_at`, and issues:
  - `access_token`: HS256 JWT valid for **30 minutes** (`ACCESS_TOKEN_MINUTES=30`, `expires_in: 1800`) carrying claims `sub` (`user_id`), `role`, `employee_id`, `type="access"`, `iat`, and `exp`.
  - `refresh_token`: HS256 JWT valid for **7 days** (`REFRESH_TOKEN_DAYS=7`) carrying `type="refresh"`.
- **Refresh (`POST /api/v1/auth/refresh`):** Exchanges a valid refresh token for a fresh 30-minute access token and 7-day refresh token after re-verifying that the user still exists and `is_active == True`.
- **Deactivated User Rule ("Think for Yourself"):**
  - Every authenticated request resolves the user from PostgreSQL via `get_current_user` (`db.get(User, payload["sub"])`) and checks `if not user or not user.is_active`.
  - If an `ADMIN` deactivates a user (`PATCH /api/v1/users/{user_id}` with `{"is_active": false}`) while that user holds an unexpired 30-minute JWT, the user's **very next request** immediately returns `401 UNAUTHENTICATED` (`"Account deactivated or user not found"`).

---

## 2. Demo Accounts (Seeded from `users.csv` — 745 Users)

All 745 users in `users.csv` use the password pattern `Zenith#<employee_id>`:

| Role | User ID | Employee ID | Username (Email) | Demo Password | Active |
|---|---|---|---|---|---|
| **ADMIN** | `U-0099` | `EMP-0099` | `sanjay.kumar@znova-demo.example` | `Zenith#EMP-0099` | Yes |
| **ADMIN** | `U-0107` | `EMP-0107` | `vijay.ramesh@znova-demo.example` | `Zenith#EMP-0107` | Yes |
| **ADMIN** | `U-0126` | `EMP-0126` | `lakshmi.singh@znova-demo.example` | `Zenith#EMP-0126` | Yes |
| **HR** | `U-0011` | `EMP-0011` | `hemant.mathew@znova-demo.example` | `Zenith#EMP-0011` | Yes |
| **HR** | `U-0041` | `EMP-0041` | `kiran.krishnan@znova-demo.example` | `Zenith#EMP-0041` | Yes |
| **HR** | `U-0093` | `EMP-0093` | `varsha.jadhav@znova-demo.example` | `Zenith#EMP-0093` | Yes |
| **EMPLOYEE** | `U-0002` | `EMP-0002` | `jatin.jayaraman@znova-demo.example` | `Zenith#EMP-0002` | Yes |
| **EMPLOYEE** | `U-0004` | `EMP-0004` | `zaid.selvam@znova-demo.example` | `Zenith#EMP-0004` | Yes |
| **EMPLOYEE** | `U-0006` | `EMP-0006` | `tejas.chowdhury@znova-demo.example` | `Zenith#EMP-0006` | Yes |
| **EMPLOYEE (Inactive)** | `U-0001` | `EMP-0001` | `ganesh.murthy@znova-demo.example` | `Zenith#EMP-0001` | No (`401`) |

---

## 3. Role-Permission Matrix Across All Routes

Every protected route uses the reusable `require_role(*allowed_roles)` dependency in `app/core/security.py`:

- **No token / invalid token / expired token / deactivated user:** `401 UNAUTHENTICATED`
- **Valid token with insufficient role or cross-employee access:** `403 FORBIDDEN`

| Module | Endpoint | Method | `ADMIN` | `HR` | `EMPLOYEE` | Ownership / Special Control |
|---|---|---|:---:|:---:|:---:|---|
| **Auth** | `/api/v1/auth/login` | `POST` | Public | Public | Public | Verifies bcrypt hash & `is_active` |
| **Auth** | `/api/v1/auth/refresh` | `POST` | Public | Public | Public | Requires valid refresh JWT & `is_active` |
| **Auth** | `/api/v1/auth/me` | `GET` | Allow | Allow | Allow | Returns caller's user profile |
| **Users** | `/api/v1/users` | `GET`, `POST` | Allow | `403` | `403` | Admin user management only |
| **Users** | `/api/v1/users/{user_id}` | `PATCH` | Allow | `403` | `403` | Can deactivate user (`is_active=false`) |
| **HR / Org** | `/api/v1/organizations`, `/departments`, `/designations`, `/grades` | `GET` | Allow | Allow | Allow | Reference lookups for authenticated users |
| **Employees** | `/api/v1/employees` | `GET`, `POST` | Allow | Allow | `403` | Directory listing & onboarding |
| **Employees** | `/api/v1/employees/me` | `GET` | Allow | Allow | Allow | Returns caller's own employee record |
| **Employees** | `/api/v1/employees/{employee_id}` | `GET` | Allow | Allow | **Self only** | `EMPLOYEE` gets `403` if `employee_id != caller.employee_id` |
| **Employees** | `/api/v1/employees/{employee_id}` | `PATCH`, `DELETE` | Allow | Allow | `403` | HR / Admin only |
| **Salary** | `/api/v1/salary-structures` | `GET` | Allow | Allow | Allow | Reference salary structure bands |
| **Salary** | `/api/v1/employees/{id}/salary`, `/salary-history`, `/ctc-breakdown` | `GET` | Allow | Allow | **Self only** | `EMPLOYEE` gets `403` for other employees |
| **Salary** | `/api/v1/employees/{id}/salary/assign`, `/revise` | `POST` | Allow | Allow | `403` | HR / Admin only |
| **Attendance** | `/api/v1/holidays`, `/leave-types` | `GET` | Allow | Allow | Allow | Reference calendars & leave types |
| **Attendance** | `/api/v1/attendance/check-in`, `/check-out`, `/leave-requests` | `POST` | Allow | Allow | Allow | Employees log time & apply for leave |
| **Attendance** | `/api/v1/leave-requests/{id}/approve`, `/reject` | `POST` | Allow | Allow | `403` | HR / Admin approval workflow |
| **Payroll** | `/api/v1/payroll/runs`, `/runs/{id}`, `/runs/{id}/process` | `GET`, `POST` | Allow | Allow | `403` | HR / Admin payroll processing |
| **Payroll** | `/api/v1/payroll/runs/{id}/approve`, `/mark-paid`, `/reverse` | `POST` | Allow | Allow | `403` | Posts/reverses atomic ledger journal entry |
| **Payslips** | `/api/v1/payslips/{employee_id}/{run_id}` (JSON & `.pdf`) | `GET` | Allow | Allow | **Self only** | Strict ownership check (`403` for strangers) |
| **Ledger** | `/api/v1/ledger/accounts`, `/entries`, `/trial-balance`, `/pnl`, `/balance-sheet` | `GET`, `POST` | Allow | `403` | `403` | Finance / Admin accounting books |
| **Billing (AR)** | `/api/v1/clients`, `/invoices`, `/invoices/{id}/send`, `/pay`, `/cancel` | `GET`, `POST` | Allow | `403` | `403` | Accounts Receivable (Check 3 -> `1100`) |
| **Expenses (AP)** | `/api/v1/vendors`, `/expenses`, `/spend-report`, `/duplicates` | `GET`, `POST` | Allow | `403` | `403` | Accounts Payable (Check 4 -> `2001`) |
| **Expenses (AP)** | `/api/v1/expenses/{id}/approve`, `/pay` | `POST` | Allow | `403` | `403` | Separation of duties (`submitted_by != approved_by`) |
| **Reconciliation** | `/api/v1/reports/receivables-reconciliation`, `/payables-reconciliation`, `/payroll-ledger-reconciliation` | `GET` | Allow | Allow (Payroll) | `403` | Automated ledger vs sub-ledger checks |
| **Tax Rules** | `/api/v1/tax/slabs`, `/rules`, `/calculate`, `/reports/{pf\|esi\|tds}` | `GET` | Allow | Allow | `403` | Read tax slabs, rules, calculations & statutory reports |
| **Tax Admin** | `/api/v1/tax/slabs/{id}`, `/changes` | `PATCH`, `GET` | Allow | `403` | `403` | Admin-only rule changes & audit trail (`strict=True`) |
| **Financial Reports** | `/api/v1/ledger/reports/trial-balance`, `/profit-and-loss`, `/balance-sheet` | `GET` | Allow | `403` | `403` | Board financial statements (Task 15) |
