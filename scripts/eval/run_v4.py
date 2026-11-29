#!/usr/bin/env python
"""P3c regression: run 1 of all 26 questions in both modes under prompt v4, EVAL_MODE on.
Writes to eval/results/v4/<dataset>.jsonl so the v3 results are preserved. Resumable,
paced, cap. Reuses run.py helpers (grader/app untouched)."""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import run as R
import app.llm as llm
from app import db
from app.main import app
from app.settings import settings
from fastapi.testclient import TestClient

V4 = R.RESULTS / "v4"
V4.mkdir(parents=True, exist_ok=True)


def done_keys(ds):
    p = V4 / f"{ds}.jsonl"
    keys = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                keys.add((r["qid"], r["mode"], r["run"]))
    return keys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=58)
    ap.add_argument("--pace", type=float, default=12.0)
    args = ap.parse_args()
    llm.plan = R.paced_plan(llm.plan, args.pace)
    stop = None
    for ds, cfg in R.DATASETS.items():
        if stop:
            break
        questions = json.loads((R.QDIR / f"{ds}.json").read_text())["questions"]
        done = done_keys(ds)
        settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
        db._makers.clear()
        out = (V4 / f"{ds}.jsonl").open("a", encoding="utf-8")
        with TestClient(app) as c:
            pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
            with open(cfg["csv"], "rb") as f:
                d = c.post("/api/datasets/upload", data={"project_id": pid},
                           files={"file": (f"{ds}.csv", f, "text/csv")}).json()
            did = d["id"]
            c.post(f"/api/datasets/{did}/confirm",
                   json={"columns": R.confirm_payload(d["columns"], ds)})
            for m in cfg["metrics"]:
                c.post(f"/api/datasets/{did}/metrics", json=m)
            for mode in ("on", "off"):
                if stop:
                    break
                for q in questions:
                    if (q["id"], mode, 1) in done:
                        continue
                    if R.CALLS["n"] >= args.cap:
                        stop = f"call cap {args.cap} reached"
                        break
                    r = c.post("/api/ask", json={"dataset_id": did, "question": q["question"],
                                                 "retrieval": mode == "on", "use_cache": False}).json()
                    if r.get("sentence") == llm.LIMIT_MESSAGE:
                        stop = f"provider limit at {ds}/{q['id']}/{mode}"
                        break
                    out.write(json.dumps({"dataset": ds, "qid": q["id"], "mode": mode, "run": 1,
                              "sql": r.get("sql"), "repairs": r.get("repairs"),
                              "clarification": r.get("clarification"), "sentence": r.get("sentence"),
                              "result": r.get("result"), "error_state": r.get("error_state"),
                              "versions": r.get("versions"),
                              "ts": datetime.now(timezone.utc).isoformat()}, default=str) + "\n")
                    out.flush()
        out.close()
    done_total = sum(len(done_keys(d)) for d in R.DATASETS)
    print(f"v4 provider calls: {R.CALLS['n']} | v4 cells {done_total}/52 | stop: {stop or 'complete'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
