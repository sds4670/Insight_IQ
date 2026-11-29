#!/usr/bin/env python
"""Dev-only verification: compare the app's counts against independent pandas.

NOT part of the app. Requires pandas in the dev env (not in requirements.txt).
Usage (from backend/ with its venv active, pandas installed):
    python ../scripts/verify_online_retail.py <csv_path> \
        [--invoice InvoiceNo] [--customer CustomerID] [--quantity Quantity] [--unitprice UnitPrice]

Exit code 0 only if every metric matches between the app (DuckDB) and pandas.
"""
import argparse
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import profiling  # noqa: E402

import pandas as pd  # noqa: E402

INT_RE = re.compile(r"-?[0-9]+")


def _warn_if_hash_differs(csv_path: str) -> None:
    """Warn (stderr) if the CSV's SHA-256 differs from the one in docs/DATA.md."""
    import hashlib
    md = Path(__file__).resolve().parents[1] / "docs" / "DATA.md"
    try:
        m = re.search(r"`([0-9a-f]{64})`", md.read_text(encoding="utf-8"))
    except OSError:
        return
    if not m:
        return
    actual = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    if actual != m.group(1):
        print(f"WARNING: {csv_path} sha256 {actual} != docs/DATA.md {m.group(1)}; "
              "expected values may not match this file.", file=sys.stderr)


def read_pandas(path: str) -> pd.DataFrame:
    for enc in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise SystemExit("could not decode CSV")


def ci(df: pd.DataFrame, name: str) -> str:
    for c in df.columns:
        if c.lower() == name.lower():
            return c
    raise SystemExit(f"column {name!r} not found; have {list(df.columns)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--invoice", default="InvoiceNo")
    ap.add_argument("--customer", default="CustomerID")
    ap.add_argument("--quantity", default="Quantity")
    ap.add_argument("--unitprice", default="UnitPrice")
    args = ap.parse_args()
    _warn_if_hash_differs(args.csv)

    df = read_pandas(args.csv)
    inv, cust = ci(df, args.invoice), ci(df, args.customer)
    qty, price = ci(df, args.quantity), ci(df, args.unitprice)

    def nonmiss(s: pd.Series) -> pd.Series:
        return s.str.strip() != ""

    # Independent (pandas) failed-conversion count for the app's suggested type:
    # BIGINT = must be a plain integer (regex, like the app); DOUBLE = float-parseable.
    def failed_for_type(vals: pd.Series, sql_type: str) -> int:
        if sql_type == "BIGINT":
            return int((~vals.map(lambda v: bool(INT_RE.fullmatch(v.strip())))).sum())
        if sql_type == "DOUBLE":
            def ok(v: str) -> bool:
                try:
                    float(v.strip())
                    return True
                except ValueError:
                    return False
            return int((~vals.map(ok)).sum())
        return 0

    pd_rows = len(df)
    pd_distinct_inv = df.loc[nonmiss(df[inv]), inv].nunique()
    pd_missing_cust = int((~nonmiss(df[cust])).sum())

    # App side (DuckDB), independent engine on the same file.
    read_path, _ = profiling.ensure_utf8(args.csv)
    ddb = str(Path(tempfile.mkdtemp()) / "v.duckdb")
    app_rows, prof = profiling.profile(read_path, ddb)
    import duckdb
    con = duckdb.connect(ddb)
    app_distinct_inv = con.execute(
        f'SELECT count(DISTINCT "{inv}") FROM raw WHERE "{inv}" IS NOT NULL AND trim("{inv}")<>\'\''
    ).fetchone()[0]
    con.close()
    by_name = {p["name"]: p for p in prof}
    app_missing_cust = by_name[cust]["missing_count"]

    # Failed-conversion for Quantity and UnitPrice, each vs the app's suggested type.
    qty_type, price_type = by_name[qty]["sql_type"], by_name[price]["sql_type"]
    pd_failed_qty = failed_for_type(df.loc[nonmiss(df[qty]), qty], qty_type)
    pd_failed_price = failed_for_type(df.loc[nonmiss(df[price]), price], price_type)
    app_failed_qty = by_name[qty]["failed_count"]
    app_failed_price = by_name[price]["failed_count"]

    # Truncation guard (P1): CustomerID forced to BIGINT must reject non-integers
    # like "17850.0" (counted as failures) instead of silently truncating them.
    pd_failed_cust_bigint = failed_for_type(df.loc[nonmiss(df[cust]), cust], "BIGINT")
    app_failed_cust_bigint = profiling.recompute_failed(ddb, cust, "BIGINT")

    rows = [
        ("row count", pd_rows, app_rows),
        ("distinct " + inv, pd_distinct_inv, app_distinct_inv),
        ("missing " + cust, pd_missing_cust, app_missing_cust),
        (f"failed {qty}->{qty_type}", pd_failed_qty, app_failed_qty),
        (f"failed {price}->{price_type}", pd_failed_price, app_failed_price),
        (f"failed {cust}->BIGINT", pd_failed_cust_bigint, app_failed_cust_bigint),
    ]
    ok = True
    print(f"{'metric':28} {'pandas':>12} {'app':>12}  match")
    for name, p, a in rows:
        m = p == a
        ok = ok and m
        print(f"{name:28} {p:>12} {a:>12}  {'OK' if m else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
