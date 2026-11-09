from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.hr import Employee


def _emp(**kw):
    base = dict(employee_id="EMP-0100", first_name="A", last_name="B", full_name="A B",
                work_email="a.b@znova-demo.example", hire_date=date(2024, 1, 1),
                employment_status="Active", department_id="D01", role_id="R001")
    base.update(kw)
    return Employee(**base)


def test_duplicate_email_fails(db, org):
    db.add(_emp(employee_id="EMP-0100", work_email="asha.rao@znova-demo.example"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_exit_before_hire_fails(db, org):
    db.add(_emp(exit_date=date(2023, 1, 1)))
    with pytest.raises(IntegrityError):
        db.commit()


def test_unknown_department_fails(db, org):
    db.add(_emp(department_id="D99"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_unknown_manager_fails(db, org):
    db.add(_emp(manager_id="EMP-9999"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_missing_required_field_fails(db, org):
    db.add(_emp(full_name=None))
    with pytest.raises(IntegrityError):
        db.commit()


def test_manager_hierarchy(db, org):
    boss = db.get(Employee, "EMP-0001")
    assert {e.employee_id for e in boss.reports} == {"EMP-0002", "EMP-0003"}
    assert db.get(Employee, "EMP-0002").manager.employee_id == "EMP-0001"


def test_defaults_set(db, org):
    emp = db.get(Employee, "EMP-0001")
    assert emp.is_active is True
    assert emp.created_at is not None and emp.updated_at is not None
