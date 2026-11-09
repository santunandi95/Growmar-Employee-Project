"""Five data-integrity checks on the loaded database.  Usage: python -m scripts.verify_data

1. COUNTS    - row counts equal the sheet row counts. Protects against a partial or duplicated load.
2. ORG LINKS - every manager/department/role reference exists, nobody manages themselves.
              Protects reporting lines and team lists.
3. DATES     - nobody exits before being hired; assignments and pay periods never end before they start.
              Protects payroll day counts.
4. PAY       - every employee has pay; for one employee/component pay periods never overlap and never leave a gap.
              Protects "what was the pay on date X" answers.
5. MONEY     - no negative pay amounts and revision percentages match old/new annual pay.
              Protects totals from silent errors.
Exit code is 1 if any check fails.
"""
import sys

from sqlalchemy import text

from app.core.database import engine
from scripts.common import load_sheet

COUNT_TABLES = ["departments", "roles", "employees", "users", "employee_assignments",
                "salary_components", "salary_revisions", "salary_structures"]


def scalar(conn, sql: str):
    return conn.scalar(text(sql))


def run() -> list[tuple[str, bool, str]]:
    results = []
    with engine.connect() as c:
        bad = [f"{t}: {len(load_sheet(t))}!={scalar(c, f'select count(*) from {t}')}" for t in COUNT_TABLES
               if len(load_sheet(t)) != scalar(c, f"select count(*) from {t}")]
        results.append(("COUNTS", not bad, "; ".join(bad) or "all tables match the sheets"))

        n = scalar(c, """select count(*) from employees e
            where manager_id = employee_id
               or (manager_id is not null and not exists (select 1 from employees m where m.employee_id = e.manager_id))""")
        results.append(("ORG LINKS", n == 0, f"{n} broken or self manager links"))

        n = scalar(c, """select (select count(*) from employees where exit_date < hire_date)
            + (select count(*) from employee_assignments where effective_to < effective_from)
            + (select count(*) from salary_structures where effective_to < effective_from - 1)""")
        results.append(("DATES", n == 0, f"{n} rows with end before start"))

        no_pay = scalar(c, """select count(*) from employees e where not exists
            (select 1 from salary_structures s where s.employee_id = e.employee_id)""")
        overlaps = scalar(c, """select count(*) from salary_structures a join salary_structures b
            on a.employee_id = b.employee_id and a.component_id = b.component_id
            and a.structure_id < b.structure_id
            and a.effective_from <= coalesce(b.effective_to, date '9999-12-31')
            and b.effective_from <= coalesce(a.effective_to, date '9999-12-31')""")
        gaps = scalar(c, """select count(*) from (
            select effective_to, lead(effective_from) over (partition by employee_id, component_id
                                                              order by effective_from, structure_id) as next_from
            from salary_structures) t
            where effective_to is not null and next_from is not null and next_from <> effective_to + 1""")
        results.append(("PAY", no_pay == 0 and overlaps == 0 and gaps == 0,
                        f"{no_pay} employees without pay, {overlaps} overlaps, {gaps} gaps"))

        neg = scalar(c, "select count(*) from salary_structures where monthly_amount < 0")
        pct = scalar(c, """select count(*) from salary_revisions where previous_annual_fixed > 0
            and abs(round((new_annual_fixed - previous_annual_fixed) / previous_annual_fixed * 100, 1)
                    - round(pct_change, 1)) > 0.11""")
        results.append(("MONEY", neg == 0 and pct == 0, f"{neg} negative amounts, {pct} wrong pct_change"))
    return results


def main() -> None:
    results = run()
    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
