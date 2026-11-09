"""Write scripts/sample_employees.json: the first 10 employees of the workbook (Day-2 handoff)."""
import json

from scripts.common import ROOT, load_sheet


def main() -> None:
    df = load_sheet("employees").head(10)
    records = json.loads(df.to_json(orient="records", date_format="iso"))
    for r in records:
        for k, v in r.items():
            if isinstance(v, str) and len(v) == 24 and v.endswith("T00:00:00.000Z"):
                r[k] = v[:10]
    (ROOT / "scripts" / "sample_employees.json").write_text(json.dumps(records, indent=2) + "\n")
    print(f"wrote {len(records)} records")


if __name__ == "__main__":
    main()
