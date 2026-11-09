"""Tests for Task 8: Payslip as JSON, PDF, batch ZIP, Indian number formatting, and ownership checks."""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

import pypdf
import pytest

from app.core.security import create_access_token
from app.models.hr import Employee, User
from app.models.payroll import PayrollAdjustment, PayrollRun
from app.models.salary import SalaryComponent, SalaryRevision, SalaryStructure
from app.services.payslip_service import inr


def D(v) -> Decimal:
    return Decimal(str(v))


def _auth(user_id: str, employee_id: str, role: str = "EMPLOYEE") -> dict[str, str]:
    token, _ = create_access_token(User(user_id=user_id, employee_id=employee_id, username=user_id, role=role))
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def payslip_data(org, db):
    """Seed a payroll run and 3 employees (EMP-0001, EMP-0002, EMP-0003) with salaries and users."""
    db.add(PayrollRun(
        run_id="PR-2026-09",
        period_start=date(2026, 9, 1),
        period_end=date(2026, 9, 30),
        status="APPROVED",
    ))
    components = [
        ("COMP-01", "Basic"),
        ("COMP-02", "HRA"),
        ("COMP-03", "Conveyance"),
        ("COMP-04", "Medical"),
        ("COMP-05", "Special Allowance"),
    ]
    for cid, name in components:
        db.add(SalaryComponent(
            component_id=cid, component_name=name,
            component_type="Fixed", taxable="Y", is_fixed="Y",
        ))
    db.flush()

    salaries = [
        ("EMP-0001", "REV-01", 60000, 24000, 1600, 1250, 33150),  # 1,20,000 fixed gross
        ("EMP-0002", "REV-02", 30000, 12000, 1600, 1250, 5150),   # 50,000 fixed gross
        ("EMP-0003", "REV-03", 15000, 6000, 1600, 1250, 1150),    # 25,000 fixed gross
    ]
    for emp_id, rev_id, b, h, c, m, s in salaries:
        emp = db.get(Employee, emp_id)
        emp.pf_applicable = "Y"
        emp.esi_applicable = "N"
        total = b + h + c + m + s
        db.add(SalaryRevision(
            revision_id=rev_id, employee_id=emp_id, effective_from=date(2020, 1, 1),
            revision_reason="Initial", new_annual_fixed=D(total * 12),
        ))
        db.flush()
        for i, (cid, name, amt) in enumerate([
            ("COMP-01", "Basic", b), ("COMP-02", "HRA", h),
            ("COMP-03", "Conveyance", c), ("COMP-04", "Medical", m),
            ("COMP-05", "Special Allowance", s),
        ]):
            db.add(SalaryStructure(
                structure_id=f"{rev_id}-C{i}", employee_id=emp_id,
                component_id=cid, component_name=name, component_type="Fixed",
                monthly_amount=D(amt), effective_from=date(2020, 1, 1), revision_id=rev_id,
            ))

    db.add(PayrollAdjustment(
        run_id="PR-2026-09", employee_id="EMP-0001",
        variable_pay=D("3456.00"), variable_pay_type="Performance Bonus", other_deductions=D("0"),
    ))
    db.add_all([
        User(user_id="USR-0001", employee_id="EMP-0001", username="asha", role="HR", is_active=True),
        User(user_id="USR-0002", employee_id="EMP-0002", username="ravi", role="EMPLOYEE", is_active=True),
        User(user_id="USR-0003", employee_id="EMP-0003", username="meera", role="EMPLOYEE", is_active=True),
    ])
    db.commit()


def test_indian_number_formatting():
    assert inr(0) == "0.00"
    assert inr("999.5") == "999.50"
    assert inr("12345.67") == "12,345.67"
    assert inr("123456") == "1,23,456.00"
    assert inr("12345678.9") == "1,23,45,678.90"
    assert inr("-123456") == "-1,23,456.00"


