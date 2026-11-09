"""Tests for Task 13: Logins, bcrypt password hashing, 30-min JWT expiry, role matrix, and deactivated user refusal."""
from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.models.hr import User


@pytest.fixture
def role_users(org, accounts, db):
    """Seed one ADMIN (EMP-0001), one HR (EMP-0002), and one EMPLOYEE (EMP-0003) with bcrypt passwords."""
    get_settings().access_token_minutes = 30
    db.add_all([
        User(
            user_id="U-0001",
            employee_id="EMP-0001",
            username="asha.rao@znova-demo.example",
            role="ADMIN",
            password_hash=hash_password("Zenith#EMP-0001"),
            is_active=True,
            mfa_enabled=False,
        ),
        User(
            user_id="U-0002",
            employee_id="EMP-0002",
            username="ravi.nair@znova-demo.example",
            role="HR",
            password_hash=hash_password("Zenith#EMP-0002"),
            is_active=True,
            mfa_enabled=False,
        ),
        User(
            user_id="U-0003",
            employee_id="EMP-0003",
            username="meera.iyer@znova-demo.example",
            role="EMPLOYEE",
            password_hash=hash_password("Zenith#EMP-0003"),
            is_active=True,
            mfa_enabled=False,
        ),
    ])
    db.commit()


def _login(client, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    data = r.json()
    assert data["expires_in"] == 1800  # 30 minutes
    return {"Authorization": f"Bearer {data['access_token']}"}


def test_passwords_are_bcrypt_hashed_and_login_returns_30_min_jwt(client, db, role_users):
    u = db.get(User, "U-0001")
    assert u.password_hash != "Zenith#EMP-0001"
    assert u.password_hash.startswith("$2b$")
    assert verify_password("Zenith#EMP-0001", u.password_hash) is True
    assert verify_password("wrong-password", u.password_hash) is False

    # Bad password returns 401 with generic message
    r_bad = client.post("/api/v1/auth/login", json={"username": "asha.rao@znova-demo.example", "password": "wrong"})
    assert r_bad.status_code == 401

    # Valid login returns 30-min access token + refresh token
    r_ok = client.post(
        "/api/v1/auth/login",
        json={"username": "asha.rao@znova-demo.example", "password": "Zenith#EMP-0001"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["expires_in"] == 1800
    assert body["role"] == "ADMIN"

    # Refresh token endpoint issues a fresh pair
    r_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert r_ref.status_code == 200
    assert r_ref.json()["expires_in"] == 1800


def test_no_token_401_and_wrong_role_403_across_seven_routes(client, role_users):
    admin_h = _login(client, "asha.rao@znova-demo.example", "Zenith#EMP-0001")
    hr_h = _login(client, "ravi.nair@znova-demo.example", "Zenith#EMP-0002")
    emp_h = _login(client, "meera.iyer@znova-demo.example", "Zenith#EMP-0003")

    # 1. No token -> 401 on 7 protected routes
    protected_gets = [
        "/api/v1/auth/me",
        "/api/v1/users",
        "/api/v1/employees",
        "/api/v1/payroll/runs",
        "/api/v1/ledger/accounts",
        "/api/v1/expenses",
        "/api/v1/invoices",
    ]
    for path in protected_gets:
        r = client.get(path)
        assert r.status_code == 401, f"Expected 401 without token on {path}, got {r.status_code}"

    # 2. Wrong role -> 403 FORBIDDEN on 6 routes for EMPLOYEE
    for path in ["/api/v1/users", "/api/v1/employees", "/api/v1/payroll/runs", "/api/v1/ledger/accounts", "/api/v1/expenses", "/api/v1/invoices"]:
        r = client.get(path, headers=emp_h)
        assert r.status_code == 403, f"Expected 403 for EMPLOYEE on {path}, got {r.status_code}"

    # 3. Wrong role -> 403 FORBIDDEN on ADMIN-only routes for HR
    for path in ["/api/v1/users", "/api/v1/ledger/accounts", "/api/v1/expenses", "/api/v1/invoices"]:
        r = client.get(path, headers=hr_h)
        assert r.status_code == 403, f"Expected 403 for HR on {path}, got {r.status_code}"

    # 4. HR can access /employees and /payroll/runs (200 OK), ADMIN can access all (200 OK)
    assert client.get("/api/v1/employees", headers=hr_h).status_code == 200
    assert client.get("/api/v1/payroll/runs", headers=hr_h).status_code == 200
    for path in protected_gets:
        assert client.get(path, headers=admin_h).status_code == 200

    # 5. Employee ownership check: EMP-0003 can read own profile (/employees/me and /employees/EMP-0003)
    #    but gets 403 FORBIDDEN when trying to read EMP-0002's profile
    assert client.get("/api/v1/employees/me", headers=emp_h).status_code == 200
    assert client.get("/api/v1/employees/EMP-0003", headers=emp_h).status_code == 200
    assert client.get("/api/v1/employees/EMP-0002", headers=emp_h).status_code == 403


def test_deactivated_user_holding_valid_token_is_immediately_refused_401(client, role_users):
    admin_h = _login(client, "asha.rao@znova-demo.example", "Zenith#EMP-0001")
    emp_h = _login(client, "meera.iyer@znova-demo.example", "Zenith#EMP-0003")

    # Token works while user is active
    assert client.get("/api/v1/auth/me", headers=emp_h).status_code == 200

    # Admin deactivates U-0003 while U-0003 still holds an unexpired 30-minute JWT
    r_deact = client.patch("/api/v1/users/U-0003", json={"is_active": False}, headers=admin_h)
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False

    # The very next call with that unexpired token is refused with 401 UNAUTHENTICATED
    r_after = client.get("/api/v1/auth/me", headers=emp_h)
    assert r_after.status_code == 401
    assert "deactivated" in r_after.json()["error"]["message"].lower()
