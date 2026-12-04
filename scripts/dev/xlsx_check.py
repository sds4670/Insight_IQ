"""XLSX-1 independent check (dev-only; NOT pytest). Writes data/online_retail.csv to an
.xlsx (CustomerID/Quantity as numbers, InvoiceDate as datetimes), imports it through the
app, and compares to canonical numbers and to pandas. Reports time and peak memory.

Run from the repo root:  backend/.venv/Scripts/python.exe scripts/dev/xlsx_check.py
"""
from __future__ import annotations

import os
import sys
import time
import tempfile
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "xlsxchk.db"))

import duckdb
import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

CSV = ROOT / "data/online_retail.csv"
XLSX = Path(tempfile.gettempdir()) / "online_retail_check.xlsx"


def build_xlsx() -> float:
    # Build the xlsx the way a user/Excel/pandas would (compact sheet XML). The earlier
    # openpyxl write_only builder emitted a 229 MB inline-string sheet that openpyxl then
    # read pathologically slowly -- a test-harness artifact, not how real files look.
    t0 = time.perf_counter()
    df = pd.read_csv(CSV, parse_dates=["InvoiceDate"])
    df.to_excel(XLSX, index=False, sheet_name="Online Retail")
    return time.perf_counter() - t0


def main() -> int:
    build_s = build_xlsx() if not XLSX.exists() else 0.0
    with TestClient(app) as client:
        pid = next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])
        tracemalloc.start()
        t0 = time.perf_counter()
        r = client.post("/api/datasets/upload", data={"project_id": pid, "sheet": "Online Retail"},
                        files={"file": (XLSX.name, XLSX.read_bytes(),
                                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        import_s = time.perf_counter() - t0
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        r.raise_for_status()
        ds = r.json()
        did = ds["id"]
        detail = client.get(f"/api/datasets/{did}").json()
        con = duckdb.connect(_duckdb_path(client, did), read_only=True)
        invoices = con.execute("SELECT count(DISTINCT InvoiceNo) FROM raw").fetchone()[0]
        revenue = con.execute(
            "SELECT round(sum(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)),2) FROM raw"
        ).fetchone()[0]
        sample = con.execute(
            "SELECT InvoiceNo, Quantity, UnitPrice, CustomerID, Country FROM raw "
            "WHERE InvoiceNo='536365' LIMIT 1").fetchone()
        cust_col = [x[0] for x in con.execute(
            "SELECT DISTINCT CustomerID FROM raw WHERE CustomerID IS NOT NULL LIMIT 50").fetchall()]
        con.close()

        inv_col = next(c for c in detail["columns"] if c["name"] == "InvoiceDate")

    # pandas independent read of the same 5 columns (CustomerID comes back as float).
    pdf = pd.read_excel(XLSX, sheet_name="Online Retail", nrows=1,
                        usecols=["InvoiceNo", "Quantity", "UnitPrice", "CustomerID", "Country"])
    pandas_customer = pdf["CustomerID"].iloc[0]

    print(f"xlsx build: {build_s:.1f}s" if build_s else "xlsx build: cached")
    print(f"import (convert+profile): {import_s:.1f}s   python peak: {peak/1e6:.0f} MB")
    print("peak memory in container: not measured in container (Docker not running)")
    print(f"rows:            app={ds['row_count']:,}   canonical=541,909   "
          f"match={ds['row_count']==541909}")
    print(f"distinct InvoiceNo: app={invoices:,}   canonical=25,900   match={invoices==25900}")
    print(f"net revenue:     app={revenue:,.2f}   canonical=9,747,747.93   "
          f"match={abs(revenue-9747747.93)<=0.01}")
    print(f"raw 5-col row 536365: {sample}")
    print(f"CustomerID raw text = {sample[3]!r} (pandas read_excel = {pandas_customer!r})")
    print(f"InvoiceDate detected = {inv_col['detected_date_format']!r} "
          f"(is_date_like={inv_col['is_date_like']})")
    assert ds["row_count"] == 541909
    assert invoices == 25900
    assert abs(revenue - 9747747.93) <= 0.01
    assert sample[3] == "17850" and all("." not in str(v) for v in cust_col)   # never "17850.0"
    assert inv_col["detected_date_format"] == "iso_datetime"

    # date column confirms to TIMESTAMP
    with TestClient(app) as client:
        cols = [{"name": c["name"], "sql_type": "TIMESTAMP" if c["name"] == "InvoiceDate"
                 else c["sql_type"], "unit": "none", "currency": None, "description": "",
                 "date_format": "iso_datetime" if c["name"] == "InvoiceDate" else None}
                for c in detail["columns"]]
        assert client.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).status_code == 200
        after = client.get(f"/api/datasets/{did}").json()
        inv2 = next(c for c in after["columns"] if c["name"] == "InvoiceDate")
        print(f"InvoiceDate after confirm: sql_type={inv2['sql_type']} date_format={inv2['date_format']}")
        assert inv2["sql_type"] == "TIMESTAMP" and inv2["date_format"] == "iso_datetime"
    print("\nAll canonical checks passed.")
    return 0


def _duckdb_path(client, dataset_id: int) -> str:
    from app.db import get_sessionmaker
    from app.models import Dataset
    with get_sessionmaker()() as s:
        return s.get(Dataset, dataset_id).duckdb_path


if __name__ == "__main__":
    raise SystemExit(main())
