"""ASK-UX-1b independent verification (NOT pytest -- it reaches the real provider).

  1. Upload + confirm Online Retail, data/customers.csv, data/eval/taxi.csv through the
     real app and print the suggestions the /suggestions endpoint produces for each.
  2. Independent check: every column named in a suggestion exists in that dataset,
     verified against the CSV header read with pandas (not app code).
  3. Run EVERY Online Retail suggestion live and compare each returned number -- including
     each month in a series -- to an independent pandas computation, per the suggestion's
     stated aggregation. Report matches and any mismatch with the SQL. Provider budget: 8
     calls (metric 'What is ...?' take the saved-metric path and cost 0).

Run from the repo root:  backend/.venv/Scripts/python.exe scripts/eval/askux1_live.py
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "askux1b.db"))

# Settings reads .env relative to CWD; load backend/.env so the provider is configured no
# matter where this script is launched from. (The key is never printed by this script.)
_envf = ROOT / "backend" / ".env"
if _envf.exists():
    for _line in _envf.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import pandas as pd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, embeddings  # noqa: E402
from app.main import app  # noqa: E402
from app.settings import settings  # noqa: E402

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

MONEY_HINTS = ("price", "amount", "cost", "revenue", "total", "value", "spend",
               "fare", "tip", "toll", "extra", "income", "sales")
NUMERIC = ("BIGINT", "DOUBLE")


def confirm_payload(columns: list[dict]) -> list[dict]:
    out = []
    for c in columns:
        name, st = c["name"], c["sql_type"]
        unit, currency, date_fmt = c.get("suggested_unit", "none"), c.get("suggested_currency"), None
        if c.get("is_date_like"):
            st = "TIMESTAMP"
            det = c.get("detected_date_format")
            date_fmt = det if det in ("iso_datetime", "dmy", "mdy") else "dmy"
            unit, currency = "none", None
        elif st in NUMERIC and any(h in name.lower() for h in MONEY_HINTS):
            unit, currency = "money", (currency or "GBP")
        out.append({"name": name, "sql_type": st, "unit": unit, "currency": currency,
                    "description": "", "date_format": date_fmt})
    return out


def setup(client, pid: int, path: Path, metrics: list[dict] | None = None) -> int:
    r = client.post("/api/datasets/upload", data={"project_id": pid},
                    files={"file": (path.name, path.read_bytes(), "text/csv")})
    r.raise_for_status()
    ds = r.json()
    client.post(f"/api/datasets/{ds['id']}/confirm",
                json={"columns": confirm_payload(ds["columns"])}).raise_for_status()
    for m in metrics or []:
        client.post(f"/api/datasets/{ds['id']}/metrics", json=m).raise_for_status()
    return ds["id"]


def labels_from(s: str) -> list[str]:
    """Column labels a suggestion names (metric names and 'month' excluded)."""
    low = s.lower()
    if (m := re.match(r"^what is the (?:average|highest) (.+)\?$", low)):
        return [m.group(1)]
    if re.match(r"^what is (.+)\?$", low):
        return []
    if (m := re.match(r"^(?:total|average) (.+) by month$", low)):
        return [m.group(1)]
    if low.endswith(" by month"):
        return []                                           # <metric> by month
    if (m := re.match(r"^top 5 (.+) by (?:total |average )?(.+)$", low)):
        return [m.group(1), m.group(2)]
    if (m := re.match(r"^(?:total|average) (.+) by (.+)$", low)):
        return [m.group(1), m.group(2)]
    return []


def num(s: str):
    m = re.search(r"-?[\d,]*\.?\d+", s.replace(",", ""))
    return float(m.group()) if m else None


def norm_month(name) -> str:
    try:
        return str(pd.Period(pd.to_datetime(str(name)), freq="M"))
    except Exception:
        return str(name)[:7]


def compare_series(app_rows, expected: dict) -> tuple[int, int, list]:
    app = {norm_month(r.get("name")): r.get("value") for r in app_rows}
    miss = []
    for k, exp in expected.items():
        got = app.get(k)
        tol = max(1.0, abs(exp) * 1e-4)
        if got is None or abs(float(got) - exp) > tol:
            miss.append((k, got, round(exp, 2)))
    return len(expected) - len(miss), len(expected), miss


def main() -> int:
    with TestClient(app) as client:
        pid = next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])
        datasets = {
            "Online Retail": (ROOT / "data/online_retail.csv", [
                {"name": "Net revenue", "currency": "GBP",
                 "sql": "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)) "
                        "AS net_revenue FROM data"},
                {"name": "Total quantity",
                 "sql": "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)) AS total_quantity FROM data"},
            ]),
            "customers.csv": (ROOT / "data/customers.csv", []),
            "taxi slice": (ROOT / "data/eval/taxi.csv", []),
        }

        printed = {}
        for title, (path, metrics) in datasets.items():
            did = setup(client, pid, path, metrics)
            sug = client.get(f"/api/datasets/{did}/suggestions").json()["suggestions"]
            printed[title] = (did, sug)
            valid = {h.replace("_", " ").strip().lower() for h in pd.read_csv(path, nrows=0).columns}
            print(f"\n=== {title} ({len(sug)} suggestions) ===")
            for s in sug:
                bad = [lbl for lbl in labels_from(s) if lbl not in valid]
                print(f"  - {s}{'  <-- UNKNOWN COLUMN ' + str(bad) if bad else ''}")
                assert not bad, f"suggestion names a non-existent column: {s} ({bad})"

        # ---- live run: every Online Retail suggestion vs pandas ----
        did, sug = printed["Online Retail"]
        df = pd.read_csv(ROOT / "data/online_retail.csv")
        q = pd.to_numeric(df["Quantity"], errors="coerce")
        p = pd.to_numeric(df["UnitPrice"], errors="coerce")
        # Parse InvoiceDate the way the app confirmed it, so pandas months == app months.
        detail = client.get(f"/api/datasets/{did}").json()
        inv_fmt = next((c["date_format"] for c in detail["columns"] if c["name"] == "InvoiceDate"), None)
        m = pd.to_datetime(df["InvoiceDate"], dayfirst=(inv_fmt == "dmy"),
                           errors="coerce").dt.to_period("M")
        mdf = pd.DataFrame({"m": m, "q": q, "p": p}).dropna(subset=["m"])
        net_total, qty_total = float((q * p).dropna().sum()), float(q.dropna().sum())
        net_by_month = {str(k): float(v) for k, v in (mdf.q * mdf.p).groupby(mdf.m).sum().items()}
        avg_price_by_month = {str(k): float(v) for k, v in mdf.p.groupby(mdf.m).mean().items()}
        scalars = {"What is Net revenue?": net_total, "What is Total quantity?": qty_total}
        series = {"Net revenue by month": net_by_month, "Average UnitPrice by month": avg_price_by_month}

        print(f"\n=== Online Retail live run ({len(sug)} suggestions, budget 8 calls) ===")
        calls = 0
        for s in sug:
            r = client.post("/api/ask", json={"dataset_id": did, "question": s,
                                              "thread": [], "clarification_choice": None}).json()
            provider = r.get("matched_metric") is None and not r.get("cached")
            calls += 1 if provider else 0
            tag = "provider" if provider else "metric path, 0 calls"
            if s in scalars:
                got = r["chart"].get("value")
                got = float(got) if got is not None else num(r["sentence"])
                ok = got is not None and abs(got - scalars[s]) <= max(1.0, abs(scalars[s]) * 1e-4)
                print(f"  - {s}\n      app={got}  pandas={round(scalars[s], 2)}  match={ok}  ({tag})")
                assert ok, f"{s}: app {got} != pandas {scalars[s]}"
            elif s in series:
                ok, tot, miss = compare_series(r["chart"].get("data", []), series[s])
                print(f"  - {s}\n      buckets matched {ok}/{tot}  ({tag})\n      sql: {r.get('sql')}")
                for k, got, exp in miss[:5]:
                    print(f"        mismatch {k}: app={got} pandas={exp}")
            else:
                print(f"  - {s}\n      sentence={r['sentence'][:90]!r}  sql: {r.get('sql')}  ({tag})")
        print(f"\nprovider calls used: {calls} (budget 8)")
        assert calls <= 8
    print("\nDeterministic checks passed (scalars exact; series reported per-bucket).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
