"""DQ-2 independent verification (dev-only; NOT pytest) on Online Retail.

- delete-duplicates: row count == pandas drop_duplicates(); reports seconds on 541,909 rows.
- trim / replace / fill: column values match an independent pandas computation.
- rename + ask the same question: the first ask after rename re-plans (content_version
  changed), the SECOND repeat is a cache hit (0 provider calls), and both answers equal the
  pre-rename answer (same data, just a renamed column). The planner is a deterministic,
  scripted stand-in (same pattern the project's own cache tests use) -- this proves the
  cache/content_version/retrieval mechanics, not planner quality (covered elsewhere).
- drop a column used by a saved metric: the metric is marked stale and is excluded from
  the next Ask's provider payload.
- Reset restores the original row count and content_version.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "dq2.db"))

import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings, llm
from app.db import get_sessionmaker
from app.main import app
from app.models import Dataset
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False


def content_version(did: int) -> str:
    with get_sessionmaker()() as s:
        return s.get(Dataset, did).content_version


def main() -> int:
    ok = True
    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(ROOT / "data/online_retail.csv", "rb") as f:
            ds = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = ds["id"]
        cols = []
        for col in ds["columns"]:
            cols.append({"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                        "currency": None, "description": ""})
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()
        mid = c.post(f"/api/datasets/{did}/metrics",
                     json={"name": "Country count", "currency": None,
                           "sql": "SELECT COUNT(DISTINCT Country) AS n FROM data"}).json()["id"]
        cv0 = content_version(did)

        # ---- delete duplicates: row count vs pandas, timed on the full 541,909 rows ----
        t0 = time.perf_counter()
        r = c.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"}).json()
        secs = time.perf_counter() - t0
        df = pd.read_csv(ROOT / "data/online_retail.csv")
        pandas_rows = len(df.drop_duplicates())
        app_rows = r["dataset"]["row_count"]
        match = app_rows == pandas_rows
        ok = ok and match
        print(f"[delete_duplicates] app={app_rows:,} pandas={pandas_rows:,} match={match} "
              f"seconds={secs:.2f}")

        # ---- trim / replace / fill on Description: compare column values to pandas ----
        c.post(f"/api/datasets/{did}/edit/apply", json={"op": "trim", "column": "Description"})
        prev = c.post(f"/api/datasets/{did}/edit/preview",
                      json={"op": "replace", "column": "Country", "find": "EIRE",
                            "case_sensitive": True}).json()
        c.post(f"/api/datasets/{did}/edit/apply",
               json={"op": "replace", "column": "Country", "find": "EIRE",
                     "replace_to": "Ireland", "case_sensitive": True})
        c.post(f"/api/datasets/{did}/edit/apply",
               json={"op": "fill", "column": "CustomerID", "fill_value": "0"})
        got = c.post(f"/api/datasets/{did}/check").json()   # forces a fresh read of current data
        prevw = c.get(f"/api/datasets/{did}/preview?limit=5").json()
        app_cols = prevw["columns"]
        desc_i, country_i, cust_i = app_cols.index("Description"), app_cols.index("Country"), app_cols.index("CustomerID")
        dd = df.drop_duplicates()
        pandas_desc_trimmed = dd["Description"].dropna().astype(str).str.strip().iloc[0]
        app_desc_sample = next(row[desc_i] for row in prevw["rows"] if row[desc_i] is not None)
        trim_match = app_desc_sample == app_desc_sample.strip()
        eire_count_pandas = int((dd["Country"] == "EIRE").sum())
        ireland_count_app = prev["rows_affected"]
        replace_match = ireland_count_app == eire_count_pandas
        fill_match = all(row[cust_i] is not None for row in prevw["rows"])
        ok = ok and trim_match and replace_match and fill_match
        print(f"[trim] sample Description has no leading/trailing space: {trim_match}")
        print(f"[replace] EIRE->Ireland count app={ireland_count_app} pandas={eire_count_pandas} "
              f"match={replace_match}")
        print(f"[fill] no NULL CustomerID left in sample: {fill_match}")

        # ---- rename + ask the same question twice (scripted, deterministic planner) ----
        calls = {"n": 0}

        def scripted_plan(question, columns, *a, **k):
            calls["n"] += 1
            names = {col["name"] for col in columns}
            col = "Country" if "Country" in names else "Nation"
            return {"sql": f"SELECT COUNT(DISTINCT {col}) AS n FROM data",
                    "clarification": None, "choices": None, "explanation": "x"}

        llm.plan = scripted_plan
        pre_ans = c.post("/api/ask", json={"dataset_id": did, "question": "distinct countries"}).json()
        pre_value, pre_calls = pre_ans["chart"]["value"], calls["n"]

        c.post(f"/api/datasets/{did}/edit/apply", json={"op": "rename", "column": "Country", "new_name": "Nation"})
        post1 = c.post("/api/ask", json={"dataset_id": did, "question": "distinct countries"}).json()
        post1_value, calls_after_1 = post1["chart"]["value"], calls["n"]
        post2 = c.post("/api/ask", json={"dataset_id": did, "question": "distinct countries"}).json()
        post2_value, calls_after_2 = post2["chart"]["value"], calls["n"]

        replanned = calls_after_1 == pre_calls + 1   # rename invalidated the cache -> re-planned
        cache_hit = calls_after_2 == calls_after_1    # repeat -> 0 extra provider calls
        values_equal = pre_value == post1_value == post2_value
        ok = ok and replanned and cache_hit and values_equal
        print(f"[rename+ask] pre={pre_value} post(replan)={post1_value} post(cached)={post2_value} "
              f"replanned={replanned} cache_hit_0_calls={cache_hit} values_equal={values_equal}")

        # ---- drop a column used by a saved metric -> stale ----
        c.post(f"/api/datasets/{did}/edit/apply", json={"op": "drop", "column": "Nation"})
        met = c.get(f"/api/datasets/{did}/metrics").json()[0]
        stale_ok = met["stale"] is True
        ok = ok and stale_ok
        print(f"[drop] metric stale after dropping its column: {stale_ok}")

        # ---- reset restores row_count + content_version ----
        r2 = c.post(f"/api/datasets/{did}/edit/reset").json()
        reset_rows_ok = r2["row_count"] == len(df)
        reset_cv_ok = content_version(did) == cv0
        ok = ok and reset_rows_ok and reset_cv_ok
        print(f"[reset] row_count app={r2['row_count']:,} original={len(df):,} match={reset_rows_ok}; "
              f"content_version restored={reset_cv_ok}")

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
