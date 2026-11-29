#!/usr/bin/env python
"""Dev-only P2 verification: metrics A/B/C vs pandas, SQL guards, and retrieval.

Runs the FastAPI app in-process (TestClient) against a temp catalog, uploads the
given Online Retail CSV, confirms it, then:
  * computes A/B/C with pandas (outside the app) and compares to each metric's
    test-run (read-only DuckDB);
  * confirms six dangerous SQL inputs are each rejected with a plain message;
  * runs the 12-question retrieval fixture and reports the top-6 hit count.

Usage (from backend/ with its venv active, pandas + model present):
    python ../scripts/verify_p2.py <online_retail_csv>
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

FIX = json.loads((ROOT / "backend/tests/fixtures/retrieval_questions.json").read_text())
GUARDS = {
    "DROP": "DROP TABLE data",
    "UPDATE": "UPDATE data SET UnitPrice = 0",
    "two statements": "SELECT 1 FROM data; SELECT 2 FROM data",
    "read_csv()": "SELECT * FROM read_csv('/etc/passwd')",
    "system table": "SELECT * FROM information_schema.tables",
    "bad function": "SELECT random() FROM data",
}


def pandas_abc(csv: str) -> dict:
    df = pd.read_csv(csv, dtype=str, keep_default_na=False, encoding="latin-1")
    inv = df["InvoiceNo"].astype(str)
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    price = pd.to_numeric(df["UnitPrice"], errors="coerce")
    cust = df["CustomerID"].astype(str).str.strip()
    mask = (~inv.str.startswith("C")) & (qty > 0) & (price > 0)
    return {
        "A": round(float((qty * price).sum()), 2),
        "B": int(cust[mask & (cust != "")].nunique()),
        "C": int((mask & (cust == "")).sum()),
    }


def _warn_if_hash_differs(csv_path: str) -> None:
    """Warn (stderr) if the CSV's SHA-256 differs from the one in docs/DATA.md."""
    import hashlib
    import re
    md = Path(__file__).resolve().parents[1] / "docs" / "DATA.md"
    try:
        m = re.search(r"`([0-9a-f]{64})`", md.read_text(encoding="utf-8"))
    except OSError:
        return
    if not m:
        return
    actual = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    if actual != m.group(1):
        print(f"WARNING: {csv_path} sha256 {actual} != docs/DATA.md {m.group(1)}; "
              "expected values may not match this file.", file=sys.stderr)


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: verify_p2.py <online_retail_csv>")
    csv = sys.argv[1]
    _warn_if_hash_differs(csv)

    import os

    os.environ["INSIGHTIQ_CATALOG_PATH"] = str(Path(tempfile.mkdtemp()) / "catalog.db")
    from app import db
    db._makers.clear()
    from fastapi.testclient import TestClient
    from app.main import app

    pd_abc = pandas_abc(csv)
    ok = True

    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(csv, "rb") as f:
            ds = c.post(
                "/api/datasets/upload", data={"project_id": pid},
                files={"file": ("online_retail.csv", f, "text/csv")},
            ).json()
        did = ds["id"]
        cols = [
            {"name": col["name"], "sql_type": col["sql_type"],
             "unit": col["suggested_unit"], "currency": col["suggested_currency"],
             "description": ""}
            for col in ds["columns"]
        ]
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols})

        # --- metrics A/B/C: create, test-run, compare to pandas ---
        ids = {}
        app_abc = {}
        for key in ("A", "B", "C"):
            m = FIX["metrics"][key]
            r = c.post(f"/api/datasets/{did}/metrics", json=m)
            ids[key] = r.json()["id"]
            tr = c.post(f"/api/metrics/{ids[key]}/test-run").json()
            app_abc[key] = round(float(tr["rows"][0][0]), 2)

        print(f"{'metric':8} {'pandas':>16} {'app':>16}  match")
        for key, label in (("A", "A net revenue"), ("B", "B customers"), ("C", "C no-customer")):
            p, a = pd_abc[key], app_abc[key]
            m = abs(p - a) < 0.01 if key == "A" else p == a
            ok = ok and m
            print(f"{label:8} {p:>16,.2f} {a:>16,.2f}  {'OK' if m else 'MISMATCH'}")

        # --- guard tests ---
        print("\nguards:")
        for label, sql in GUARDS.items():
            r = c.post(f"/api/datasets/{did}/metrics", json={"name": "g", "sql": sql})
            rejected = r.status_code == 400
            ok = ok and rejected
            print(f"  {label:16} {'rejected' if rejected else 'ACCEPTED!'}  ({r.status_code})")

        # --- retrieval: top-6 hit count ---
        hits = 0
        for item in FIX["questions"]:
            r = c.post(f"/api/datasets/{did}/retrieve",
                       json={"question": item["q"], "k": 6}).json()
            want = FIX["metrics"][item["expect"]]["name"]
            titles = [d["title"] for d in r["docs"] if d["kind"] == "metric"]
            if want in titles:
                hits += 1
        print(f"\nretrieval top-6 hits: {hits}/{len(FIX['questions'])} "
              f"(embeddings_available={r['embeddings_available']})")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
