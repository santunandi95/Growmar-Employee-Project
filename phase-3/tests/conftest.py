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
            "TRUNCATE tax_rule_changes, tax_slabs, tax_parameters, statutory_rates, "
            "expenses, vendors, invoice_payments, invoice_items, invoices, clients, "
            "journal_lines, journal_entries, chart_of_accounts, "
            "payroll_adjustments, payroll_items, payroll_runs, "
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
    from datetime import date
    from app.models.hr import Department, Employee, Role

    db.add_all([
        Department(department_id="D01", department_name="Engineering", cost_center="CC-001"),
        Department(department_id="D02", department_name="Finance", cost_center="CC-002"),
        Role(department_id="D01", role_id="R001", role_title="Engineer", level=2, overtime_eligible="N"),
        Role(department_id="D02", role_id="R002", role_title="Accountant", level=2, overtime_eligible="Y"),
    ])
    db.flush()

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


@pytest.fixture
def accounts(db):
    """Standard Chart of Accounts subset for ledger, payroll posting, and billing tests."""
    from app.models.ledger import Account

    rows = [
        ("1000", "Assets", "ASSET", "DEBIT", None, "Y", "BS", "Y"),
        ("1001", "Primary Bank Account - Operating", "ASSET", "DEBIT", "1000", "N", "BS", "Y"),
        ("1100", "Accounts Receivable - Trade", "ASSET", "DEBIT", "1000", "N", "BS", "Y"),
        ("1200", "GST Input Tax Credit", "ASSET", "DEBIT", "1000", "N", "BS", "Y"),
        ("1300", "Employee Advances & Loans", "ASSET", "DEBIT", "1000", "N", "BS", "Y"),
        ("2000", "Liabilities", "LIABILITY", "CREDIT", None, "Y", "BS", "Y"),
        ("2001", "Accounts Payable - Vendors", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2100", "Salaries Payable", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2110", "PF Payable", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2120", "ESI Payable", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2130", "TDS Payable - Salaries", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2140", "Professional Tax Payable", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("2200", "GST Output Tax Payable", "LIABILITY", "CREDIT", "2000", "N", "BS", "Y"),
        ("3000", "Share Capital", "EQUITY", "CREDIT", None, "N", "BS", "Y"),
        ("4000", "Revenue", "INCOME", "CREDIT", None, "Y", "PL", "Y"),
        ("4001", "Software Engineering Services Revenue", "INCOME", "CREDIT", "4000", "N", "PL", "Y"),
        ("4002", "Managed Cloud & DevOps Revenue", "INCOME", "CREDIT", "4000", "N", "PL", "Y"),
        ("4003", "Platform Subscription Revenue", "INCOME", "CREDIT", "4000", "N", "PL", "Y"),
        ("4004", "Implementation & Advisory Revenue", "INCOME", "CREDIT", "4000", "N", "PL", "Y"),
        ("5000", "Expenses", "EXPENSE", "DEBIT", None, "Y", "PL", "Y"),
        ("5001", "Salaries & Wages", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5002", "Overtime Expense", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5003", "Incentives & Bonus Expense", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5004", "Employer PF Contribution", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5005", "Employer ESI Contribution", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5101", "Office Rent & Facilities", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5102", "Electricity, Water & Utilities", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
        ("5104", "Cloud & Hosting Infrastructure", "EXPENSE", "DEBIT", "5000", "N", "PL", "Y"),
    ]
    for code, name, atype, norm, parent, is_grp, stmt, active in rows:
        db.add(Account(
            account_code=code, account_name=name, account_type=atype,
            normal_balance=norm, parent_code=parent, is_group=is_grp,
            statement=stmt, is_active=active,
        ))
    db.commit()
