"""EXT-1 step 5 (dev-only): drive one prediction + one forecast against the running
container and record peak container memory (docker stats) + wall time. The container must
already be up and healthy at BASE (default http://127.0.0.1:8002). Prints the numbers.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time

import httpx

BASE = os.environ.get("BASE", "http://127.0.0.1:8002")
CONTAINER = os.environ.get("CONTAINER", "insightiq-backend-1")

CSV = "month,revenue,orders,region\n" + "\n".join(
    f"{2018 + i // 12}-{i % 12 + 1:02d}-28,{100 + 3 * i},{10 + i % 4},{'North' if i % 2 else 'South'}"
    for i in range(30)) + "\n"

CONFIRM = {"columns": [
    {"name": "month", "sql_type": "TIMESTAMP", "unit": "none", "currency": None, "description": "", "date_format": "iso_datetime"},
    {"name": "revenue", "sql_type": "BIGINT", "unit": "none", "currency": None, "description": ""},
    {"name": "orders", "sql_type": "BIGINT", "unit": "count", "currency": None, "description": ""},
    {"name": "region", "sql_type": "VARCHAR", "unit": "none", "currency": None, "description": ""},
]}


def sample(stop, peaks):
    while not stop.is_set():
        try:
            out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", CONTAINER],
                                 capture_output=True, text=True, timeout=10).stdout
            m = re.match(r"([0-9.]+)\s*([KMG]i?B)", out.strip())
            if m:
                mb = float(m.group(1)) * {"MiB": 1, "GiB": 1024, "KiB": 1 / 1024}.get(m.group(2), 1)
                peaks.append(mb)
        except Exception:
            pass


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=120)
    pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
    ds = c.post("/api/datasets/upload", data={"project_id": pid},
                files={"file": ("tsml.csv", CSV.encode(), "text/csv")}).json()
    did = ds["id"]
    c.post(f"/api/datasets/{did}/confirm", json=CONFIRM).raise_for_status()

    stop, peaks = threading.Event(), []
    t = threading.Thread(target=sample, args=(stop, peaks)); t.start()
    t0 = time.perf_counter()
    eid = c.post(f"/api/datasets/{did}/predict",
                 json={"task": "regression", "target": "revenue", "features": ["orders", "region"]}).json()["experiment_id"]
    status = "running"
    for _ in range(90):
        status = c.get(f"/api/experiments/{eid}").json()["status"]
        if status != "running":
            break
        time.sleep(1)
    fcast = c.post(f"/api/datasets/{did}/forecast",
                   json={"date_column": "month", "value_column": "revenue", "aggregation": "sum", "period": "month"}).json()
    wall = time.perf_counter() - t0
    time.sleep(1); stop.set(); t.join()

    peak = round(max(peaks), 1) if peaks else None
    print(f"prediction status: {status}")
    print(f"forecast verdict: {fcast.get('verdict', fcast.get('detail', '?'))}  "
          f"(future points: {len(fcast.get('future', []))})")
    print(f"wall time (predict + forecast): {wall:.1f}s")
    print(f"peak container memory: {peak} MiB of 2048 MiB (2 GB limit)  [{len(peaks)} samples]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
