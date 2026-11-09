from datetime import date
from decimal import Decimal

import pytest

from app.models.salary import SalaryComponent, SalaryStructure
from app.schemas.salary import RevisionCreate
from app.services import salary_service as svc

API = "/api/v1"
COMPONENTS = [
    ("BASIC", "Basic Salary"), ("HRA", "House Rent Allowance"), ("CONV", "Conveyance Allowance"),
    ("MED", "Medical Allowance"), ("SPECIAL", "Special Allowance"),
]


@pytest.fixture
def pay(db, org):
    """EMP-0002 (hired 2021-03-01): joining pay 6,00,000 a year, raise to 7,20,000 from 2026-01-01."""
    db.add_all(SalaryComponent(component_id=c, component_name=n, component_type="EARNING", is_fixed="Y")
               for c, n in COMPONENTS)
    db.commit()
    svc.revise_salary(db, "EMP-0002", RevisionCreate(
        effective_from=date(2021, 3, 1), new_annual_fixed=Decimal("600000"), revision_reason="Joining"))
    svc.revise_salary(db, "EMP-0002", RevisionCreate(
        effective_from=date(2026, 1, 1), new_annual_fixed=Decimal("720000"), revision_reason="Annual Increment"))


def gross_on(client, d):
    return client.get(f"{API}/employees/EMP-0002/salary?on_date={d}").json()


def test_split_rule_normal_and_low_gross():
    assert svc.split_monthly_gross(Decimal("60000")) == {
        "BASIC": Decimal("24000.00"), "HRA": Decimal("12000.00"), "CONV": Decimal("1600"),
        "MED": Decimal("1250"), "SPECIAL": Decimal("21150.00")}
    low = svc.split_monthly_gross(Decimal("15000"))
    assert low["CONV"] == 800 and low["MED"] == 0 and sum(low.values()) == Decimal("15000.00")


def test_split_uses_half_up_rounding():
    parts = svc.split_monthly_gross(Decimal("33333.33"))
    assert sum(parts.values()) == Decimal("33333.33")
    assert all(isinstance(v, Decimal) for v in parts.values())


def test_pay_on_31_dec_and_1_jan_boundary(client, pay):
    assert gross_on(client, "2025-12-31")["monthly_fixed_gross"] == "50000.00"
    assert gross_on(client, "2026-01-01")["monthly_fixed_gross"] == "60000.00"


def test_pay_on_first_and_last_day_of_period(client, pay):
    assert gross_on(client, "2021-03-01")["revision_id"] == "SR-00001"
    assert gross_on(client, "2021-02-28")["components"] == []
    assert gross_on(client, "2021-02-28")["monthly_fixed_gross"] == "0.00"
    last = gross_on(client, "2025-12-31")
    assert last["effective_to"] == "2025-12-31" and last["revision_id"] == "SR-00001"


def test_money_is_exact_decimal_string(client, pay):
    comps = {c["component_id"]: c["monthly_amount"] for c in gross_on(client, "2026-06-15")["components"]}
    assert comps == {"BASIC": "24000.00", "HRA": "12000.00", "CONV": "1600.00", "MED": "1250.00",
                     "SPECIAL": "21150.00"}


def test_default_date_is_demo_today(client, pay):
    assert client.get(f"{API}/employees/EMP-0002/salary").json()["on_date"] == "2026-09-30"


def test_history_lists_reasons_and_percent(client, pay):
    rows = client.get(f"{API}/employees/EMP-0002/salary/history").json()
    assert [r["revision_reason"] for r in rows] == ["Joining", "Annual Increment"]
    assert rows[0]["previous_annual_fixed"] is None and rows[0]["pct_change"] is None
    assert rows[1]["previous_annual_fixed"] == "600000.00" and rows[1]["pct_change"] == "20.00"


def test_no_gaps_or_overlaps(db, pay):
    rows = (db.query(SalaryStructure).filter_by(employee_id="EMP-0002", component_id="BASIC")
            .order_by(SalaryStructure.effective_from).all())
    assert rows[0].effective_to == date(2025, 12, 31)
    assert rows[1].effective_from == date(2026, 1, 1) and rows[1].effective_to is None


def test_revision_api_creates_and_closes_previous(client, pay):
    r = client.post(f"{API}/employees/EMP-0002/salary/revisions",
                    json={"effective_from": "2026-04-01", "new_annual_fixed": "792000.00",
                          "revision_reason": "Promotion", "approved_by": "U-0001"})
    assert r.status_code == 201 and r.json()["pct_change"] == "10.00"
    assert gross_on(client, "2026-03-31")["monthly_fixed_gross"] == "60000.00"
    assert gross_on(client, "2026-04-01")["monthly_fixed_gross"] == "66000.00"


def test_revision_overlap_is_rejected(client, pay):
    body = {"new_annual_fixed": "800000", "revision_reason": "Retro"}
    for d in ("2026-01-01", "2025-06-01"):
        r = client.post(f"{API}/employees/EMP-0002/salary/revisions", json={**body, "effective_from": d})
        assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"


def test_revision_bad_input(client, pay):
    url = f"{API}/employees/EMP-0002/salary/revisions"
    ok = {"effective_from": "2026-05-01", "new_annual_fixed": "800000", "revision_reason": "Raise"}
    assert client.post(url, json={**ok, "effective_from": "2026-05-15"}).status_code == 422
    assert client.post(url, json={**ok, "effective_from": "2021-02-01"}).status_code == 422
    assert client.post(url, json={**ok, "new_annual_fixed": "-5"}).status_code == 422
    assert client.post(url, json={**ok, "revision_reason": "  "}).status_code == 422
    assert client.post(f"{API}/employees/EMP-9999/salary/revisions", json=ok).status_code == 404


def test_revision_after_exit_rejected(client, pay):
    client.patch(f"{API}/employees/EMP-0002", json={"exit_date": "2026-03-15"})
    r = client.post(f"{API}/employees/EMP-0002/salary/revisions",
                    json={"effective_from": "2026-04-01", "new_annual_fixed": "800000", "revision_reason": "Late"})
    assert r.status_code == 422


def test_unknown_employee_404s(client, org):
    assert client.get(f"{API}/employees/EMP-9999/salary").status_code == 404
    assert client.get(f"{API}/employees/EMP-9999/salary/history").status_code == 404


def test_components_endpoint(client, pay):
    ids = [c["component_id"] for c in client.get(f"{API}/salary/components").json()]
    assert ids == ["BASIC", "CONV", "HRA", "MED", "SPECIAL"]
