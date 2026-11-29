#!/usr/bin/env python
"""P8-lite: compute expected answers with independent pandas for all three datasets and
write eval/expected.json. Retail reuses the stored fixture; taxi/payroll evaluate the
pandas expressions in their question JSONs on the frozen slices. Asserts that every
top-1 question has a strictly unique winner (else it must be replaced).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
Q = ROOT / "eval" / "questions"
OUT = ROOT / "eval" / "expected.json"


def _assert_unique(series, qid):
    s = series.sort_values(ascending=False)
    if len(s) < 2 or not (s.iloc[0] > s.iloc[1]):
        raise SystemExit(f"TOP-1 NOT UNIQUE for {qid}: replace the question "
                         f"(top two: {list(s.index[:2])} = {list(s.iloc[:2])})")
    return str(s.index[0]), s


def retail_env(csv):
    df = pd.read_csv(csv, dtype=str, keep_default_na=False, encoding="utf-8")
    inv = df["InvoiceNo"].astype(str); stock = df["StockCode"].astype(str)
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    price = pd.to_numeric(df["UnitPrice"], errors="coerce")
    cust = df["CustomerID"].astype(str).str.strip()
    country = df["Country"].astype(str)
    month = pd.to_datetime(df["InvoiceDate"], errors="coerce").dt.strftime("%Y-%m")
    return {"df": df, "inv": inv, "stock": stock, "qty": qty, "price": price,
            "cust": cust, "country": country, "month": month}


def compute_retail():
    spec = json.loads((Q / "retail.json").read_text())
    fix = json.loads((ROOT / "backend/tests/fixtures/ask_questions.json").read_text())
    pandas_by_id = {q["id"]: q["pandas"] for q in fix["questions"]}
    env = retail_env(ROOT / "data" / "online_retail.csv")
    rev = env["qty"] * env["price"]
    out = {}
    for q in spec["questions"]:
        val = eval(pandas_by_id[q["id"]], {}, env)  # noqa: S307
        out[q["id"]] = {"grade": q["grade"], "expected": val}
    _assert_unique(rev.groupby(env["month"]).sum(), "best_month")
    _assert_unique(rev.groupby(env["country"]).sum(), "top_country")
    # Store FULL-PRECISION numeric expecteds (the fixture pandas pre-rounds to 2 dp; with
    # the 1e-6 tolerance that wrongly fails a correct answer, e.g. aov). No pre-rounding.
    out["revenue"]["expected"] = float(rev.sum())
    out["aov"]["expected"] = float(rev.sum()) / int(env["inv"].nunique())
    # A-priori accepted alternative for aov (graded ambiguous_pass): net revenue after
    # excluding 'C' invoices and Quantity<=0 lines, divided by distinct remaining invoices.
    # Fixed definition -- NOT tuned to any model output; full precision.
    m = (~env["inv"].str.startswith("C")) & (env["qty"] > 0)
    out["aov"]["alt"] = float(rev[m].sum()) / int(env["inv"][m].nunique())
    return out


def compute_csv(name):
    spec = json.loads((Q / f"{name}.json").read_text())
    df = pd.read_csv(ROOT / spec["source"], dtype=str, keep_default_na=False, encoding="utf-8")
    ns = {"pd": pd, "df": df}
    out = {}
    for q in spec["questions"]:
        g = q["grade"]
        if g == "trap":
            out[q["id"]] = {"grade": g}
            continue
        if "series" in q:
            label, _ = _assert_unique(eval(q["series"], ns), q["id"])  # noqa: S307
            if g == "topN":
                s = eval(q["series"], ns).sort_values(ascending=False)
                out[q["id"]] = {"grade": g, "expected": [str(i) for i in s.index[:q.get("n", 5)]]}
            else:
                out[q["id"]] = {"grade": g, "expected": label}
        else:
            out[q["id"]] = {"grade": g, "expected": eval(q["value"], ns)}  # noqa: S307
            if g == "numeric_ambiguous":
                out[q["id"]]["alt"] = eval(q["alt"], ns)  # noqa: S307
    return out


def main() -> int:
    data = {"retail": compute_retail(), "taxi": compute_csv("taxi"), "payroll": compute_csv("payroll")}
    OUT.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    for ds, qs in data.items():
        print(f"\n[{ds}]")
        for qid, e in qs.items():
            print(f"  {qid:18} {e['grade']:18} {e.get('expected', '(trap)')}"
                  + (f"  alt={e['alt']}" if "alt" in e else ""))
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