def test_payslip_json_and_pdf_match_for_three_employees(client, payslip_data):
    hr_headers = _auth("USR-0001", "EMP-0001", "HR")
    expected_gross = {
        "EMP-0001": ("123456.00", "1,23,456.00"),
        "EMP-0002": ("50000.00", "50,000.00"),
        "EMP-0003": ("25000.00", "25,000.00"),
    }
    for emp_id, (gross_raw, gross_inr) in expected_gross.items():
        r_json = client.get(f"/api/v1/payslips/{emp_id}/PR-2026-09", headers=hr_headers)
        assert r_json.status_code == 200
        body = r_json.json()
        assert body["company"] == "Zenith Nova Technologies Pvt Ltd"
        assert body["employee_id"] == emp_id
        assert body["gross_pay"] == gross_raw
        assert D(body["net_pay"]) == D(body["gross_pay"]) - D(body["total_deductions"])

        r_pdf = client.get(f"/api/v1/payslips/{emp_id}/PR-2026-09/pdf", headers=hr_headers)
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF")

        reader = pypdf.PdfReader(io.BytesIO(r_pdf.content))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "Zenith Nova Technologies Pvt Ltd" in pdf_text
        assert emp_id in pdf_text
        assert gross_inr in pdf_text
        assert inr(body["net_pay"]) in pdf_text
        assert "Computer generated. Sample values for training." in pdf_text


def test_payslip_access_control_owner_hr_and_stranger_refusal(client, payslip_data):
    # Owner EMP-0002 can fetch own payslip
    r_owner = client.get(
        "/api/v1/payslips/EMP-0002/PR-2026-09",
        headers=_auth("USR-0002", "EMP-0002", "EMPLOYEE"),
    )
    assert r_owner.status_code == 200

    # Stranger EMP-0003 is refused (403 FORBIDDEN) when requesting EMP-0002's payslip
    r_stranger = client.get(
        "/api/v1/payslips/EMP-0002/PR-2026-09",
        headers=_auth("USR-0003", "EMP-0003", "EMPLOYEE"),
    )
    assert r_stranger.status_code == 403
    assert r_stranger.json()["error"]["code"] == "FORBIDDEN"

    # Stranger is also refused on the PDF endpoint
    r_stranger_pdf = client.get(
        "/api/v1/payslips/EMP-0002/PR-2026-09/pdf",
        headers=_auth("USR-0003", "EMP-0003", "EMPLOYEE"),
    )
    assert r_stranger_pdf.status_code == 403

    # Unauthenticated request is refused with 401
    r_unauth = client.get("/api/v1/payslips/EMP-0002/PR-2026-09")
    assert r_unauth.status_code == 401


def test_payslip_batch_zip_hr_only(client, payslip_data):
    # Non-HR employee is refused
    r_emp = client.post(
        "/api/v1/payslips/batch",
        json={"run_id": "PR-2026-09", "employee_ids": ["EMP-0001", "EMP-0002"]},
        headers=_auth("USR-0002", "EMP-0002", "EMPLOYEE"),
    )
    assert r_emp.status_code == 403

    # HR gets a ZIP containing the PDFs named <employee_id>_<YYYY-MM>.pdf
    r_hr = client.post(
        "/api/v1/payslips/batch",
        json={"run_id": "PR-2026-09", "employee_ids": ["EMP-0001", "EMP-0002", "EMP-0003"]},
        headers=_auth("USR-0001", "EMP-0001", "HR"),
    )
    assert r_hr.status_code == 200
    assert r_hr.headers["content-type"] == "application/zip"
    assert r_hr.headers["X-Payslips-Count"] == "3"
    with zipfile.ZipFile(io.BytesIO(r_hr.content)) as zf:
        names = sorted(zf.namelist())
        assert names == ["EMP-0001_2026-09.pdf", "EMP-0002_2026-09.pdf", "EMP-0003_2026-09.pdf"]
        for name in names:
            assert zf.read(name).startswith(b"%PDF")
