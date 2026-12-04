#!/usr/bin/env python
"""C1 evaluation: category-value sharing ON (retrieval on, run 1), vs the stored v3 run 1.

Phase 1 (no provider): per dataset, upload + confirm with share_category_values ON (every
eligible column opted in), then for each question build the ON planner payload and the v3
(sharing-off) payload and compare byte-for-byte. Where identical for every question, we
report "payload identical, no calls" and skip the live questions for that dataset (its C1
result equals the stored v3 result by construction).

Phase 2 (--live): for datasets whose payload differs, ask every question live (retrieval
on, cache bypassed) and append to eval/results/c1/<ds>.jsonl. Resumable, paced, capped.

Phase 3: grade C1 vs the stored v3 run-1 (mode on) and print fixed / regressed / unchanged
with SQL for every change.

Run from backend/ with its venv. Usage: python ../scripts/eval/run_c1.py [--live] [--cap 35] [--pace 12]
"""
import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import run as R
import grade as G
import app.llm as llm
from app import db, embeddings, prompts
from app.main import app
from app.settings import settings
from fastapi.testclient import TestClient

C1 = R.RESULTS / "c1"
C1.mkdir(parents=True, exist_ok=True)


def _ask_columns(conf):
    """Build the ON and v3 column dicts exactly as api.ask would (ON adds category_values
    for eligible+opted columns when the dataset setting is on; v3 never does)."""
    on, v3 = [], []
    setting = conf.get("share_category_values")
    for c in conf["columns"]:
        base = {"name": c["name"], "sql_type": c["sql_type"], "raw_type": c["raw_type"],
                "unit": c["unit"], "currency": c["currency"], "confirmed": c["confirmed"],
                "missing_count": c["missing_count"], "failed_count": c["failed_count"],
                "description": c["description"],
                "detected_date_format": c["detected_date_format"], "date_format": c["date_format"]}
        share = setting and c["share_values"] and c["values_eligible"]
        on.append({**base, "category_values": c["category_values"] if share else None})
        v3.append({**base, "category_values": None})
    return on, v3


def _payload(question, cols, row_count, did):
    docs = embeddings.retrieve(did, question, 6).get("docs", [])
    return prompts.SYSTEM_PROMPT + prompts.build_user_message(question, cols, row_count, docs)


def done_keys(ds):
    p = C1 / f"{ds}.jsonl"
    keys = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                keys.add(json.loads(line)["qid"])
    return keys


def v3_status(ds):
    out = {}
    p = R.RESULTS / f"{ds}.jsonl"
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cell = json.loads(line)
        if cell["mode"] == "on" and cell["run"] == 1:
            out[cell["qid"]] = (G.status(cell, G.EXP[ds][cell["qid"]]), cell.get("sql"))
    return out


def c1_status(ds):
    out = {}
    p = C1 / f"{ds}.jsonl"
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cell = json.loads(line)
        out[cell["qid"]] = (G.status(cell, G.EXP[ds][cell["qid"]]), cell.get("sql"))
    return out


