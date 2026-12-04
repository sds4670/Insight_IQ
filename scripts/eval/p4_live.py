#!/usr/bin/env python
"""P4 live (<=6 provider calls): on Online Retail, ask revenue / invoices / top country
once each, save + pin all three, export the dashboard PDF to a real file. 0 provider calls
during save/pin/PDF. Run scripts/dev/pdf_check.py on the written file afterwards.

Run from backend/ with its venv. Usage: python ../scripts/eval/p4_live.py --out <path> [--pace 12]
"""
import argparse
import tempfile
from pathlib import Path

import run as R
import app.llm as llm
from app import db
from app.main import app
from app.settings import settings
from fastapi.testclient import TestClient

QUESTIONS = [
    ("revenue", "What was our total revenue?"),
    ("invoices", "How many invoices are there?"),
    ("top_country", "Which country has the highest total revenue?"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pace", type=float, default=12.0)
    args = ap.parse_args()
    llm.plan = R.paced_plan(llm.plan, args.pace)
    settings.catalog_path = str(Path(tempfile.mkdtemp()) / "catalog.db")
    db._makers.clear()

    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(R.DATASETS["retail"]["csv"], "rb") as f:
            dd = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = dd["id"]
        c.post(f"/api/datasets/{did}/confirm",
               json={"columns": R.confirm_payload(dd["columns"], "retail")})
        for name, q in QUESTIONS:
            r = c.post("/api/ask", json={"dataset_id": did, "question": q}).json()
            if r.get("sentence") == llm.LIMIT_MESSAGE or not r.get("sql"):
                print(f"STOP: {name!r} produced no SQL (sentence={r.get('sentence')!r})")
                return 2
            print(f"  {name}: {r['sentence']}\n    sql={r['sql']}")
            ch = c.post("/api/charts", json={
                "dataset_id": did, "title": name, "question": q, "sql": r["sql"],
                "chart_spec": r["chart"], "matched_metric": r.get("matched_metric"),
                "explanation": r.get("explanation", ""), "currency": r.get("currency"),
                "prompt_version": r["versions"]["prompt"],
                "workflow_version": r["versions"]["workflow"]}).json()
            c.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": ch["id"]})
        pdf = c.get(f"/api/projects/{pid}/dashboard/pdf")
        Path(args.out).write_bytes(pdf.content)
        print(f"wrote {args.out} ({len(pdf.content)} bytes), content-type {pdf.headers.get('content-type')}")
    print(f"provider calls: {R.CALLS['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
