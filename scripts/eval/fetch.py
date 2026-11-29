#!/usr/bin/env python
"""P8-lite: fetch the two evaluation slices ONCE into data/eval/ (gitignored).

Records URL, fetch date, row count and SHA-256 in data/eval/manifest.json and in a
marked section of docs/DATA.md. On a later run the files are NOT refetched; if a file's
hash no longer matches the manifest a warning is printed. Use --force to refetch.

Payroll name columns (last_name, first_name, mid_init) are dropped via $select.
"""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "data" / "eval"
DATA_MD = ROOT / "docs" / "DATA.md"
START, END = "<!-- EVAL-SLICES:START -->", "<!-- EVAL-SLICES:END -->"

PAYROLL_COLS = ("fiscal_year,payroll_number,agency_name,agency_start_date,"
                "work_location_borough,title_description,leave_status_as_of_june_30,"
                "base_salary,pay_basis,regular_hours,regular_gross_paid,ot_hours,"
                "total_ot_paid,total_other_pay")

SOURCES = {
    "taxi": {
        "url": "https://data.cityofchicago.org/resource/wrvz-psew.csv",
        "params": {"$where": "trip_start_timestamp between '2023-01-01T00:00:00' "
                             "and '2023-01-08T00:00:00'", "$limit": "100000"},
        "note": "Chicago Taxi Trips, week 2023-01-01..2023-01-08 (City of Chicago Open Data).",
    },
    "payroll": {
        "url": "https://data.cityofnewyork.us/resource/k397-673e.csv",
        "params": {"$select": PAYROLL_COLS,
                   "$where": "fiscal_year=2023 AND work_location_borough='BROOKLYN'",
                   "$limit": "60000"},
        "note": "NYC Citywide Payroll, FY2023 Brooklyn (NYC OpenData; name columns dropped).",
    },
}


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _rows(p: Path) -> int:
    with p.open("r", encoding="utf-8") as f:
        return sum(1 for _ in f) - 1


def _write_data_md(manifest: dict) -> None:
    lines = [START, "", "## Evaluation slices (P8-lite, frozen)", "",
             "Fetched once by `scripts/eval/fetch.py` into `data/eval/` (gitignored); "
             "never refetched. A hash mismatch warns.", ""]
    for name, m in manifest.items():
        lines += [f"**{name}** — {m['note']}",
                  f"- URL: `{m['url']}` params `{json.dumps(m['params'])}`",
                  f"- Fetched: {m['fetched']} · rows: **{m['rows']:,}**",
                  f"- SHA-256: `{m['sha256']}`", ""]
    block = "\n".join(lines) + END + "\n"
    text = DATA_MD.read_text(encoding="utf-8")
    if START in text and END in text:
        pre, rest = text.split(START, 1)
        _, post = rest.split(END, 1)
        text = pre + block + post
    else:
        text = text.rstrip() + "\n\n" + block
    DATA_MD.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    mpath = EVAL_DIR / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {}

    for name, src in SOURCES.items():
        out = EVAL_DIR / f"{name}.csv"
        if out.exists() and not args.force:
            rec = manifest.get(name)
            if rec and _sha256(out) != rec["sha256"]:
                print(f"WARNING: {out.name} sha256 differs from manifest; delete to refetch.")
            else:
                print(f"{name}: present ({_rows(out):,} rows), not refetched.")
            continue
        print(f"{name}: downloading…")
        with httpx.Client(timeout=180.0, follow_redirects=True) as c:
            r = c.get(src["url"], params=src["params"])
            r.raise_for_status()
            out.write_bytes(r.content)
        manifest[name] = {"url": src["url"], "params": src["params"], "note": src["note"],
                          "fetched": date.today().isoformat(), "rows": _rows(out),
                          "sha256": _sha256(out)}
        print(f"{name}: {manifest[name]['rows']:,} rows, sha256 {manifest[name]['sha256'][:12]}…")

    mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _write_data_md(manifest)
    print("manifest + docs/DATA.md updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
