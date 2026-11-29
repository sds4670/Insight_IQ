#!/usr/bin/env python
"""P8-lite adaptive continuation (reuses run.py helpers; grader/app untouched).
Plan: run 1 then run 2 for taxi/off, payroll/on, payroll/off; run 3 for a dataset-mode
only if run1 and run2 differ in graded status on any question. Resumable, paced, cap 60.
"""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import run as R          # sets settings.eval_mode=True; provides helpers/constants
import grade as G        # status() + EXP (expected.json)
import app.llm as llm
from app import db
from app.main import app
from app.settings import settings
from fastapi.testclient import TestClient

PLAN = {"taxi": ["off"], "payroll": ["on", "off"]}


def _record(ds, q, mode, run, r):
    return {"dataset": ds, "qid": q["id"], "mode": mode, "run": run,
            "sql": r.get("sql"), "repairs": r.get("repairs"), "clarification": r.get("clarification"),
            "sentence": r.get("sentence"), "result": r.get("result"),
            "error_state": r.get("error_state"), "versions": r.get("versions"),
            "ts": datetime.now(timezone.utc).isoformat()}


def _status_by_qid(ds, mode, run):
    out = {}
    p = R.RESULTS / f"{ds}.jsonl"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                c = json.loads(line)
                if c["mode"] == mode and c["run"] == run:
                    out[c["qid"]] = G.status(c, G.EXP[ds][c["qid"]])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=60)
    ap.add_argument("--pace", type=float, default=12.0)
    args = ap.parse_args()
    llm.plan = R.paced_plan(llm.plan, args.pace)
    stop = None

    for ds, modes in PLAN.items():
        if stop:
            break
        questions = json.loads((R.QDIR / f"{ds}.json").read_text())["questions"]
        done = R.done_keys(ds)
        settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
        db._makers.clear()
        out = (R.RESULTS / f"{ds}.jsonl").open("a", encoding="utf-8")
        with TestClient(app) as c:
            pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
            with open(R.DATASETS[ds]["csv"], "rb") as f:
                d = c.post("/api/datasets/upload", data={"project_id": pid},
                           files={"file": (f"{ds}.csv", f, "text/csv")}).json()
            did = d["id"]
            c.post(f"/api/datasets/{did}/confirm",
                   json={"columns": R.confirm_payload(d["columns"], ds)})

            def run_cells(mode, run):
                nonlocal stop
                for q in questions:
                    if (q["id"], mode, run) in done:
                        continue
                    if R.CALLS["n"] >= args.cap:
                        stop = f"call cap {args.cap} reached"
                        return
                    r = c.post("/api/ask", json={"dataset_id": did, "question": q["question"],
                                                 "retrieval": mode == "on", "use_cache": False}).json()
                    if r.get("sentence") == llm.LIMIT_MESSAGE:
                        stop = f"provider limit at {ds}/{q['id']}/{mode}/run{run}"
                        return
                    out.write(json.dumps(_record(ds, q, mode, run, r), default=str) + "\n")
                    out.flush()
                    done.add((q["id"], mode, run))

            for mode in modes:
                if stop:
                    break
                run_cells(mode, 1)
                if stop:
                    break
                run_cells(mode, 2)
                if stop:
                    break
                s1, s2 = _status_by_qid(ds, mode, 1), _status_by_qid(ds, mode, 2)
                flips = [q for q in s1 if q in s2 and s1[q] != s2[q]]
                if flips and R.CALLS["n"] < args.cap:
                    print(f"{ds}/{mode}: run1 vs run2 status flips on {flips} -> run 3")
                    run_cells(mode, 3)
        out.close()

    total = sum(len(json.loads((R.QDIR / f"{d}.json").read_text())["questions"]) for d in R.DATASETS) * 2 * 3
    completed = sum(len(R.done_keys(d)) for d in R.DATASETS)
    print(f"provider calls this session: {R.CALLS['n']} | cells now {completed}/{total}")
    print("stop reason:", stop or "adaptive plan complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
