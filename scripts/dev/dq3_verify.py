"""DQ-3 independent verification (dev-only; NOT pytest), reduced scope per the stage's
session-budget correction: a 50,000-row slice of Online Retail (not the full 541,909), no
live Docker memory step. Verifies: delete_duplicates then a prediction reports the post-edit
row count (== independent pandas drop_duplicates count); reset then a prediction reports the
original slice's row count again. Reports export seconds on the full 541,909-row file
(the export step itself, not training) and Docker peak memory only if Docker is up.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "dq3.db"))

import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings, ml
from app.db import get_sessionmaker
from app.main import app
from app.models import Dataset
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

N_SLICE = 50_000


def _wait_done(client, eid, tries=80):
    st = {"status": "running"}
    for _ in range(tries):
        st = client.get(f"/api/experiments/{eid}").json()
        if st["status"] != "running":
            break
        time.sleep(0.5)
    return st


def main() -> int:
    ok = True
    slice_path = Path(tempfile.gettempdir()) / f"or_{N_SLICE}.csv"
    if not slice_path.exists():
        pd.read_csv(ROOT / "data/online_retail.csv", nrows=N_SLICE).to_csv(slice_path, index=False)
    pandas_original = len(pd.read_csv(slice_path))
    pandas_deduped = len(pd.read_csv(slice_path).drop_duplicates())

    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(slice_path, "rb") as f:
            ds = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": (slice_path.name, f, "text/csv")}).json()
        did = ds["id"]
        cols = [{"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                "currency": None, "description": ""} for col in ds["columns"]]
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()

        c.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"}).raise_for_status()
        p1 = c.post(f"/api/datasets/{did}/predict",
                    json={"task": "regression", "target": "Quantity", "features": ["UnitPrice"]}).json()
        st1 = _wait_done(c, p1["experiment_id"])
        after_dedupe_ok = st1.get("status") == "done" and st1["result"]["n_rows"] == pandas_deduped
        ok = ok and after_dedupe_ok
        print(f"[after delete_duplicates] app={st1.get('result', {}).get('n_rows')} "
              f"pandas={pandas_deduped} match={after_dedupe_ok}")

        c.post(f"/api/datasets/{did}/edit/reset").raise_for_status()
        p2 = c.post(f"/api/datasets/{did}/predict",
                    json={"task": "regression", "target": "Quantity", "features": ["UnitPrice"]}).json()
        st2 = _wait_done(c, p2["experiment_id"])
        after_reset_ok = st2.get("status") == "done" and st2["result"]["n_rows"] == pandas_original
        ok = ok and after_reset_ok
        print(f"[after reset] app={st2.get('result', {}).get('n_rows')} pandas={pandas_original} "
              f"match={after_reset_ok}")

    # Export-seconds measurement on the FULL 541,909-row file (export step only, no training).
    full_ds = None
    with TestClient(app) as c2:
        pid = next(p["id"] for p in c2.get("/api/projects").json() if p["is_default"])
        with open(ROOT / "data/online_retail.csv", "rb") as f:
            full_ds = c2.post("/api/datasets/upload", data={"project_id": pid},
                              files={"file": ("online_retail.csv", f, "text/csv")}).json()
        cols = [{"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                "currency": None, "description": ""} for col in full_ds["columns"]]
        c2.post(f"/api/datasets/{full_ds['id']}/confirm", json={"columns": cols}).raise_for_status()
        with get_sessionmaker()() as s:
            duckdb_path = s.get(Dataset, full_ds["id"]).duckdb_path
    t0 = time.perf_counter()
    out_csv = ml.export_current_csv(duckdb_path)
    secs = time.perf_counter() - t0
    exported_rows = sum(1 for _ in open(out_csv, encoding="utf-8")) - 1
    os.remove(out_csv)
    print(f"[export] 541,909-row file: {secs:.2f}s, exported_rows={exported_rows:,} "
          f"match={exported_rows == 541909}")
    ok = ok and exported_rows == 541909

    docker_up = subprocess.run(["docker", "info"], capture_output=True).returncode == 0
    print(f"Docker peak memory: {'not measured (Docker not running)' if not docker_up else 'not measured (DQ-3 scope: no live container run this stage)'}")

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
