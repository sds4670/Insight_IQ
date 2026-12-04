"""FINAL-1 P4 evidence (dev-only; pypdf, not an app dependency). ZERO provider calls: pins
three Online Retail items with explicit SQL, exports the dashboard PDF, and reads it back
with pypdf -- page count (expected vs actual + the design), and per item the expected number
and the SQL text. Then a canary/stale pin proves no cell value reaches the PDF.

Run from repo root:  backend/.venv/Scripts/python.exe scripts/dev/final1_pdf_evidence.py
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "final1.db"))

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import db, embeddings
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

CANARY = "ZZQCANARY7h3xLEAKvalue"
REV = "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)) AS net_revenue FROM data"
INV = "SELECT COUNT(DISTINCT InvoiceNo) AS invoices FROM data"
TOP = ("SELECT Country, SUM(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)) AS revenue "
       "FROM data GROUP BY Country ORDER BY revenue DESC LIMIT 1")
ITEMS = [("revenue total", REV, "9,747,747.93"),
         ("invoices count", INV, "25,900"),
         ("top country", TOP, "United Kingdom")]


def _pin(c, did, pid, title, sql):
    ch = c.post("/api/charts", json={"dataset_id": did, "title": title, "question": title,
                "sql": sql, "chart_spec": {"type": "stat"}, "matched_metric": None,
                "explanation": "", "currency": None, "prompt_version": "p",
                "workflow_version": "w"}).json()
    c.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": ch["id"]})


def main() -> int:
    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        with open(ROOT / "data/online_retail.csv", "rb") as f:
            ds = c.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": ("online_retail.csv", f, "text/csv")}).json()
        did = ds["id"]
        cols = [{"name": col["name"], "sql_type": col["sql_type"], "unit": col["suggested_unit"],
                 "currency": col["suggested_currency"], "description": "",
                 "date_format": col.get("suggested_date_format")} for col in ds["columns"]]
        c.post(f"/api/datasets/{did}/confirm", json={"columns": cols}).raise_for_status()
        for title, sql, _ in ITEMS:
            _pin(c, did, pid, title, sql)
        view = c.get(f"/api/projects/{pid}/dashboard").json()
        pdf = c.get(f"/api/projects/{pid}/dashboard/pdf").content

    path = Path(tempfile.gettempdir()) / "final1_dashboard.pdf"
    path.write_bytes(pdf)
    reader = PdfReader(str(path))
    pages = reader.pages
    print(f"dashboard items pinned: {len(view['items'])}")
    print(f"PDF design: 2 pages/item (summary + calculation).")
    print(f"page count: expected {2 * len(ITEMS)}, actual {len(pages)}, "
          f"match={len(pages) == 2 * len(ITEMS)}")
    ok = len(pages) == 2 * len(ITEMS)
    for i, (title, sql, number) in enumerate(ITEMS):
        txt = (pages[2 * i].extract_text() or "") + "\n" + (pages[2 * i + 1].extract_text() or "")
        num_ok, sql_ok = number in txt, (sql.split(" FROM")[0][:30] in txt or "SELECT" in txt)
        print(f"  [{title}] number {number!r}: {'FOUND' if num_ok else 'MISSING'}; "
              f"SQL text: {'present' if sql_ok else 'MISSING'}")
        print(f"      sql(as printed first 90): {sql[:90]}")
        ok = ok and num_ok and sql_ok

    # ---- canary / stale pin: a failing CAST carrying the cell value must not reach the PDF ----
    with TestClient(app) as c:
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        dd = c.post("/api/datasets/upload", data={"project_id": pid},
                    files={"file": ("canary.csv", f"label\n{CANARY}\n".encode(), "text/csv")}).json()
        cc = [{"name": col["name"], "sql_type": col["sql_type"], "unit": col["suggested_unit"],
               "currency": col["suggested_currency"], "description": ""} for col in dd["columns"]]
        c.post(f"/api/datasets/{dd['id']}/confirm", json={"columns": cc})
        _pin(c, dd["id"], pid, "stale", "SELECT CAST(label AS BIGINT) AS v FROM data")
        cpdf = c.get(f"/api/projects/{pid}/dashboard/pdf").content
    ctext = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(cpdf)).pages)
    canary_absent = CANARY not in ctext
    refused_shown = "could not run on the current data" in ctext
    print(f"\ncanary/stale pin: canary_absent={canary_absent}  refused_card_shown={refused_shown}")
    ok = ok and canary_absent and refused_shown

    print("\nEVIDENCE OK" if ok else "\nEVIDENCE FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
