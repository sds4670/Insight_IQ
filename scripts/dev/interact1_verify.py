"""INTERACT-1 independent verification (dev-only; NOT pytest) on Online Retail. Verifies the
change badge and "What changed" explain panel against an independent pandas computation:
last complete month (Nov 2011) vs the prior (Oct 2011) -- Dec 2011 is excluded as incomplete
-- the two period totals, the % change, and the top-5 country contributors.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "interact1.db"))

import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False


def main() -> int:
    ok = True
    df = pd.read_csv(ROOT / "data/online_retail.csv")
    df["month"] = pd.to_datetime(df["InvoiceDate"]).dt.to_period("M").astype(str)
    by_month = df.groupby("month")["Quantity"].sum()
    pandas_nov, pandas_oct = float(by_month["2011-11"]), float(by_month["2011-10"])
    pandas_pct = round(abs(pandas_nov - pandas_oct) / pandas_oct * 100, 1)
    by_country = (df[df["month"].isin(["2011-10", "2011-11"])]
                  .groupby(["month", "Country"])["Quantity"].sum().unstack("month").fillna(0.0))
    by_country["change"] = by_country["2011-11"] - by_country["2011-10"]
    pandas_top5 = by_country.reindex(by_country["change"].abs().sort_values(ascending=False).index).head(5)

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
            elif col["name"] == "Quantity":
                cols.append({"name": "Quantity", "sql_type": "BIGINT", "unit": "count",
                            "currency": None, "description": ""})
            elif col["name"] == "UnitPrice":
                cols.append({"name": "UnitPrice", "sql_type": "DOUBLE", "unit": "none",
                            "currency": None, "description": ""})
            else:
                cols.append({"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                            "currency": None, "description": ""})
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()

        propose = c.post(f"/api/datasets/{did}/dashboard/propose").json()
        date_tile = next(t for t in propose["tiles"] if t["spec"]["kind"] == "date")
        badge = date_tile.get("badge")
        print(f"badge: {badge}")
        app_cur, app_prior = badge["value"], badge["prior_value"]
        app_pct = badge["pct"]
        m1 = abs(app_cur - pandas_nov) < 1 and abs(app_prior - pandas_oct) < 1
        m2 = abs(app_pct - pandas_pct) < 0.1
        ok = ok and m1 and m2
        print(f"  value: app={app_cur} pandas={pandas_nov} match={m1}")
        print(f"  pct: app={app_pct} pandas={pandas_pct} match={m2}")

        created = c.post(f"/api/datasets/{did}/dashboard/create",
                         json={"tiles": [{"spec": date_tile["spec"], "title": "Quantity by month"}]}).json()
        cid = created["created_chart_ids"][0]
        dash = c.get(f"/api/projects/{pid}/dashboard").json()
        item_id = next(i["item_id"] for i in dash["items"] if i["chart_id"] == cid)

        t0 = time.perf_counter()
        explain = c.post(f"/api/dashboard/items/{item_id}/explain").json()
        seconds = time.perf_counter() - t0
        print(f"explain on 541,909 rows: {seconds:.3f}s")

        app_top5 = {r["category"]: r for r in explain["categories"][0]["rows"]}
        for country in pandas_top5.index:
            app_row = app_top5.get(country)
            exp_change = float(pandas_top5.loc[country, "change"])
            m = app_row is not None and abs(app_row["change"] - exp_change) < 1
            ok = ok and m
            print(f"  {country}: app_change={app_row['change'] if app_row else None} "
                  f"pandas_change={exp_change} match={m}")

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
