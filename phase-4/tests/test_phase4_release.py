"""Tests for Task 16 & Task 17:
- Background 18-month payroll job queue and progress endpoint (`/api/v1/payroll/jobs*`)
- Weakest coverage areas: attendance CRUD & leave workflow (`app/api/attendance.py`),
  user management (`app/api/users.py`), ledger & reconciliation endpoints (`app/api/ledger.py`),
  and UX Portal (`/` and `/ui`).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models.attendance import Holiday, LeaveBalance, LeaveType
from app.models.hr import Department, Employee, Role, User
from app.models.payroll import PayrollRun
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.models.tax import StatutoryRate, TaxParameter, TaxSlab
from app.core.security import create_access_token, hash_password


def _seed_mini_payroll_env(db):
    """Seed minimal tax rules, department, role, employee, salary structure, and admin user."""
    db.add(Department(department_id="D01", department_name="Engineering", cost_center="CC-001"))
    db.flush()
    db.add(Role(department_id="D01", role_id="R001", role_title="Engineer", level=2, overtime_eligible="Y"))
    db.flush()
    db.add(
        Employee(
            employee_id="EMP-0001",
            first_name="Asha",
            last_name="Rao",
            full_name="Asha Rao",
            work_email="asha.rao@znova-demo.example",
            hire_date=date(2024, 1, 1),
            employment_status="Active",
            employment_type="Permanent",
            department_id="D01",
            role_id="R001",
            pf_applicable="Y",
            esi_applicable="N",
        )
    )
    db.flush()
    db.add(
        User(
            user_id="U-0001",
            employee_id="EMP-0001",
            username="asha.rao@znova-demo.example",
            role="ADMIN",
            password_hash=hash_password("Zenith#EMP-0001"),
            is_active=True,
            mfa_enabled=False,
        )
    )
    db.flush()

    components = [
        ("COMP-01", "Basic", "40000.00"),
        ("COMP-02", "HRA", "20000.00"),
        ("COMP-03", "Conveyance", "3000.00"),
        ("COMP-04", "Medical", "2500.00"),
        ("COMP-05", "Special Allowance", "34500.00"),
    ]
    for cid, name, _ in components:
        db.add(SalaryComponent(
            component_id=cid,
            component_name=name,
            component_type="Fixed",
            taxable="Y",
            is_fixed="Y",
        ))
    db.flush()

    db.add(
        SalaryRevision(
            revision_id="REV-0001",
            employee_id="EMP-0001",
            effective_from=date(2024, 1, 1),
            revision_reason="JOINING",
            new_annual_fixed=Decimal("1200000.00"),
        )
    )
    db.flush()
    for idx, (cid, name, amt) in enumerate(components, start=1):
        db.add(
            SalaryStructure(
                structure_id=f"SS-000{idx}",
                revision_id="REV-0001",
                employee_id="EMP-0001",
                component_id=cid,
                component_name=name,
                component_type="Fixed",
                effective_from=date(2024, 1, 1),
                monthly_amount=Decimal(amt),
            )
        )

    # Seed tax slabs, parameters, and statutory rates
    slabs = [
        ("TS-001", Decimal("0"), Decimal("400000"), Decimal("0")),
        ("TS-002", Decimal("400000"), Decimal("800000"), Decimal("5")),
        ("TS-003", Decimal("800000"), Decimal("1200000"), Decimal("10")),
        ("TS-004", Decimal("1200000"), None, Decimal("15")),
    ]
    for sid, low, high, rate in slabs:
        db.add(TaxSlab(
            slab_id=sid,
            regime="NEW",
            financial_year="FY2025-26",
            income_from=low,
            income_to=high,
            rate_percent=rate,
            effective_from=date(2025, 4, 1),
        ))
    for k, v in [("standard_deduction", "75000"), ("rebate_threshold_taxable", "1200000"), ("health_education_cess_percent", "4")]:
        db.add(TaxParameter(
            parameter=k,
            value=Decimal(v),
            effective_from=date(2025, 4, 1),
        ))
    for k, v in [
        ("pf_employee_rate", "0.12"),
        ("pf_employer_rate", "0.12"),
        ("pf_wage_ceiling_monthly", "15000"),
        ("esi_employee_rate", "0.0075"),
        ("esi_employer_rate", "0.0325"),
        ("esi_wage_limit_monthly", "21000"),
        ("professional_tax_monthly", "200"),
        ("professional_tax_gross_threshold", "15000"),
        ("overtime_multiplier", "1.5"),
        ("overtime_monthly_cap_hours", "20"),
        ("working_hours_per_month", "176"),
    ]:
        db.add(StatutoryRate(parameter=k, value=Decimal(v), effective_from=date(2025, 4, 1)))
    db.commit()


def _admin_headers(db) -> dict[str, str]:
    user = db.get(User, "U-0001")
    token, _ = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}


def test_background_payroll_bulk_job_and_progress_endpoint(client, db):
    """Task 16: Enqueue bulk payroll job, poll progress endpoint, and verify completion & totals."""
    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)

    # Enqueue a 3-month subset synchronously or asynchronously and verify progress
    r = client.post(
        "/api/v1/payroll/jobs/bulk-run",
        headers=headers,
        json={"months": ["2025-04", "2025-05", "2025-06"], "sync": True},
    )
    assert r.status_code == 202
    job = r.json()
    job_id = job["job_id"]
    assert job["status"] == "COMPLETED"
    assert job["total_months"] == 3
    assert job["completed_months"] == 3
    assert job["percent_complete"] == 100.0
    assert job["employees_processed"] == 3
    assert Decimal(job["total_gross"]) == Decimal("300000.00")

    # Poll progress endpoint by job_id and 'latest'
    r_prog = client.get(f"/api/v1/payroll/jobs/{job_id}", headers=headers)
    assert r_prog.status_code == 200
    prog = r_prog.json()
    assert prog["job_id"] == job_id
    assert prog["status"] == "COMPLETED"
    assert len(prog["runs"]) == 3

    r_latest = client.get("/api/v1/payroll/jobs/latest", headers=headers)
    assert r_latest.status_code == 200
    assert r_latest.json()["job_id"] == job_id

    # List jobs
    r_list = client.get("/api/v1/payroll/jobs", headers=headers)
    assert r_list.status_code == 200
    assert any(j["job_id"] == job_id for j in r_list.json())

    # Unknown job returns 404
    r_404 = client.get("/api/v1/payroll/jobs/JOB-NONEXISTENT", headers=headers)
    assert r_404.status_code == 404

    # Invalid months format returns 422
    r_bad = client.post("/api/v1/payroll/jobs/bulk-run", headers=headers, json={"months": ["bad"]})
    assert r_bad.status_code == 422


def test_background_payroll_async_thread_execution(client, db):
    """Task 16: Verify asynchronous background execution without sync=True completes and updates progress."""
    import time
    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)

    r = client.post(
        "/api/v1/payroll/jobs/bulk-run",
        headers=headers,
        json={"months": ["2025-07", "2025-08"]},
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    for _ in range(30):
        p = client.get(f"/api/v1/payroll/jobs/{job_id}", headers=headers).json()
        if p["status"] == "COMPLETED":
            break
        time.sleep(0.1)
    assert p["status"] == "COMPLETED"
    assert p["completed_months"] == 2
    assert p["percent_complete"] == 100.0


def test_attendance_api_endpoints_weakest_area_coverage(client, db, org):
    """Task 16: Add comprehensive tests for app/api/attendance.py (weakest coverage module at 51%)."""
    db.add_all([
        Holiday(holiday_date=date(2026, 8, 15), holiday_name="Independence Day", holiday_type="NATIONAL", weekday="Saturday"),
        LeaveType(leave_type_code="CL", leave_type_name="Casual Leave", pay_type="PAID", annual_quota_days=12, carry_forward_allowed="N", max_carry_forward_days=0),
        LeaveBalance(
            employee_id="EMP-0001",
            financial_year="FY2026-27",
            as_of_date=date(2026, 9, 30),
            cl_entitlement=12,
            cl_used=2,
            cl_balance=10,
            sl_entitlement=10,
            sl_used=0,
            sl_balance=10,
            el_used_fy=0,
            el_balance=Decimal("15.0"),
            pending_days=0,
        ),
    ])
    db.commit()

    # 1. Create attendance record
    r_create = client.post(
        "/api/v1/attendance",
        json={
            "employee_id": "EMP-0001",
            "attendance_date": "2026-09-01",
            "status": "PRESENT",
            "hours_worked": "8.5",
            "overtime_hours": "0.5",
            "department_id": "D01",
        },
    )
    assert r_create.status_code == 201
    assert r_create.json()["status"] == "PRESENT"

    # 2. List attendance with YYYY-MM and year+month
    r_list = client.get("/api/v1/attendance?employee_id=EMP-0001&month=2026-09")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    r_list2 = client.get("/api/v1/attendance?employee=EMP-0001&year=2026&month=9")
    assert r_list2.status_code == 200
    assert len(r_list2.json()) == 1

    # Validation errors on missing query params
    assert client.get("/api/v1/attendance?month=2026-09").status_code == 422
    assert client.get("/api/v1/attendance?employee_id=EMP-0001").status_code == 422
    assert client.get("/api/v1/attendance/summary?month=2026-09").status_code == 422
    assert client.get("/api/v1/attendance/summary?employee_id=EMP-0001&month=9").status_code == 422

    # Summary with integer year + month
    r_sum = client.get("/api/v1/attendance/summary?employee_id=EMP-0001&year=2026&month=9")
    assert r_sum.status_code == 200
    assert r_sum.json()["days_present"] == 1

    # 3. Holidays & Leave types & Leave balance
    r_hol = client.get("/api/v1/holidays?year=2026")
    assert r_hol.status_code == 200
    assert len(r_hol.json()) == 1

    r_lt = client.get("/api/v1/leave/types")
    assert r_lt.status_code == 200
    assert len(r_lt.json()) == 1

    assert client.get("/api/v1/leave/balance").status_code == 422
    assert client.get("/api/v1/leave/balance?employee_id=EMP-9999").status_code == 404
    r_bal = client.get("/api/v1/leave/balance?employee_id=EMP-0001&financial_year=FY2026-27")
    assert r_bal.status_code == 200
    assert r_bal.json()["cl_balance"] == 10

    # 4. Leave request lifecycle: apply -> list -> reject -> apply another -> cancel
    r_req = client.post(
        "/api/v1/leave/requests",
        json={
            "leave_request_id": "LR-TEST-01",
            "employee_id": "EMP-0001",
            "leave_type_code": "CL",
            "start_date": "2026-09-10",
            "end_date": "2026-09-11",
            "reason": "Personal work",
        },
    )
    assert r_req.status_code == 201

    r_lreqs = client.get("/api/v1/leave/requests?employee_id=EMP-0001&status=pending")
    assert r_lreqs.status_code == 200
    assert len(r_lreqs.json()) == 1

    r_rej = client.post("/api/v1/leave/requests/LR-TEST-01/reject", json={"approver_id": "EMP-0002"})
    assert r_rej.status_code == 200
    assert r_rej.json()["status"].lower() == "rejected"

    # Re-rejecting an already decided leave request returns 422
    assert client.post("/api/v1/leave/requests/LR-TEST-01/reject", json={"approver_id": "EMP-0002"}).status_code == 422

    # Create another request and cancel it
    client.post(
        "/api/v1/leave/requests",
        json={
            "leave_request_id": "LR-TEST-02",
            "employee_id": "EMP-0001",
            "leave_type_code": "CL",
            "start_date": "2026-09-14",
            "end_date": "2026-09-14",
            "reason": "Medical appointment",
        },
    )
    r_can = client.post("/api/v1/leave/requests/LR-TEST-02/cancel")
    assert r_can.status_code == 200
    assert r_can.json()["status"].lower() == "cancelled"
    assert client.post("/api/v1/leave/requests/LR-NONEXISTENT/cancel").status_code == 422


def test_users_api_crud_and_validation(client, db, org):
    """Task 16: Cover app/api/users.py (create user, filter users, update role/password/active, validation errors)."""
    db.add(
        User(
            user_id="U-0001",
            employee_id="EMP-0001",
            username="asha.rao@znova-demo.example",
            role="ADMIN",
            password_hash=hash_password("Zenith#EMP-0001"),
            is_active=True,
            mfa_enabled=False,
        )
    )
    db.commit()
    headers = _admin_headers(db)

    # Create user for EMP-0002
    r_create = client.post(
        "/api/v1/users",
        headers=headers,
        json={"employee_id": "EMP-0002", "username": "ravi.nair@znova-demo.example", "role": "HR"},
    )
    assert r_create.status_code == 201
    u2 = r_create.json()
    assert u2["role"] == "HR"

    # Duplicate username -> 409; invalid role -> 422; unknown employee -> 422
    assert client.post(
        "/api/v1/users",
        headers=headers,
        json={"employee_id": "EMP-0003", "username": "ravi.nair@znova-demo.example", "role": "EMPLOYEE"},
    ).status_code == 409
    assert client.post(
        "/api/v1/users",
        headers=headers,
        json={"employee_id": "EMP-0003", "username": "meera@znova-demo.example", "role": "SUPERUSER"},
    ).status_code == 422
    assert client.post(
        "/api/v1/users",
        headers=headers,
        json={"employee_id": "EMP-9999", "username": "ghost@znova-demo.example", "role": "EMPLOYEE"},
    ).status_code == 422

    # List users with role and is_active filters
    r_list = client.get("/api/v1/users?role=HR&is_active=true", headers=headers)
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 1

    # Patch user role, password, and active status
    r_patch = client.patch(
        f"/api/v1/users/{u2['user_id']}",
        headers=headers,
        json={"role": "EMPLOYEE", "password": "NewPassword#123", "is_active": False},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["role"] == "EMPLOYEE"
    assert r_patch.json()["is_active"] is False

    # Patch validation errors
    assert client.patch("/api/v1/users/U-9999", headers=headers, json={"role": "HR"}).status_code == 404
    assert client.patch(f"/api/v1/users/{u2['user_id']}", headers=headers, json={"role": "BAD"}).status_code == 422


def test_payroll_lifecycle_and_ux_portal_routes(client, db):
    """Task 16 & 17: Cover payroll process/pay/items/adjustments endpoints and UX portal (`/`, `/ui`)."""
    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)

    # UX portal endpoints
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "LedgerForge" in r_root.text

    r_ui = client.get("/ui")
    assert r_ui.status_code == 200
    assert "Interactive Payslip Viewer" in r_ui.text

    # Create DRAFT payroll run, process it, fetch items, add adjustment, calculate dry-run
    r_run = client.post("/api/v1/payroll/runs", headers=headers, json={"month": "2026-09", "process": False})
    assert r_run.status_code == 200
    run_id = r_run.json()["run_id"]

    r_proc = client.post(f"/api/v1/payroll/runs/{run_id}/process", headers=headers)
    assert r_proc.status_code == 200
    assert r_proc.json()["status"] == "PROCESSED"

    r_get = client.get(f"/api/v1/payroll/runs/{run_id}", headers=headers)
    assert r_get.status_code == 200

    r_items = client.get(f"/api/v1/payroll/items/EMP-0001?run_id={run_id}", headers=headers)
    assert r_items.status_code == 200
    assert len(r_items.json()) == 1

    r_adj = client.post(
        "/api/v1/payroll/adjustments",
        headers=headers,
        json={"run_id": run_id, "employee_id": "EMP-0001", "variable_pay": "5000.00", "variable_pay_type": "BONUS"},
    )
    assert r_adj.status_code == 201
    r_ladj = client.get(f"/api/v1/payroll/adjustments?run_id={run_id}&employee_id=EMP-0001", headers=headers)
    assert r_ladj.status_code == 200
    assert len(r_ladj.json()) == 1


def test_production_jwt_secret_guard():
    """Task 17 B: Verify ENV=production rejects missing/default/weak JWT secrets while local dev continues to work."""
    import pytest
    from app.core.config import DEFAULT_DEV_JWT_SECRET, Settings

    # Local dev with default secret succeeds
    local_cfg = Settings(env="local", jwt_secret=DEFAULT_DEV_JWT_SECRET)
    assert local_cfg.env == "local"

    # Production with default secret raises ValueError
    with pytest.raises(ValueError, match="JWT_SECRET must be explicitly set"):
        Settings(env="production", jwt_secret=DEFAULT_DEV_JWT_SECRET)

    # Production with blank or short weak secret raises ValueError
    with pytest.raises(ValueError, match="JWT_SECRET must be explicitly set"):
        Settings(env="production", jwt_secret="short-secret")

    # Production with strong non-default secret succeeds and normalizes postgres:// URL
    prod_cfg = Settings(
        env="production",
        jwt_secret="a-very-strong-production-signing-key-2026-znt",
        database_url="postgres://user:pass@host:5432/dbname",
    )
    assert prod_cfg.database_url == "postgresql+psycopg://user:pass@host:5432/dbname"


def test_redis_disabled_and_unconfigured_production_fallback(client, db, monkeypatch):
    """Task 17 C: Verify Redis-disabled mode skips Redis connections and uses in-process fallback cleanly."""
    from app.core.config import Settings
    from app.services import job_service

    # 1. Explicit REDIS_URL=disabled
    cfg_disabled = Settings(env="local", redis_url="disabled")
    assert job_service.is_redis_enabled(cfg_disabled) is False

    # 2. Blank REDIS_URL=""
    cfg_blank = Settings(env="local", redis_url="")
    assert job_service.is_redis_enabled(cfg_blank) is False

    # 3. ENV=production with unconfigured default local Compose hostname `redis://redis:6379/0`
    cfg_prod_default_redis = Settings(
        env="production",
        jwt_secret="a-very-strong-production-signing-key-2026-znt",
        redis_url="redis://redis:6379/0",
    )
    assert job_service.is_redis_enabled(cfg_prod_default_redis) is False

    # 4. Monkeypatch get_settings in job_service to simulate REDIS_URL=disabled and verify health + job queue
    monkeypatch.setattr(job_service, "get_settings", lambda: cfg_disabled)
    assert job_service.get_redis_client() is None
    assert job_service.check_queue_health() == {"redis": "not_configured", "worker": "in_process_fallback"}

    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["checks"]["redis"] == "not_configured"
    assert r_health.json()["checks"]["worker"] == "in_process_fallback"

    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)
    r_job = client.post(
        "/api/v1/payroll/jobs/bulk-run",
        headers=headers,
        json={"months": ["2025-04"], "sync": True},
    )
    assert r_job.status_code == 202
    assert r_job.json()["status"] == "COMPLETED"
    assert r_job.json()["completed_months"] == 1


def test_task18_health_db_failure_detection_and_report_caching(client, db, accounts, monkeypatch):
    """Task 18: Verify /api/v1/health detects a database failure (status=degraded) and financial report cache works."""
    from datetime import date
    from app.services import financial_reports, ledger_service

    # 1. Post a balanced journal entry and verify trial balance caching
    financial_reports.clear_report_cache()
    ledger_service.create_journal_entry(
        db,
        entry_date=date(2026, 9, 15),
        description="Test caching entry",
        lines=[
            {"account_code": "5101", "debit": "10000.00", "credit": "0.00"},
            {"account_code": "1001", "debit": "0.00", "credit": "10000.00"},
        ],
    )
    db.commit()

    r_tb1 = client.get("/api/v1/ledger/reports/trial-balance")
    assert r_tb1.status_code == 200
    assert r_tb1.json().get("cached") is False

    r_tb2 = client.get("/api/v1/ledger/reports/trial-balance")
    assert r_tb2.status_code == 200
    assert r_tb2.json().get("cached") is True

    # Posting a new entry invalidates the cache automatically
    ledger_service.create_journal_entry(
        db,
        entry_date=date(2026, 9, 16),
        description="Cache invalidation entry",
        lines=[
            {"account_code": "5101", "debit": "5000.00", "credit": "0.00"},
            {"account_code": "1001", "debit": "0.00", "credit": "5000.00"},
        ],
    )
    db.commit()
    r_tb3 = client.get("/api/v1/ledger/reports/trial-balance")
    assert r_tb3.status_code == 200
    assert r_tb3.json().get("cached") is False

    # 2. Simulate database failure in /api/v1/health
    def _broken_execute(*_args, **_kwargs):
        raise RuntimeError("Database connection lost")

    monkeypatch.setattr(db, "execute", _broken_execute)
    from app.api.health import health
    res = health(db=db)
    assert res["status"] == "degraded"
    assert res["checks"]["database"] == "error"


def test_task19_exports_csv_xlsx_json_and_incremental(client, db, accounts):
    """Task 19: Verify /api/v1/exports/{employees,payroll,ledger,incremental} in CSV, XLSX, and JSON formats."""
    from datetime import date
    from app.services import ledger_service

    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)

    # Create a payroll run and journal entry
    client.post("/api/v1/payroll/runs", headers=headers, json={"month": "2026-09", "process": True})
    ledger_service.create_journal_entry(
        db,
        entry_date=date(2026, 9, 20),
        description="Export test entry",
        lines=[
            {"account_code": "5001", "debit": "100000.00", "credit": "0.00", "cost_center_department_id": "D01"},
            {"account_code": "2100", "debit": "0.00", "credit": "100000.00"},
        ],
        source_type="PAYROLL_RUN",
        source_id="PR-2026-09",
    )
    db.commit()

    # 1. Employees export (CSV, XLSX, JSON)
    r_emp_csv = client.get("/api/v1/exports/employees?format=csv&from=2020-01-01&to=2026-12-31&department_id=D01", headers=headers)
    assert r_emp_csv.status_code == 200
    assert "EMP-0001" in r_emp_csv.text
    assert r_emp_csv.headers["X-Export-Row-Count"] == "1"

    r_emp_xlsx = client.get("/api/v1/exports/employees?format=xlsx", headers=headers)
    assert r_emp_xlsx.status_code == 200
    assert r_emp_xlsx.headers["content-type"].startswith("application/vnd.openxmlformats")

    r_emp_json = client.get("/api/v1/exports/employees?format=json", headers=headers)
    assert r_emp_json.status_code == 200
    assert r_emp_json.json()["count"] == 1

    # 2. Payroll export (CSV & JSON)
    r_pay_csv = client.get("/api/v1/exports/payroll?format=csv&run_id=PR-2026-09", headers=headers)
    assert r_pay_csv.status_code == 200
    assert "PR-2026-09" in r_pay_csv.text
    assert r_pay_csv.headers["X-Export-Row-Count"] == "1"

    r_pay_json = client.get("/api/v1/exports/payroll?format=json&from=2026-09-01&to=2026-09-30", headers=headers)
    assert r_pay_json.status_code == 200
    assert r_pay_json.json()["count"] == 1

    # 3. Ledger export (CSV & JSON)
    r_led_csv = client.get("/api/v1/exports/ledger?format=csv&from=2026-09-01&to=2026-09-30&source_type=PAYROLL_RUN", headers=headers)
    assert r_led_csv.status_code == 200
    assert "5001" in r_led_csv.text
    assert r_led_csv.headers["X-Export-Row-Count"] == "2"

    # Invalid format returns 422
    assert client.get("/api/v1/exports/employees?format=xml", headers=headers).status_code == 422

    # 4. Incremental export since 2026-09-01
    r_inc = client.get("/api/v1/exports/incremental?since=2026-09-01", headers=headers)
    assert r_inc.status_code == 200
    inc = r_inc.json()
    assert inc["since"] == "2026-09-01"
    assert inc["counts"]["payroll_runs"] >= 1
    assert inc["counts"]["journal_entries"] >= 1


def test_task19_every_openapi_endpoint_has_example_and_task20_final_challenge(client, db, accounts):
    """Task 19 & 20: Verify every operation in /openapi.json has an example and test Final Challenge report."""
    from datetime import date
    from app.services import ledger_service

    # 1. Verify every operation in /openapi.json has an example
    r_schema = client.get("/openapi.json")
    assert r_schema.status_code == 200
    schema = r_schema.json()
    for path, path_item in schema.get("paths", {}).items():
        for method, op in path_item.items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            for param in op.get("parameters", []):
                assert "example" in param or "examples" in param, f"Missing parameter example on {method.upper()} {path} ({param.get('name')})"
            responses = op.get("responses", {})
            for code in ("200", "201", "202"):
                if code in responses and "application/json" in responses[code].get("content", {}):
                    media = responses[code]["content"]["application/json"]
                    assert "example" in media or "examples" in media, f"Missing response example on {method.upper()} {path}"

    # 2. Verify Task 20 Final Challenge: Departmental Payroll Cost & Cost-Center Ledger Reconciliation Report
    _seed_mini_payroll_env(db)
    headers = _admin_headers(db)

    r_run = client.post("/api/v1/payroll/runs", headers=headers, json={"month": "2026-09", "process": True})
    assert r_run.status_code == 200
    run_data = r_run.json()

    # Post matching PAYROLL_RUN journal entry for D01
    emp_cost = run_data["total_employer_cost"]
    ledger_service.create_journal_entry(
        db,
        entry_date=date(2026, 9, 30),
        description="Payroll Run PR-2026-09",
        lines=[
            {"account_code": "5001", "debit": emp_cost, "credit": "0.00", "cost_center_department_id": "D01"},
            {"account_code": "2100", "debit": "0.00", "credit": emp_cost},
        ],
        source_type="PAYROLL_RUN",
        source_id="PR-2026-09",
    )
    db.commit()

    r_rep = client.get("/api/v1/reports/department-payroll-cost?month=2026-09", headers=headers)
    assert r_rep.status_code == 200
    rep = r_rep.json()
    assert rep["run_id"] == "PR-2026-09"
    assert rep["reconciled_with_ledger"] is True
    assert rep["max_department_diff"] == "0.00"
    assert len(rep["departments"]) == 1
    assert rep["departments"][0]["department_id"] == "D01"
    assert rep["departments"][0]["share_of_total_cost_percent"] == "100.00"


def test_enterprise_ui_redesign_version_consistency_and_navigation(client, db):
    """Verify UI redesign renders authoritative release version, 6 enterprise workspace tabs,
    bulk payroll confirmation guard, and preserves all smoke_test selectors without leaking tokens."""
    from app.core.config import get_settings

    settings = get_settings()
    for route in ("/", "/ui"):
        r = client.get(route)
        assert r.status_code == 200
        html = r.text
        # Authoritative version from settings (not stale hardcoded v1.0.0-rc1)
        assert f"Release v{settings.version}" in html
        assert "v1.0.0-rc1" not in html
        # All 6 workspace tabs present
        assert 'id="tab-dashboard"' in html
        assert 'id="tab-employees"' in html
        assert 'id="tab-payroll"' in html
        assert 'id="tab-payslips"' in html
        assert 'id="tab-reports"' in html
        assert 'id="tab-health"' in html
        # Bulk 18-month job confirmation modal and separation from individual dry-run
        assert 'id="bulk-confirm-modal"' in html
        assert "requestBulkJobConfirmation" in html
        assert "confirmAndStartBulkJob" in html
        # Smoke test & backward-compatible IDs preserved
        for required_id in (
            'id="login-form"',
            'id="username"',
            'id="password"',
            'id="login-btn"',
            'id="auth-status"',
            'id="run-month"',
            'id="calc-emp"',
            'id="job-bar"',
            'id="payroll-status"',
            'id="payslip-container"',
        ):
            assert required_id in html
        # No hardcoded JWT tokens or secret keys in rendered HTML
        assert "eyJhbGci" not in html
        assert settings.jwt_secret not in html


def test_employee_directory_search_by_id_name_email_and_filters(client, db):
    """Verify Employee Directory API supports searching by Employee ID (q=EMP-0002), name, email,
    department filter, status filter, and pagination."""
    _seed_mini_payroll_env(db)
    db.add(Department(department_id="D02", department_name="Finance", cost_center="CC-002"))
    db.flush()
    db.add(Role(department_id="D02", role_id="R002", role_title="Analyst", level=2, overtime_eligible="N"))
    db.flush()
    db.add(
        Employee(
            employee_id="EMP-0002",
            first_name="Ravi",
            last_name="Nair",
            full_name="Ravi Nair",
            work_email="ravi.nair@znova-demo.example",
            hire_date=date(2024, 3, 15),
            employment_status="Active",
            employment_type="Permanent",
            department_id="D02",
            role_id="R002",
            pf_applicable="Y",
            esi_applicable="N",
        )
    )
    db.commit()
    headers = _admin_headers(db)

    # Search by exact or partial Employee ID
    r_id = client.get("/api/v1/employees?q=EMP-0002", headers=headers)
    assert r_id.status_code == 200
    data_id = r_id.json()
    assert data_id["total"] == 1
    assert data_id["items"][0]["employee_id"] == "EMP-0002"

    # Search by Employee name
    r_name = client.get("/api/v1/employees?q=Asha", headers=headers)
    assert r_name.status_code == 200
    assert r_name.json()["total"] == 1
    assert r_name.json()["items"][0]["employee_id"] == "EMP-0001"

    # Search by work email
    r_email = client.get("/api/v1/employees?q=ravi.nair", headers=headers)
    assert r_email.status_code == 200
    assert r_email.json()["total"] == 1
    assert r_email.json()["items"][0]["employee_id"] == "EMP-0002"

    # Filter by department_id
    r_dept = client.get("/api/v1/employees?department_id=D02", headers=headers)
    assert r_dept.status_code == 200
    assert r_dept.json()["total"] == 1
    assert r_dept.json()["items"][0]["department_id"] == "D02"

    # Pagination check
    r_page = client.get("/api/v1/employees?page=1&size=1", headers=headers)
    assert r_page.status_code == 200
    assert r_page.json()["total"] == 2
    assert len(r_page.json()["items"]) == 1


def test_payroll_period_consistency_and_rbac_directory_access(client, db):
    """Verify payroll calculation period consistency (2026-05 vs 2026-09) and RBAC enforcement for
    ADMIN vs EMPLOYEE roles across Employee Directory, Profile, Payroll Calculation, and Payslips."""
    _seed_mini_payroll_env(db)
    db.add(
        Employee(
            employee_id="EMP-0002",
            first_name="Ravi",
            last_name="Nair",
            full_name="Ravi Nair",
            work_email="ravi.nair@znova-demo.example",
            hire_date=date(2024, 3, 15),
            employment_status="Active",
            employment_type="Permanent",
            department_id="D01",
            role_id="R001",
            pf_applicable="Y",
            esi_applicable="N",
        )
    )
    db.flush()
    emp_user = User(
        user_id="U-0002",
        employee_id="EMP-0002",
        username="ravi.nair@znova-demo.example",
        role="EMPLOYEE",
        password_hash=hash_password("Zenith#EMP-0002"),
        is_active=True,
        mfa_enabled=False,
    )
    db.add(emp_user)
    db.commit()

    admin_headers = _admin_headers(db)
    emp_token, _ = create_access_token(emp_user)
    emp_headers = {"Authorization": f"Bearer {emp_token}"}

    # 1. Payroll calculation for 2026-05 returns period_start=2026-05-01 and run_id=PR-2026-05
    r_calc_may = client.post(
        "/api/v1/payroll/calculate",
        headers=admin_headers,
        json={"employee_id": "EMP-0001", "month": "2026-05", "run_id": "PR-2026-05"},
    )
    assert r_calc_may.status_code == 200
    may_item = r_calc_may.json()
    assert may_item["employee_id"] == "EMP-0001"
    assert may_item["run_id"] == "PR-2026-05"
    assert may_item["period_start"].startswith("2026-05")

    # 2. Payroll calculation for 2026-09 returns period_start=2026-09-01 and run_id=PR-2026-09
    r_calc_sep = client.post(
        "/api/v1/payroll/calculate",
        headers=admin_headers,
        json={"employee_id": "EMP-0001", "month": "2026-09", "run_id": "PR-2026-09"},
    )
    assert r_calc_sep.status_code == 200
    sep_item = r_calc_sep.json()
    assert sep_item["employee_id"] == "EMP-0001"
    assert sep_item["run_id"] == "PR-2026-09"
    assert sep_item["period_start"].startswith("2026-09")

    # 3. RBAC: EMPLOYEE role can view own profile (EMP-0002) but is forbidden (403) from viewing EMP-0001
    #    or listing full company directory or triggering payroll calculations
    assert client.get("/api/v1/employees/EMP-0002", headers=emp_headers).status_code == 200
    assert client.get("/api/v1/employees/EMP-0001", headers=emp_headers).status_code == 403
    assert client.get("/api/v1/employees", headers=emp_headers).status_code == 403
    assert client.post(
        "/api/v1/payroll/calculate",
        headers=emp_headers,
        json={"employee_id": "EMP-0002", "month": "2026-05"},
    ).status_code == 403
    assert client.post(
        "/api/v1/payroll/jobs/bulk-run",
        headers=emp_headers,
        json={"months": ["2026-05"]},
    ).status_code == 403
