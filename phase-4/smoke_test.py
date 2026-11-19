"""Production Smoke Test Suite (Task 17 — `smoke_test.py`).

Verifies a live or local LedgerForge deployment end-to-end:
  1. GET  /api/v1/health         — service health, database connection, and version check
  2. GET  /docs                  — OpenAPI interactive documentation reachable
  3. GET  /ui                    — UX Portal HTML reachable
  4. POST /api/v1/auth/login     — JWT authentication for Admin user
  5. POST /api/v1/payroll/calculate — one payroll calculation (`EMP-0002` in `2026-09`) verified against exact Decimal figures
  6. GET  /api/v1/payslips/EMP-0002/PR-2026-09 — payslip JSON retrieval

Usage:
  python smoke_test.py --url http://localhost:8000
  python smoke_test.py --url https://your-live-service.onrender.com
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import httpx


def run_smoke_test(base_url: str, username: str, password: str, timeout: float = 30.0) -> int:
    base = base_url.rstrip("/")
    print(f"=== LedgerForge Production Smoke Test ===")
    print(f"Target Base URL : {base}")
    t0 = time.time()

    with httpx.Client(base_url=base, timeout=timeout, follow_redirects=True) as client:
        # 1. Health check
        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 200, f"Health check failed with HTTP {r_health.status_code}: {r_health.text}"
        h_body = r_health.json()
        assert h_body.get("status") == "ok", f"Health status is not ok: {h_body}"
        assert h_body.get("checks", {}).get("database") == "ok", f"Database check not ok: {h_body}"
        print(
            f"[PASS 1/6] GET  /api/v1/health -> HTTP 200 (status={h_body['status']}, "
            f"version={h_body.get('version')}, db={h_body['checks']['database']}, "
            f"redis={h_body['checks'].get('redis')}, worker={h_body['checks'].get('worker')})"
        )

        # 2. OpenAPI /docs
        r_docs = client.get("/docs")
        assert r_docs.status_code == 200, f"/docs returned HTTP {r_docs.status_code}"
        print(f"[PASS 2/6] GET  /docs -> HTTP 200 ({len(r_docs.text):,} bytes)")

        # 3. UX Portal /ui
        r_ui = client.get("/ui")
        assert r_ui.status_code == 200 and "LedgerForge" in r_ui.text, f"/ui failed: HTTP {r_ui.status_code}"
        print(f"[PASS 3/6] GET  /ui -> HTTP 200 ({len(r_ui.text):,} bytes, interactive payroll portal)")

        # 4. Login (JWT Bearer token)
        r_login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert r_login.status_code == 200, f"Login failed with HTTP {r_login.status_code}: {r_login.text}"
        auth_data = r_login.json()
        token = auth_data.get("access_token")
        assert token, "No access_token in login response"
        headers = {"Authorization": f"Bearer {token}"}
        print(
            f"[PASS 4/6] POST /api/v1/auth/login -> HTTP 200 "
            f"(user_id={auth_data.get('user_id')}, role={auth_data.get('role')}, expires_in={auth_data.get('expires_in')}s)"
        )

        # 5. One payroll calculation (EMP-0002 in 2026-09)
        r_calc = client.post(
            "/api/v1/payroll/calculate",
            headers=headers,
            json={"employee_id": "EMP-0002", "month": "2026-09"},
        )
        assert r_calc.status_code == 200, f"Payroll calculation failed with HTTP {r_calc.status_code}: {r_calc.text}"
        calc = r_calc.json()
        assert calc.get("employee_id") == "EMP-0002"
        assert calc.get("gross_pay") == "159050.00", f"Unexpected gross_pay: {calc.get('gross_pay')}"
        assert calc.get("total_deductions") == "16449.07", f"Unexpected total_deductions: {calc.get('total_deductions')}"
        assert calc.get("net_pay") == "142600.93", f"Unexpected net_pay: {calc.get('net_pay')}"
        print(
            f"[PASS 5/6] POST /api/v1/payroll/calculate -> HTTP 200 "
            f"(EMP-0002 2026-09: gross=INR {calc['gross_pay']}, deductions=INR {calc['total_deductions']}, net=INR {calc['net_pay']})"
        )

        # 6. Payslip fetch
        r_slip = client.get("/api/v1/payslips/EMP-0002/PR-2026-09", headers=headers)
        assert r_slip.status_code == 200, f"Payslip fetch failed with HTTP {r_slip.status_code}: {r_slip.text}"
        slip = r_slip.json()
        assert slip.get("net_pay") == "142600.93"
        print(
            f"[PASS 6/6] GET  /api/v1/payslips/EMP-0002/PR-2026-09 -> HTTP 200 "
            f"(employee={slip.get('employee_name')}, net_pay=INR {slip.get('net_pay')})"
        )

    elapsed = time.time() - t0
    print(f"=== ALL 6 SMOKE CHECKS PASSED in {elapsed:.2f}s ===")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LedgerForge production smoke tests.")
    parser.add_argument(
        "--url",
        default=os.getenv("SMOKE_TEST_URL", "http://localhost:8000"),
        help="Base URL of the deployed LedgerForge API (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("SMOKE_USERNAME", "sanjay.kumar@znova-demo.example"),
        help="Login username (default: sanjay.kumar@znova-demo.example)",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("SMOKE_PASSWORD", "Zenith#EMP-0099"),
        help="Login password",
    )
    args = parser.parse_args()
    sys.exit(run_smoke_test(args.url, args.username, args.password))


if __name__ == "__main__":
    main()
