"""Add 50 extra fake employees (Faker seed 2026). Kept separate from the master data.

Usage: python -m scripts.extra_fake       -> writes data/extra/extra_employees.csv
       python -m scripts.seed --with-extra -> loads them after the master data
"""
import random
from datetime import date, timedelta

import pandas as pd
from faker import Faker

from scripts.common import ROOT, load_sheet

OUT = ROOT / "data" / "extra" / "extra_employees.csv"
COUNT = 50


def generate() -> pd.DataFrame:
    Faker.seed(2026)
    fake = Faker("en_IN")
    rng = random.Random(2026)
    employees = load_sheet("employees")
    roles = load_sheet("roles")
    active = employees[employees["employment_status"] == "Active"]
    locations = sorted(employees["work_location"].dropna().unique())
    modes = sorted(employees["work_mode"].dropna().unique())
    used_emails = set(employees["work_email"])
    rows = []
    for i in range(COUNT):
        role = roles.iloc[rng.randrange(len(roles))]
        dept = role["department_id"]
        pool = active[active["department_id"] == dept]
        manager = pool.iloc[rng.randrange(len(pool))]["employee_id"] if len(pool) else None
        first, last = fake.first_name(), fake.last_name()
        email = f"{first}.{last}".lower().replace(" ", "") + "@znova-demo.example"
        n = 1
        while email in used_emails:
            n += 1
            email = f"{first}.{last}{n}".lower().replace(" ", "") + "@znova-demo.example"
        used_emails.add(email)
        hire = date(2025, 4, 1) + timedelta(days=rng.randrange(0, 548))
        rows.append({
            "employee_id": f"EMP-{9001 + i}",
            "first_name": first, "last_name": last, "full_name": f"{first} {last}",
            "work_email": email,
            "gender": rng.choice(["Male", "Female"]),
            "date_of_birth": fake.date_of_birth(minimum_age=22, maximum_age=55),
            "hire_date": hire, "exit_date": None,
            "employment_status": "Active", "employment_type": "Permanent",
            "department_id": dept, "role_id": role["role_id"], "manager_id": manager,
            "work_location": rng.choice(locations), "work_mode": rng.choice(modes),
            "pf_applicable": "Y", "esi_applicable": "N",
            "created_at": hire,
        })
    return pd.DataFrame(rows)


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df = generate()
    df.to_csv(OUT, index=False)
    print(f"wrote {len(df)} fake employees to {OUT}")


if __name__ == "__main__":
    main()
