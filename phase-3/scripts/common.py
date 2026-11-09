"""Shared helpers for the seed scripts: sheet loading, type conversion, raw-table builder."""
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
)

ROOT = Path(__file__).resolve().parent.parent
XLSX = ROOT / "data" / "seed" / "01_LedgerForge_Python_Master_Dataset.xlsx"
CSV_DIR = ROOT / "data" / "seed" / "csv"


def load_sheet(name: str) -> pd.DataFrame:
    """Read a sheet from the CSV cache if it exists (fast), else from the workbook."""
    csv = CSV_DIR / f"{name}.csv"
    if csv.exists():
        df = pd.read_csv(csv)
        for col in df.columns:
            if col in ("income_from", "income_to"):
                continue  # money bands, not dates (a bare number would silently become a 1970 timestamp)
            if col.endswith(("_date", "_from", "_to")) or col in ("created_at", "last_login_at", "holiday_date"):
                try:
                    df[col] = pd.to_datetime(df[col])
                except (ValueError, TypeError):
                    pass
        return df
    return pd.read_excel(XLSX, sheet_name=name)


def sheet_names() -> list[str]:
    return pd.ExcelFile(XLSX).sheet_names


def _decimal(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def convert(df: pd.DataFrame, table: Table) -> list[dict]:
    """Turn a dataframe into insert-ready dicts matching the table column types (NaN -> None)."""
    cols = {}
    for col in table.columns:
        if col.name not in df.columns:
            continue
        series = df[col.name]
        t = col.type
        out = []
        for v in series:
            if v is None or (not isinstance(v, str) and pd.isna(v)):
                out.append(None)
            elif isinstance(t, DateTime):
                out.append(pd.Timestamp(v).to_pydatetime())
            elif isinstance(t, Date):
                out.append(pd.Timestamp(v).date())
            elif isinstance(t, Numeric):
                out.append(_decimal(v))
            elif isinstance(t, (Integer, BigInteger)):
                out.append(int(v))
            elif isinstance(t, Boolean):
                out.append(v if isinstance(v, bool) else str(v).upper() in ("Y", "TRUE", "1"))
            else:
                out.append(str(v))
        cols[col.name] = out
    n = len(df)
    return [{k: cols[k][i] for k in cols} for i in range(n)]


def raw_table(name: str, df: pd.DataFrame, metadata: MetaData) -> Table:
    """Build a table from sheet dtypes (staging tables for Tasks 6-8 data; first column is the key)."""
    columns = []
    pk_width = 1 if df.iloc[:, 0].is_unique else 2  # composite key when first column repeats
    for i, col in enumerate(df.columns):
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            non_null = s.dropna()
            midnight = bool((non_null == non_null.dt.normalize()).all())
            typ = Date() if midnight else DateTime()
        elif pd.api.types.is_bool_dtype(s):
            typ = Boolean()
        elif pd.api.types.is_integer_dtype(s):
            typ = BigInteger() if int(s.abs().max()) > 2_000_000_000 else Integer()
        elif pd.api.types.is_float_dtype(s):
            typ = Numeric(14, 2)
        else:
            typ = Text()
        columns.append(Column(col, typ, primary_key=(i < pk_width), nullable=(i >= pk_width)))
    return Table(name, metadata, *columns)


__all__ = ["load_sheet", "convert", "raw_table", "sheet_names", "ROOT", "date", "datetime"]
