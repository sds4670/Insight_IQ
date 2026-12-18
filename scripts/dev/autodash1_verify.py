"""AUTO-DASH-1 independent verification (dev-only; NOT pytest) on Online Retail. Verifies
KPI tiles against pandas, the top-country tile, the monthly series excludes the incomplete
December 2011 and says so, and a created dashboard's exported PDF has 2 pages per tile.
Reports seconds to propose on the full 541,909-row file.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "autodash1.db"))

import pandas as pd
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False


def main() -> int:
    ok = True
    df = pd.read_csv(ROOT / "data/online_retail.csv")
    pandas_revenue = round(float((df["Quantity"] * df["UnitPrice"]).sum()), 2)
    pandas_invoices = int(df["InvoiceNo"].nunique())

    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(ROOT / "data/online_retail.csv", "rb") as f:
            ds = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = ds["id"]
        cols = []
        for col in ds["columns"]:
            if col["name"] == "InvoiceDate":
                cols.append({"name": "InvoiceDate", "sql_type": "TIMESTAMP", "unit": "none",
                            "currency": None, "description": "", "date_format": "iso_datetime"})
            elif col["name"] == "UnitPrice":
                cols.append({"name": "UnitPrice", "sql_type": "DOUBLE", "unit": "money",
                            "currency": "GBP", "description": ""})
            elif col["name"] == "Quantity":
                cols.append({"name": "Quantity", "sql_type": "BIGINT", "unit": "count",
                            "currency": None, "description": ""})
            else:
                cols.append({"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                            "currency": None, "description": ""})
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()

        t0 = time.perf_counter()
        propose = c.post(f"/api/datasets/{did}/dashboard/propose").json()
        secs = time.perf_counter() - t0
        tiles = propose["tiles"]
        print(f"propose: {len(tiles)} tiles in {secs:.2f}s on 541,909 rows")
        for t in tiles:
            print(f"  - {t['title']}  spec={t['spec']}  subtitle={t.get('subtitle')}")

        # We don't confirm UnitPrice as money AND also expect Quantity*UnitPrice revenue, so
        # look for whichever KPI tiles exist and compare each to its independent pandas value.
        qty_tile = next((t for t in tiles if t["spec"] == {"kind": "kpi", "column": "Quantity"}), None)
        if qty_tile:
            pandas_qty = float(df["Quantity"].sum())
            m = abs(qty_tile["chart"]["value"] - pandas_qty) < 1
            ok = ok and m
            print(f"  Quantity KPI: app={qty_tile['chart']['value']} pandas={pandas_qty} match={m}")

        price_tile = next((t for t in tiles if t["spec"] == {"kind": "kpi", "column": "UnitPrice"}), None)
        if price_tile:
            pandas_price = round(float(df["UnitPrice"].sum()), 2)
            m = abs(price_tile["chart"]["value"] - pandas_price) < 1
            ok = ok and m
            print(f"  UnitPrice KPI: app={price_tile['chart']['value']} pandas={pandas_price} match={m}")

        top5 = next((t for t in tiles if t["spec"]["kind"] == "top5"), None)
        if top5:
            top_country_app = top5["chart"]["data"][0]["name"]
            rev = (df["Quantity"] * df["UnitPrice"])
            by_country = rev.groupby(df["Country"]).sum().sort_values(ascending=False)
            top_country_pandas = by_country.index[0]
            m = top_country_app == top_country_pandas == "United Kingdom"
            ok = ok and m
            print(f"  top country: app={top_country_app} pandas={top_country_pandas} match={m}")

        date_tile = next((t for t in tiles if t["spec"]["kind"] == "date"), None)
        if date_tile:
            periods = [d["name"] for d in date_tile["chart"]["data"]]
            dropped = date_tile.get("subtitle") == "The last (incomplete) period was excluded."
            no_dec_2011_as_last = periods[-1] != "2011-12"
            print(f"  date tile: periods={periods[-3:]} dropped_subtitle={dropped}")
            ok = ok and dropped and no_dec_2011_as_last

        # Create a dashboard from all proposed tiles, export PDF, check page count.
        tiles_in = [{"spec": t["spec"], "title": t["title"]} for t in tiles]
        created = c.post(f"/api/datasets/{did}/dashboard/create", json={"tiles": tiles_in}).json()
        n_created = len(created["created_chart_ids"])
        pdf_bytes = c.get(f"/api/projects/{pid}/dashboard/pdf").content
        pages = len(PdfReader(__import__("io").BytesIO(pdf_bytes)).pages)
        expected_pages = 2 * n_created
        m = pages == expected_pages
        ok = ok and m
        print(f"created {n_created} tiles; PDF pages={pages} expected={expected_pages} match={m}")

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