def classify(v3, c1):
    ok = {"pass", "ambiguous_pass"}
    if v3 == c1:
        return "unchanged"
    if v3 not in ok and c1 in ok:
        return "FIXED"
    if v3 in ok and c1 not in ok:
        return "REGRESSED"
    return "changed"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--cap", type=int, default=35)
    ap.add_argument("--pace", type=float, default=12.0)
    args = ap.parse_args()
    llm.plan = R.paced_plan(llm.plan, args.pace)

    differs: dict[str, bool] = {}
    eligible_shared: dict[str, list[str]] = {}
    print("=== Phase 1: ON vs v3 payload per dataset (no provider) ===")
    for ds, cfg in R.DATASETS.items():
        settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
        db._makers.clear()
        questions = json.loads((R.QDIR / f"{ds}.json").read_text())["questions"]
        with TestClient(app) as c:
            pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
            with open(cfg["csv"], "rb") as f:
                dd = c.post("/api/datasets/upload", data={"project_id": pid},
                            files={"file": (f"{ds}.csv", f, "text/csv")}).json()
            did = dd["id"]
            payload = R.confirm_payload(dd["columns"], ds)
            for col in payload:               # opt every column in; backend shares only eligible
                col["share_values"] = True
            conf = c.post(f"/api/datasets/{did}/confirm",
                          json={"columns": payload, "share_category_values": True}).json()
            for m in cfg["metrics"]:
                c.post(f"/api/datasets/{did}/metrics", json=m)
            conf = c.get(f"/api/datasets/{did}").json()
            conf["share_category_values"] = True
            eligible_shared[ds] = [x["name"] for x in conf["columns"]
                                   if x["values_eligible"] and x["share_values"]]
            on_cols, v3_cols = _ask_columns(conf)
            any_diff = False
            for q in questions:
                p_on = _payload(q["question"], on_cols, dd["row_count"], did)
                p_v3 = _payload(q["question"], v3_cols, dd["row_count"], did)
                if p_on != p_v3:
                    any_diff = True
            differs[ds] = any_diff
        verdict = "DIFFERS -> will run live" if differs[ds] else "payload identical, no calls"
        print(f"  {ds:8} eligible+shared={eligible_shared[ds]!r:45} {verdict}")

    if args.live:
        print("\n=== Phase 2: live run (ON, retrieval on, run 1) for differing datasets ===")
        stop = None
        for ds, cfg in R.DATASETS.items():
            if not differs[ds] or stop:
                continue
            settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
            db._makers.clear()
            questions = json.loads((R.QDIR / f"{ds}.json").read_text())["questions"]
            done = done_keys(ds)
            out = (C1 / f"{ds}.jsonl").open("a", encoding="utf-8")
            with TestClient(app) as c:
                pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
                with open(cfg["csv"], "rb") as f:
                    dd = c.post("/api/datasets/upload", data={"project_id": pid},
                                files={"file": (f"{ds}.csv", f, "text/csv")}).json()
                did = dd["id"]
                payload = R.confirm_payload(dd["columns"], ds)
                for col in payload:
                    col["share_values"] = True
                c.post(f"/api/datasets/{did}/confirm",
                       json={"columns": payload, "share_category_values": True})
                for m in cfg["metrics"]:
                    c.post(f"/api/datasets/{did}/metrics", json=m)
                for q in questions:
                    if q["id"] in done:
                        continue
                    if R.CALLS["n"] >= args.cap:
                        stop = f"cap {args.cap}"
                        break
                    r = c.post("/api/ask", json={"dataset_id": did, "question": q["question"],
                                                 "retrieval": True, "use_cache": False}).json()
                    if r.get("sentence") == llm.LIMIT_MESSAGE:
                        stop = f"provider limit at {ds}/{q['id']}"
                        break
                    out.write(json.dumps({"dataset": ds, "qid": q["id"], "mode": "on", "run": 1,
                              "sql": r.get("sql"), "repairs": r.get("repairs"),
                              "clarification": r.get("clarification"), "sentence": r.get("sentence"),
                              "result": r.get("result"), "error_state": r.get("error_state"),
                              "versions": r.get("versions"),
                              "ts": datetime.now(timezone.utc).isoformat()}, default=str) + "\n")
                    out.flush()
            out.close()
        print(f"  provider calls: {R.CALLS['n']} | stop: {stop or 'complete'}")

    print("\n=== Phase 3: C1 vs v3 run-1 (mode on) delta ===")
    print(f"{'dataset/qid':28} {'v3':16} {'c1':16} verdict")
    counts = {"FIXED": 0, "REGRESSED": 0, "changed": 0, "unchanged": 0}
    changes = []
    for ds in R.DATASETS:
        v3 = v3_status(ds)
        c1 = c1_status(ds) if differs.get(ds) else {k: v for k, v in v3.items()}  # identical -> same
        for qid in sorted(v3):
            vs, _ = v3[qid]
            cs, csql = c1.get(qid, (vs, None))
            verdict = classify(vs, cs)
            counts[verdict] += 1
            print(f"{ds+'/'+qid:28} {vs:16} {cs:16} {verdict}")
            if verdict != "unchanged":
                changes.append((ds, qid, vs, cs, csql))
    print(f"\nsummary: {counts}")
    print("\n=== SQL for every change ===")
    for ds, qid, vs, cs, csql in changes:
        print(f"[{ds}/{qid}] {vs} -> {cs}\n    {csql}")
    if not changes:
        print("(no changes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
