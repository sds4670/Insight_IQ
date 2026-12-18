"""AUTO-DASH-2 independent verification (dev-only; NOT pytest) on Online Retail. Saves a
"net revenue" metric, verifies its KPI tile value against pandas, is listed first, carries
the metric's currency, and that the created dashboard's PDF has 2 pages/tile.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "autodash2.db"))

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
    pandas_net_revenue = round(float((df["Quantity"] * df["UnitPrice"]).sum()), 2)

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

        c.post(f"/api/datasets/{did}/metrics", json={
            "name": "net revenue",
            "sql": 'SELECT SUM(TRY_CAST("Quantity" AS DOUBLE) * TRY_CAST("UnitPrice" AS DOUBLE)) FROM data',
            "currency": "GBP",
        }).raise_for_status()

        t0 = time.perf_counter()
        propose = c.post(f"/api/datasets/{did}/dashboard/propose").json()
        secs = time.perf_counter() - t0
        tiles = propose["tiles"]
        print(f"propose: {len(tiles)} tiles in {secs:.2f}s on 541,909 rows")
        for t in tiles:
            print(f"  - {t['title']}  spec={t['spec']}  currency={t.get('currency')}")

        metric_tile = tiles[0] if tiles and tiles[0]["spec"]["kind"] == "metric" else None
        if metric_tile is None:
            print("FAIL: metric tile not listed first (or missing)")
            ok = False
        else:
            app_val = round(float(metric_tile["chart"]["value"]), 2)
            m = abs(app_val - pandas_net_revenue) < 0.01
            ok = ok and m
            print(f"  net revenue KPI: app={app_val} pandas={pandas_net_revenue} match={m}")
            ok = ok and metric_tile["currency"] == "GBP"
            print(f"  currency={metric_tile['currency']} match={metric_tile['currency'] == 'GBP'}")

        tiles_in = [{"spec": t["spec"], "title": t["title"]} for t in tiles]
        created = c.post(f"/api/datasets/{did}/dashboard/create", json={"tiles": tiles_in}).json()
        n_created = len(created["created_chart_ids"])
        pdf_bytes = c.get(f"/api/projects/{pid}/dashboard/pdf").content
        pages = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
        expected_pages = 2 * n_created
        m = pages == expected_pages
        ok = ok and m
        print(f"created {n_created} tiles; PDF pages={pages} expected={expected_pages} match={m}")

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
