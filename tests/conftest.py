import os

# Point the app at a dedicated test database BEFORE the app is imported.
_base = os.getenv("DATABASE_URL", "postgresql+psycopg://wos:wos@db:5432/ledgerforge")
TEST_DB = "ledgerforge_test"
_admin_url = _base.rsplit("/", 1)[0] + "/postgres"
os.environ["DATABASE_URL"] = _base.rsplit("/", 1)[0] + f"/{TEST_DB}"

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app import models as _models  # noqa: E402,F401
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    admin = psycopg.connect(_admin_url.replace("+psycopg", ""), autocommit=True)
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    admin.execute(f"CREATE DATABASE {TEST_DB}")
    Base.metadata.create_all(engine)
    yield
    engine.dispose()
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    admin.close()


@pytest.fixture(autouse=True)
def _clean():
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE payroll_adjustments, payroll_items, payroll_runs, "
            "attendance, leave_balances, leave_requests, leave_types, holidays, "
            "salary_structures, salary_revisions, salary_components, "
            "employee_assignments, users, employees, roles, departments CASCADE"
        ))


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def org(db):
    """Two departments, two roles and a small manager hierarchy."""
    from app.models.hr import Department, Employee, Role

    db.add_all([
        Department(department_id="D01", department_name="Engineering", cost_center="CC-001"),
        Department(department_id="D02", department_name="Finance", cost_center="CC-002"),
        Role(department_id="D01", role_id="R001", role_title="Engineer", level=2, overtime_eligible="N"),
        Role(department_id="D02", role_id="R002", role_title="Accountant", level=2, overtime_eligible="Y"),
    ])
    db.flush()
    from datetime import date

    boss = Employee(employee_id="EMP-0001", first_name="Asha", last_name="Rao", full_name="Asha Rao",
                    work_email="asha.rao@znova-demo.example", hire_date=date(2020, 1, 10),
                    employment_status="Active", department_id="D01", role_id="R001")
    db.add(boss)
    db.flush()
    db.add_all([
        Employee(employee_id="EMP-0002", first_name="Ravi", last_name="Nair", full_name="Ravi Nair",
                 work_email="ravi.nair@znova-demo.example", hire_date=date(2021, 3, 1),
                 employment_status="Active", department_id="D01", role_id="R001", manager_id="EMP-0001"),
        Employee(employee_id="EMP-0003", first_name="Meera", last_name="Iyer", full_name="Meera Iyer",
                 work_email="meera.iyer@znova-demo.example", hire_date=date(2022, 6, 15),
                 employment_status="Active", department_id="D02", role_id="R002", manager_id="EMP-0001"),
    ])
    db.commit()
