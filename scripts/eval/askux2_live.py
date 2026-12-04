"""ASK-UX-2 independent verification (NOT pytest -- it reaches the real provider).

Asks 3 Online Retail questions (<=6 provider calls) and checks every number in each
"Explain this answer" against an independent pandas recomputation, grouped by the column
the app actually grouped on (chart.x). A number is allowed only if it equals a recomputed
fact, or appears verbatim inside a group label from the executed rows. Also asserts the
share-of-total line is present only for the additive non-LIMIT case.

Run from the repo root:  backend/.venv/Scripts/python.exe scripts/eval/askux2_live.py
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "askux2.db"))
_envf = ROOT / "backend" / ".env"
if _envf.exists():
    for _line in _envf.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import pandas as pd  # noqa: E402
import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, embeddings  # noqa: E402
from app.answer import _fmt_number  # noqa: E402  (identical formatting -> identical numbers)
from app.main import app  # noqa: E402
from app.settings import settings  # noqa: E402

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False

sys.path.insert(0, str(ROOT / "scripts" / "eval"))
from askux1_live import confirm_payload  # noqa: E402  (reuse the operator-plausible confirm)


def _nums(text: str) -> list[float]:
    return [float(t.replace(",", "")) for t in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def _group_cols(sql):
    g = sqlglot.parse_one(sql, read="duckdb").args.get("group")
    seen, out = set(), []
    for c in (g.find_all(exp.Column) if g else []):
        if c.name not in seen:
            seen.add(c.name); out.append(c.name)
    return out


def pandas_facts(df, grp_cols, kind, k, currency):
    measure = {"revenue": df["q"] * df["p"], "quantity": df["q"], "avgprice": df["p"]}[kind]
    g = measure.groupby([df[c] for c in grp_cols])           # same keys the app grouped on
    s = (g.mean() if kind == "avgprice" else g.sum()).dropna()
    if k:
        s = s.sort_values(ascending=False).head(k)
    vals = list(s.values)
    n, total = len(vals), float(sum(vals))
    facts = [n, max(vals), min(vals), total / n]
    if kind != "avgprice" and not k and total > 0:          # additive, no LIMIT -> share + total
        facts += [round(max(vals) / total * 100, 1), total]
    allowed = set()
    for f in facts:
        allowed |= set(_nums(_fmt_number(f, None))) | set(_nums(_fmt_number(f, currency)))
    first = s.index.get_level_values(0).astype(str)          # label shown = first group column
    for label in first:                                      # digits that are verbatim row labels
        allowed |= set(_nums(label))
    return allowed, n


def main() -> int:
    with TestClient(app) as client:
        pid = next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])
        path = ROOT / "data/online_retail.csv"
        r = client.post("/api/datasets/upload", data={"project_id": pid},
                        files={"file": (path.name, path.read_bytes(), "text/csv")})
        ds = r.json()
        client.post(f"/api/datasets/{ds['id']}/confirm",
                    json={"columns": confirm_payload(ds["columns"])}).raise_for_status()
        did = ds["id"]
        df = pd.read_csv(path)
        df = pd.DataFrame({"q": pd.to_numeric(df["Quantity"], errors="coerce"),
                           "p": pd.to_numeric(df["UnitPrice"], errors="coerce"),
                           "Country": df["Country"], "StockCode": df["StockCode"],
                           "Description": df["Description"]})

        questions = [
            ("total revenue by country", "revenue", None, True),
            ("top 5 products by total quantity", "quantity", 5, False),
            ("average unit price by country", "avgprice", None, False),
        ]
        calls = 0
        for q, kind, k, share_expected in questions:
            ans = client.post("/api/ask", json={"dataset_id": did, "question": q,
                                                "thread": [], "clarification_choice": None}).json()
            calls += 1
            grp = ans.get("chart", {}).get("x")
            explain = ans.get("explain", [])
            has_share = any("% of the total" in s for s in explain)
            print(f"\n=== {q} ===\n  sql: {ans.get('sql')}\n  grouped on: {grp}  share_shown={has_share}")
            for line in explain:
                print(f"    {line}")
            assert explain, f"no explain for: {q}"
            assert has_share == share_expected, f"share presence wrong for: {q}"
            grp_cols = _group_cols(ans.get("sql") or "")
            if not grp_cols or any(gc not in df.columns for gc in grp_cols):
                print(f"  (app grouped on {grp_cols}, not raw columns -> skipping numeric check)")
                continue
            allowed, n = pandas_facts(df, grp_cols, kind, k, ans.get("currency"))
            bad = [x for s in explain for x in _nums(s)
                   if not any(abs(x - a) <= 0.05 for a in allowed)]
            print(f"  pandas groups={n}  unsupported numbers={bad}")
            assert not bad, f"{q}: numbers not backed by pandas: {bad}"
        print(f"\nprovider calls used: {calls} (budget 6)")
        assert calls <= 6
    print("\nAll explain numbers matched pandas; share rules held.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
