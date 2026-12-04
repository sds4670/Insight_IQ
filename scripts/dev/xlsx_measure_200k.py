"""XLSX-1c measurement (dev-only): import a 200,000-row slice of the canonical xlsx (built
with pandas, as a user would) and report import seconds + Python peak memory.
Run from repo root:  backend/.venv/Scripts/python.exe scripts/dev/xlsx_measure_200k.py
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
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "m200k.db"))

import pandas as pd
from fastapi.testclient import TestClient

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

N = 200_000
XLSX = Path(tempfile.gettempdir()) / f"online_retail_{N}.xlsx"


def main() -> int:
    if not XLSX.exists():
        df = pd.read_csv(ROOT / "data/online_retail.csv", nrows=N, parse_dates=["InvoiceDate"])
        df.to_excel(XLSX, index=False, sheet_name="Online Retail")
    with TestClient(app) as client:
        pid = next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])
        tracemalloc.start()
        t0 = time.perf_counter()
        r = client.post("/api/datasets/upload",
                        data={"project_id": pid, "sheet": "Online Retail"},
                        files={"file": (XLSX.name, XLSX.read_bytes(),
                                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        secs = time.perf_counter() - t0
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        r.raise_for_status()
        rows = r.json()["row_count"]
    print(f"200,000-row slice: rows={rows:,}  import={secs:.1f}s  python peak={peak/1e6:.0f} MB")
    print("peak memory in container: not measured in container (Docker not running)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
