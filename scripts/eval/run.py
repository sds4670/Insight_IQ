#!/usr/bin/env python
"""P8-lite run harness. For each dataset: fresh temp catalog, upload, confirm with the
confirm-screen default suggestions (money -> USD for taxi/payroll), then ask every
question in both retrieval modes, 3 runs each, through the live provider with EVAL_MODE
on (cache bypassed). Resumable: each cell is appended to eval/results/<dataset>.jsonl
keyed (dataset,qid,mode,run); completed cells are skipped. Paced; a per-session provider
call cap (default 60) and a provider-limit error both stop cleanly with progress.

Run from backend/ with its venv (loads backend/.env for the provider).
Usage: python ../scripts/eval/run.py [--cap 60] [--pace 9]
"""
import argparse
import json
import os
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
import sys
sys.path.insert(0, str(BACKEND))

from app.settings import settings  # noqa: E402
settings.eval_mode = True

import app.llm as llm  # noqa: E402

RESULTS = ROOT / "eval" / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
QDIR = ROOT / "eval" / "questions"
MODES = ["on", "off"]
RUNS = [1, 2, 3]

METRICS_ABC = [
    {"name": "Net revenue", "currency": "GBP",
     "sql": "SELECT SUM(Quantity * UnitPrice) AS net_revenue FROM data"},
    {"name": "Customers who bought", "currency": None,
     "sql": "SELECT COUNT(DISTINCT CustomerID) AS customers FROM data WHERE InvoiceNo NOT LIKE 'C%' "
            "AND Quantity > 0 AND UnitPrice > 0 AND CustomerID IS NOT NULL"},
    {"name": "Sales lines without a customer", "currency": None,
     "sql": "SELECT COUNT(*) AS n FROM data WHERE InvoiceNo NOT LIKE 'C%' AND Quantity > 0 "
            "AND UnitPrice > 0 AND CustomerID IS NULL"},
]
DATASETS = {
    "retail": {"csv": ROOT / "data" / "online_retail.csv", "metrics": METRICS_ABC},
    "taxi": {"csv": ROOT / "data" / "eval" / "taxi.csv", "metrics": []},
    "payroll": {"csv": ROOT / "data" / "eval" / "payroll.csv", "metrics": []},
}

CALLS = {"n": 0}
LAST = {"t": 0.0}


def paced_plan(real, pace):
    def wrapper(*a, **k):
        dt = time.time() - LAST["t"]
        if LAST["t"] and dt < pace:
            time.sleep(pace - dt)
        LAST["t"] = time.time()
        CALLS["n"] += 1
        return real(*a, **k)
    return wrapper


def done_keys(ds):
    p = RESULTS / f"{ds}.jsonl"
    keys = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                keys.add((r["qid"], r["mode"], r["run"]))
    return keys


def confirm_payload(columns, dataset):
    out = []
    for c in columns:
        col = {"name": c["name"], "sql_type": c["sql_type"], "unit": c["suggested_unit"],
               "currency": c["suggested_currency"], "description": ""}
        if c.get("is_date_like") and c.get("detected_date_format") not in (None, "ambiguous"):
            col["sql_type"] = "TIMESTAMP"
            col["date_format"] = c["detected_date_format"]
        if col["unit"] == "money" and dataset in ("taxi", "payroll"):
            col["currency"] = "USD"
        out.append(col)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=60)
    ap.add_argument("--pace", type=float, default=9.0)
    args = ap.parse_args()
    llm.plan = paced_plan(llm.plan, args.pace)

    setup = {"model": settings.llm_model, "temperature": 0, "date": date.today().isoformat(),
             "prompt_version": __import__("app.prompts", fromlist=["PROMPT_VERSION"]).PROMPT_VERSION,
             "workflow_version": __import__("app.workflow", fromlist=["WORKFLOW_VERSION"]).WORKFLOW_VERSION,
             "confirmed": {}, "date_findings": {}}

    total_cells = sum(len(json.loads((QDIR / f"{d}.json").read_text())["questions"]) for d in DATASETS) * len(MODES) * len(RUNS)
    completed = sum(len(done_keys(d)) for d in DATASETS)
    stop_reason = None

    for ds, cfg in DATASETS.items():
        if stop_reason:
            break
        spec = json.loads((QDIR / f"{ds}.json").read_text())
        questions = spec["questions"]
        done = done_keys(ds)
        settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
        from app import db
        db._makers.clear()
        from fastapi.testclient import TestClient
        from app.main import app
        out = (RESULTS / f"{ds}.jsonl").open("a", encoding="utf-8")
        with TestClient(app) as c:
            pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
            with open(cfg["csv"], "rb") as f:
                dd = c.post("/api/datasets/upload", data={"project_id": pid},
                            files={"file": (f"{ds}.csv", f, "text/csv")}).json()
            did = dd["id"]
            payload = confirm_payload(dd["columns"], ds)
            conf = c.post(f"/api/datasets/{did}/confirm", json={"columns": payload}).json()
            setup["confirmed"][ds] = [{"name": x["name"], "sql_type": x["sql_type"],
                                       "unit": x["unit"], "currency": x["currency"],
                                       "date_format": x["date_format"]} for x in conf["columns"]]
            setup["date_findings"][ds] = [
                x["name"] for x in dd["columns"]
                if ("time" in x["name"].lower() or "date" in x["name"].lower())
                and not x.get("is_date_like")]
            for m in cfg["metrics"]:
                c.post(f"/api/datasets/{did}/metrics", json=m)

            for mode in MODES:
                for run in RUNS:
                    for q in questions:
                        key = (q["id"], mode, run)
                        if key in done:
                            continue
                        if CALLS["n"] >= args.cap:
                            stop_reason = f"call cap {args.cap} reached"
                            break
                        r = c.post("/api/ask", json={"dataset_id": did, "question": q["question"],
                                                     "retrieval": mode == "on", "use_cache": False}).json()
                        if r.get("sentence") == llm.LIMIT_MESSAGE:
                            stop_reason = "provider limit reached"
                        rec = {"dataset": ds, "qid": q["id"], "mode": mode, "run": run,
                               "sql": r.get("sql"), "repairs": r.get("repairs"),
                               "clarification": r.get("clarification"), "sentence": r.get("sentence"),
                               "result": r.get("result"), "error_state": r.get("error_state"),
                               "versions": r.get("versions"),
                               "ts": datetime.now(timezone.utc).isoformat()}
                        if stop_reason == "provider limit reached":
                            stop_reason = f"provider limit reached at {ds}/{q['id']}/{mode}/run{run}"
                            break
                        out.write(json.dumps(rec, default=str) + "\n")
                        out.flush()
                        completed += 1
                    if stop_reason:
                        break
                if stop_reason:
                    break
        out.close()

    (RESULTS / "setup.json").write_text(json.dumps(setup, indent=2, default=str), encoding="utf-8")
    print(f"provider calls this session: {CALLS['n']} | cells done {completed}/{total_cells}")
    print("stop reason:", stop_reason or "all cells complete")
    print("date-detection findings (date/time cols NOT auto-detected):", setup["date_findings"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
