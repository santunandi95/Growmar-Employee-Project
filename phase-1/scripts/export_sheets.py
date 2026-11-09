"""Convert every sheet of workbook 01 to CSV once (faster seeding). Usage: python -m scripts.export_sheets"""
import pandas as pd

from scripts.common import CSV_DIR, XLSX


def main() -> None:
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in pd.read_excel(XLSX, sheet_name=None).items():
        df.to_csv(CSV_DIR / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} rows")


if __name__ == "__main__":
    main()
