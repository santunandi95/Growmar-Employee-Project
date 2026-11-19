"""Tests for Task 14: tax rules as data, admin-only slab changes, dated rules, PF / ESI / TDS reports."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.models.hr import User
from app.models.payroll import PayrollRun
from app.models.tax import StatutoryRate, TaxParameter, TaxRuleChange, TaxSlab
from app.core.security import hash_password
from app.services import tax_rules
from app.services.payroll_engine import calculate_employee_month
from tests.test_payroll_engine import _seed_emp, _seed_salary

D = Decimal

SLABS_2026 = [  # TS-008..TS-014 from tax_slabs.csv (FY2026-27)
    ("TS-008", 0, 400000, 0), ("TS-009", 400000, 800000, 5), ("TS-010", 800000, 1200000, 10),
    ("TS-011", 1200000, 1600000, 15), ("TS-012", 1600000, 2000000, 20),
    ("TS-013", 2000000, 2400000, 25), ("TS-014", 2400000, None, 30),
]


def _seed_rules(db, slabs=SLABS_2026, fy="FY2026-27", eff=date(2026, 4, 1), prefix=""):
    for sid, lo, hi, rate in slabs:
        db.add(TaxSlab(slab_id=prefix + sid, regime="NEW", financial_year=fy, income_from=D(lo),
                       income_to=None if hi is None else D(hi), rate_percent=D(rate), effective_from=eff))
    db.flush()


def _seed_params(db):
    for name, val in (("standard_deduction", 75000), ("rebate_threshold_taxable", 1200000),
                      ("health_education_cess_percent", 4)):
        db.add(TaxParameter(parameter=name, effective_from=date(2025, 4, 1), value=D(val)))
    db.flush()


# ── Pure maths: every step, no database ─────────────────────────────────────

def test_tax_breakdown_shows_each_step():
    # annual pay 13,75,000 -> taxable 13,00,000 -> slab tax 75,000 -> cess 3,000 -> 78,000 -> 6,500 a month
    s = tax_rules.tax_breakdown(D("1375000"))
    assert s["taxable_income"] == D("1300000")
    assert s["slab_tax"] == D("75000.00")
    assert s["cess"] == D("3000.00")
    assert s["annual_tax"] == D("78000.00")
    assert s["monthly_tax"] == D("6500.00")


def test_rebate_zero_tax_at_threshold_and_marginal_relief_just_above():
    assert tax_rules.annual_tax(D("1275000")) == D("0")  # taxable exactly 12,00,000 -> rebate
    s = tax_rules.tax_breakdown(D("1285000"))  # taxable 12,10,000: slab tax 61,500, capped at 10,000
    assert s["slab_tax"] == D("61500.00") and s["tax_after_relief"] == D("10000.00")
    assert s["annual_tax"] == D("10400.00")  # 10,000 + 4% cess


def test_changing_a_slab_in_the_rules_object_changes_the_tax():
    base = tax_rules.DEFAULT_RULES
    higher = tax_rules.TaxRules(**{**base.__dict__, "slabs": tuple(
        tax_rules.Slab(s.lower, s.upper, D("0.16") if s.lower == D("1200000") else s.rate) for s in base.slabs)})
    assert tax_rules.annual_tax(D("2475000"), higher) > tax_rules.annual_tax(D("2475000"), base)


# ── Rules loaded from the tables, dated ─────────────────────────────────────

def test_empty_tables_fall_back_to_defaults_then_data_wins(db):
    assert tax_rules.load_rules(db, date(2026, 9, 1)).source == "defaults"
    with pytest.raises(RuntimeError):
        tax_rules.load_rules(db, date(2026, 9, 1), allow_defaults=False)
    _seed_rules(db)
    _seed_params(db)
    db.add(StatutoryRate(parameter="PF_EMPLOYEE_RATE", effective_from=date(2025, 4, 1), value=D("12.0")))
    db.commit()
    tax_rules.clear_rules_cache(db)
    r = tax_rules.load_rules(db, date(2026, 9, 1), allow_defaults=False)
    assert r.source == "database" and r.standard_deduction == D("75000") and r.cess_rate == D("0.04")
    assert [s.rate for s in r.slabs][:4] == [D("0"), D("0.05"), D("0.1"), D("0.15")]


def test_rules_are_dated_new_year_never_changes_old_year(db):
    _seed_rules(db, [(s, lo, hi, rate) for s, lo, hi, rate in SLABS_2026], "FY2025-26", date(2025, 4, 1), "OLD-")
    changed = [(s, lo, hi, 18 if lo == 1200000 else rate) for s, lo, hi, rate in SLABS_2026]
    _seed_rules(db, changed, "FY2026-27", date(2026, 4, 1))
    db.commit()
    old = tax_rules.load_rules(db, date(2026, 3, 1))
    new = tax_rules.load_rules(db, date(2026, 4, 1))
    assert [s.rate for s in old.slabs][3] == D("0.15")
    assert [s.rate for s in new.slabs][3] == D("0.18")


# ── Engine reads the tables: change a slab, rerun, tax changes, change back ──

def _rich_employee(db, org):
    _seed_emp(db, "EMP-RICH", hire=date(2024, 1, 1))
    # monthly 2,00,000 -> annual 24,00,000: taxable 23,25,000 reaches the 15% / 20% / 25% bands
    _seed_salary(db, "EMP-RICH", "SR-RICH", basic=80000, hra=40000, conv=1600, medical=1250, special=77150)
    db.commit()


def _tds(db, month=date(2026, 9, 1)):
    return calculate_employee_month("EMP-RICH", "PR-X", month, db).tds


def test_changing_a_slab_changes_tax_on_rerun_and_changing_back_restores(db, org):
    _rich_employee(db, org)
    _seed_rules(db)
    db.commit()
    before = _tds(db)
    assert before > 0

    slab = db.get(TaxSlab, "TS-011")
    slab.rate_percent = D("20")
    db.commit()
    tax_rules.clear_rules_cache(db)
    during = _tds(db)
    assert during > before

    slab.rate_percent = D("15")
    db.commit()
    tax_rules.clear_rules_cache(db)
    assert _tds(db) == before


def test_engine_matches_hard_coded_defaults_when_tables_hold_the_sheet_values(db, org):
    _rich_employee(db, org)
    no_tables = _tds(db)
    _seed_rules(db)
    _seed_params(db)
    db.commit()
    tax_rules.clear_rules_cache(db)
    assert _tds(db) == no_tables  # moving numbers into tables changed nothing


# ── API: admin-only, validated, audited ─────────────────────────────────────

@pytest.fixture
def tax_users(org, accounts, db):
    for uid, emp, role in (("U-0001", "EMP-0001", "ADMIN"), ("U-0002", "EMP-0002", "HR"), ("U-0003", "EMP-0003", "EMPLOYEE")):
        db.add(User(user_id=uid, employee_id=emp, username=f"{uid}@t.example", role=role,
                    password_hash=hash_password(f"Zenith#{emp}"), is_active=True, mfa_enabled=False))
    _seed_rules(db)
    _seed_params(db)
    db.commit()


def _hdr(client, emp):
    r = client.post("/api/v1/auth/login", json={"username": {"EMP-0001": "U-0001", "EMP-0002": "U-0002",
                                                              "EMP-0003": "U-0003"}[emp] + "@t.example",
                                                "password": f"Zenith#{emp}"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_only_admin_can_change_a_slab(client, tax_users, db):
    body = {"rate_percent": "18", "reason": "budget test"}
    assert client.patch("/api/v1/tax/slabs/TS-011", json=body).status_code == 401
    assert client.patch("/api/v1/tax/slabs/TS-011", json=body, headers=_hdr(client, "EMP-0003")).status_code == 403
    assert client.patch("/api/v1/tax/slabs/TS-011", json=body, headers=_hdr(client, "EMP-0002")).status_code == 403
    ok = client.patch("/api/v1/tax/slabs/TS-011", json=body, headers=_hdr(client, "EMP-0001"))
    assert ok.status_code == 200 and ok.json()["changed"] is True
    assert ok.json()["changes"] == [{"field": "rate_percent", "old": "15.00", "new": "18"}]
    audit = db.query(TaxRuleChange).all()
    assert len(audit) == 1 and audit[0].changed_by == "U-0001" and audit[0].reason == "budget test"


def test_broken_slab_table_is_refused_and_nothing_changes(client, tax_users, db):
    h = _hdr(client, "EMP-0001")
    r = client.patch("/api/v1/tax/slabs/TS-009", json={"income_to": "900000", "reason": "creates a gap"}, headers=h)
    assert r.status_code == 422
    db.expire_all()
    assert db.get(TaxSlab, "TS-009").income_to == D("800000")
    assert db.query(TaxRuleChange).count() == 0
    assert client.patch("/api/v1/tax/slabs/TS-009", json={"rate_percent": "150", "reason": "too high"},
                        headers=h).status_code == 422
    assert client.patch("/api/v1/tax/slabs/NOPE", json={"rate_percent": "5", "reason": "x y z"},
                        headers=h).status_code == 404


def test_hr_can_read_rules_and_step_by_step_tax(client, tax_users):
    h = _hdr(client, "EMP-0002")
    assert client.get("/api/v1/tax/rules?on_date=2026-09-01", headers=h).json()["source"] == "database"
    steps = client.get("/api/v1/tax/calculate?annual_pay=1375000&on_date=2026-09-01", headers=h).json()
    assert steps["annual_tax"] == "78000.00" and steps["monthly_tax"] == "6500.00"
    assert client.get("/api/v1/tax/calculate?annual_pay=-5", headers=h).status_code == 422
    assert client.get("/api/v1/tax/rules", headers=_hdr(client, "EMP-0003")).status_code == 403


def test_saved_payroll_items_are_not_altered_by_a_later_slab_change(client, tax_users, db):
    _rich_employee(db, None)
    admin = _hdr(client, "EMP-0001")
    run = client.post("/api/v1/payroll/runs", json={"month": "2026-09"}, headers=admin).json()
    rid = run["run_id"]

    def items():
        rows = client.get(f"/api/v1/payroll/runs/{rid}/items", headers=admin).json()
        return {r["employee_id"]: r["tds"] for r in rows}

    saved = items()
    assert D(saved["EMP-RICH"]) > 0
    client.post(f"/api/v1/payroll/runs/{rid}/approve", json={}, headers=admin)  # approved month is closed
    client.patch("/api/v1/tax/slabs/TS-011", json={"rate_percent": "25", "reason": "what-if"}, headers=admin)
    client.post(f"/api/v1/payroll/runs/{rid}/process", headers=admin)  # approved runs are not recalculated
    assert items() == saved
    dry = client.post("/api/v1/payroll/calculate", json={"employee_id": "EMP-RICH", "month": "2026-09"}, headers=admin)
    assert D(dry.json()["tds"]) > D(saved["EMP-RICH"])  # a fresh dry run does see the new rule
    client.patch("/api/v1/tax/slabs/TS-011", json={"rate_percent": "15", "reason": "revert"}, headers=admin)
    dry2 = client.post("/api/v1/payroll/calculate", json={"employee_id": "EMP-RICH", "month": "2026-09"}, headers=admin)
    assert dry2.json()["tds"] == saved["EMP-RICH"]


# ── Statutory reports ───────────────────────────────────────────────────────

def test_pf_esi_tds_reports_equal_payroll_sums_and_the_ledger(client, tax_users, db):
    _rich_employee(db, None)
    # a low earner who gets ESI: monthly fixed gross 18,000 (<= 21,000), permanent
    emp = _seed_emp(db, "EMP-LOW", hire=date(2024, 1, 1))
    emp.employment_type = "Permanent"
    _seed_salary(db, "EMP-LOW", "SR-LOW", basic=7200, hra=3600, conv=800, medical=0, special=6400)
    db.commit()
    admin = _hdr(client, "EMP-0001")
    rid = client.post("/api/v1/payroll/runs", json={"month": "2026-09"}, headers=admin).json()["run_id"]
    client.post(f"/api/v1/payroll/runs/{rid}/approve", json={}, headers=admin)

    items = client.get(f"/api/v1/payroll/runs/{rid}/items", headers=admin).json()
    want = {
        "pf": sum(D(i["pf_employee"]) + D(i["pf_employer"]) for i in items),
        "esi": sum(D(i["esi_employee"]) + D(i["esi_employer"]) for i in items),
        "tds": sum(D(i["tds"]) for i in items),
    }
    assert want["pf"] > 0 and want["esi"] > 0 and want["tds"] > 0
    for kind, key in (("pf", "total_pf"), ("esi", "total_esi"), ("tds", "tds")):
        rep = client.get(f"/api/v1/tax/reports/{kind}?month=2026-09", headers=admin).json()
        assert rep["source"] == "saved payroll_items"
        assert D(rep["totals"][key]) == want[kind]
        assert rep["reconciliation"]["matches_payroll"] is True
        assert rep["reconciliation"]["matches_ledger"] is True  # ties to 2110 / 2120 / 2130
    assert client.get("/api/v1/tax/reports/gst?month=2026-09", headers=admin).status_code == 404
    assert client.get("/api/v1/tax/reports/pf?month=2030-01", headers=admin).status_code == 404
    assert client.get("/api/v1/tax/reports/pf?month=2026-09", headers=_hdr(client, "EMP-0003")).status_code == 403


def test_verify_cli_help_and_exit_codes(capsys, tmp_path):
    from scripts import verify_data

    # --help prints usage and exits with 0 without executing database checks
    with pytest.raises(SystemExit) as exc:
        verify_data.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "usage: verify_ledgerforge.py" in out

    # Missing file / data dir returns non-zero exit code and prints FAIL
    with pytest.raises(SystemExit) as exc2:
        verify_data.main(["payroll", str(tmp_path / "missing.csv")])
    assert exc2.value.code == 1
    assert "FAIL" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc3:
        verify_data.main(["checks", "--data", str(tmp_path / "missing_dir")])
    assert exc3.value.code == 1
    assert "FAIL" in capsys.readouterr().out
