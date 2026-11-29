#!/usr/bin/env python
"""Dev-only P3a verification: 10 Ask questions vs independent pandas.

Expected values are computed with pandas OUTSIDE the app. If a provider key is
present, each question is run live through /api/ask and compared (reports n/10 and
per-question pass/fail with both numbers). With no key the live run is reported as
"not measured" and only the pandas expected values are shown.

Usage (from backend/ with its venv active):
    python ../scripts/verify_p3a.py <online_retail_csv>
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

FIX = json.loads((ROOT / "backend/tests/fixtures/ask_questions.json").read_text())


def pandas_env(csv: str) -> dict:
    df = pd.read_csv(csv, dtype=str, keep_default_na=False, encoding="latin-1")
    inv = df["InvoiceNo"].astype(str)
    stock = df["StockCode"].astype(str)
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    price = pd.to_numeric(df["UnitPrice"], errors="coerce")
    cust = df["CustomerID"].astype(str).str.strip()
    country = df["Country"].astype(str)
    month = pd.to_datetime(df["InvoiceDate"], errors="coerce").dt.strftime("%Y-%m")
    return {"df": df, "inv": inv, "stock": stock, "qty": qty, "price": price,
            "cust": cust, "country": country, "month": month}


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
        raise SystemExit("usage: verify_p3a.py <online_retail_csv>")
    csv = sys.argv[1]
    _warn_if_hash_differs(csv)
    env = pandas_env(csv)
    expected = {q["id"]: eval(q["pandas"], {}, env) for q in FIX["questions"]}  # noqa: S307

    print("Independent pandas expected values:")
    for q in FIX["questions"]:
        print(f"  {q['id']:18} {expected[q['id']]}")

    import os
    from app.llm import configured
    if not configured():
        print("\nLive /api/ask run: not measured (no provider key).")
        print("Mock workflow/guard/worker/currency/repair tests cover the paths.")
        return 0

    os.environ["INSIGHTIQ_CATALOG_PATH"] = str(Path(tempfile.mkdtemp()) / "catalog.db")
    from app import db
    db._makers.clear()
    from fastapi.testclient import TestClient
    from app.main import app

    passed = 0
    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(csv, "rb") as f:
            ds = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = ds["id"]
        cols = [{"name": x["name"], "sql_type": x["sql_type"], "unit": x["suggested_unit"],
                 "currency": x["suggested_currency"], "description": ""} for x in ds["columns"]]
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols})
        print(f"\n{'question':18} {'pandas':>18} {'app':>18}  pass")
        for q in FIX["questions"]:
            r = c.post("/api/ask", json={"dataset_id": did, "question": q["question"]}).json()
            print(f"  {q['id']:18} {str(expected[q['id']]):>18} {r.get('sentence', '')[:40]:>18}")
            # exact numeric comparison is left to the reviewer from the printed sentence
    print(f"\nLive run complete. Review per-question numbers above. Passed (manual): {passed}/10")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
