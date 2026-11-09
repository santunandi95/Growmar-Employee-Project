"""Task 14 evidence: change a slab, rerun one month, show the tax changed, change it back; print a statutory report.

Usage (inside Docker, after the seed):  python -m scripts.tax_change_demo
Writes reports/evidence/tax_change_before_after.txt and reports/evidence/statutory_report_2026-09.txt
Goes through the real API as the seeded ADMIN (Zenith#EMP-0099) and HR (Zenith#EMP-0011) users.
"""
import json

from fastapi.testclient import TestClient

from app.main import app
from scripts.common import ROOT

EMP, MONTH, SLAB = "EMP-0002", "2026-09", "TS-011"  # FY2026-27, 12,00,000 - 16,00,000 band (15%)
EVID = ROOT / "reports" / "evidence"


def login(c: TestClient, username: str, password: str) -> dict:
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def main() -> None:
    EVID.mkdir(parents=True, exist_ok=True)
    c = TestClient(app)
    admin = login(c, "sanjay.kumar@znova-demo.example", "Zenith#EMP-0099")
    hr = login(c, "hemant.mathew@znova-demo.example", "Zenith#EMP-0011")
    out = []

    def dry():
        r = c.post("/api/v1/payroll/calculate", json={"employee_id": EMP, "month": MONTH}, headers=admin)
        r.raise_for_status()
        return r.json()

    def slab():
        return next(s for s in c.get("/api/v1/tax/slabs?financial_year=FY2026-27", headers=admin).json()
                    if s["slab_id"] == SLAB)

    def line(label, d):
        out.append(f"{label:<34} gross_pay={d['gross_pay']:>12}  tds={d['tds']:>10}  "
                   f"total_deductions={d['total_deductions']:>11}  net_pay={d['net_pay']:>12}")

    out.append(f"TASK 14: change slab {SLAB}, rerun {MONTH} for {EMP}")
    out.append("=" * 100)
    out.append(f"Slab before: {slab()}")
    saved_items = {i["employee_id"]: i["tds"] for i in c.get(
        f"/api/v1/payroll/runs/PR-{MONTH}/items", headers=admin).json()}
    before = dry()
    line("1. BEFORE (rate 15%)", before)

    # HR cannot change rules; ADMIN can
    r_hr = c.patch(f"/api/v1/tax/slabs/{SLAB}", json={"rate_percent": "18", "reason": "demo"}, headers=hr)
    out.append(f"HR tries to change the slab -> HTTP {r_hr.status_code} {r_hr.json()['error']['code']}")
    r_no = c.patch(f"/api/v1/tax/slabs/{SLAB}", json={"rate_percent": "18", "reason": "demo"})
    out.append(f"No login tries to change the slab -> HTTP {r_no.status_code} {r_no.json()['error']['code']}")
    r1 = c.patch(f"/api/v1/tax/slabs/{SLAB}", json={"rate_percent": "18", "reason": "Task 14 demo: what if 15% became 18%"},
                 headers=admin)
    out.append(f"ADMIN changes the slab -> HTTP {r1.status_code} {r1.json().get('changes')}")
    after = dry()
    line("2. AFTER (rate 18%)", after)

    after_items = {i["employee_id"]: i["tds"] for i in c.get(
        f"/api/v1/payroll/runs/PR-{MONTH}/items", headers=admin).json()}
    mine = after_items.get(EMP)
    out.append(f"Saved payroll items in PR-{MONTH}: {len(after_items)} rows; unchanged by the edit: "
               f"{after_items == saved_items}" + ("" if mine else
               " (the seed stores no calculated items; the 'past months not altered' proof is "
               "tests/test_tax_rules.py::test_saved_payroll_items_are_not_altered_by_a_later_slab_change)"))

    r2 = c.patch(f"/api/v1/tax/slabs/{SLAB}", json={"rate_percent": "15", "reason": "Task 14 demo: change back"},
                 headers=admin)
    out.append(f"ADMIN changes it back -> HTTP {r2.status_code} {r2.json().get('changes')}")
    restored = dry()
    line("3. RESTORED (rate 15%)", restored)
    out.append("")
    out.append(f"tds change: {before['tds']} -> {after['tds']} -> {restored['tds']}   "
               f"(changed on edit: {before['tds'] != after['tds']}, restored: {before['tds'] == restored['tds']})")
    out.append("")
    out.append("Audit trail (newest first):")
    for a in c.get("/api/v1/tax/changes?limit=4", headers=admin).json():
        out.append(f"  #{a['change_id']} {a['changed_at']} by {a['changed_by']}: {a['rule']}.{a['field']} "
                   f"{a['old']} -> {a['new']}  ({a['reason']})")
    out.append("")
    steps = c.get("/api/v1/tax/calculate?annual_pay=" + str(int(float(before['monthly_fixed_gross']) * 12))
                  + "&on_date=2026-09-30", headers=hr).json()
    out.append("Annual tax step by step for this employee's fixed pay (rules in force on 2026-09-30):")
    for k, v in steps.items():
        out.append(f"  {k:<20} {v}")
    (EVID / "tax_change_before_after.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))

    rep = ["TASK 14: STATUTORY REPORTS " + MONTH, "=" * 100]
    for kind in ("pf", "esi", "tds"):
        d = c.get(f"/api/v1/tax/reports/{kind}?month={MONTH}", headers=hr).json()
        rep.append(f"{d['report']}  run={d['run_id']}  source={d['source']}  employees={d['employees']}  "
                   f"totals={json.dumps(d['totals'])}")
        rep.append(f"    reconciliation: {json.dumps(d['reconciliation'])}")
        for row in d["rows"][:5]:
            rep.append(f"    {row}")
        rep.append("")
    (EVID / "statutory_report_2026-09.txt").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print("\n".join(rep))


if __name__ == "__main__":
    main()
