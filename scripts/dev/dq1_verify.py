"""DQ-1 independent verification (dev-only; NOT pytest). Runs the check endpoint on
Online Retail and compares, side by side, to an independent pandas computation:
missing count per column, duplicate rows, whitespace count, negative Quantity count, and
IQR outlier count for UnitPrice. Reports seconds + Python peak memory.

Run from repo root:  backend/.venv/Scripts/python.exe scripts/dev/dq1_verify.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "dq1.db"))

import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False


def main() -> int:
    with TestClient(app) as client:
        pid = next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])
        with open(ROOT / "data/online_retail.csv", "rb") as f:
            ds = client.post("/api/datasets/upload", data={"project_id": pid},
                             files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = ds["id"]
        cols = []
        for c in ds["columns"]:
            if c["name"] == "InvoiceDate":
                cols.append({"name": "InvoiceDate", "sql_type": "TIMESTAMP", "unit": "none",
                            "currency": None, "description": "", "date_format": "iso_datetime"})
            else:
                cols.append({"name": c["name"], "sql_type": c["sql_type"], "unit": "none",
                            "currency": None, "description": ""})
        client.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()

        tracemalloc.start()
        t0 = time.perf_counter()
        body = client.post(f"/api/datasets/{did}/check").json()
        secs = time.perf_counter() - t0
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    app_missing = {}
    for f in body["findings"]:
        if f["kind"] == "missing":
            app_missing[f["column"]] = f["count"]
    app_whitespace = next((f["count"] for f in body["findings"]
                          if f["kind"] == "whitespace" and f["column"] == "Description"), 0)
    app_negative_qty = next((f["count"] for f in body["findings"]
                            if f["kind"] == "negative" and f["column"] == "Quantity"), 0)
    app_outlier_price = next((f["count"] for f in body["findings"]
                             if f["kind"] == "outlier" and f["column"] == "UnitPrice"), 0)
    app_dup = body["duplicate_rows"]

    df = pd.read_csv(ROOT / "data/online_retail.csv")
    pandas_missing = {c: int(df[c].isna().sum()) for c in df.columns}
    pandas_dup = int(df.duplicated(keep=False).sum())
    pandas_whitespace = int(df["Description"].dropna().astype(str).apply(
        lambda v: v != v.strip()).sum())
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    pandas_negative_qty = int((qty < 0).sum())
    price = pd.to_numeric(df["UnitPrice"], errors="coerce").dropna()
    q1, q3 = price.quantile(0.25), price.quantile(0.75)
    iqr = q3 - q1
    pandas_outlier_price = int(((price < q1 - 1.5 * iqr) | (price > q3 + 1.5 * iqr)).sum())

    print(f"{'column':<14}{'app missing':>12}{'pandas missing':>16}{'match':>8}")
    ok = True
    for c in df.columns:
        a, p = app_missing.get(c, 0), pandas_missing[c]
        m = a == p
        ok = ok and m
        print(f"{c:<14}{a:>12}{p:>16}{str(m):>8}")
    print()
    print(f"{'metric':<28}{'app':>12}{'pandas':>12}{'match':>8}")
    for label, a, p in [
        ("duplicate rows", app_dup, pandas_dup),
        ("Description whitespace", app_whitespace, pandas_whitespace),
        ("negative Quantity", app_negative_qty, pandas_negative_qty),
        ("UnitPrice IQR outliers", app_outlier_price, pandas_outlier_price),
    ]:
        m = a == p
        ok = ok and m
        print(f"{label:<28}{a:>12}{p:>12}{str(m):>8}")

    print(f"\nseconds: {secs:.2f}   python peak: {peak/1e6:.0f} MB   "
          f"(row_count={body['row_count']:,}, columns_checked={len(cols)})")
    assert ok, "mismatch between app and pandas"
    print("\nAll independent checks matched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
