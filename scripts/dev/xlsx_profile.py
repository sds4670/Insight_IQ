"""XLSX-1b profiler (dev-only). Builds a ~50k-row slice of online_retail as .xlsx and times
each import phase, with cProfile on the conversion to see whether openpyxl itself dominates.
Run from repo root:  backend/.venv/Scripts/python.exe scripts/dev/xlsx_profile.py
"""
from __future__ import annotations

import cProfile
import csv
import io
import os
import pstats
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import profiling, xlsx  # noqa: E402

CSV = ROOT / "data/online_retail.csv"
N = 50_000
SLICE = Path(tempfile.gettempdir()) / f"online_retail_{N}.xlsx"
FACTOR = 541_909 / N


def build() -> None:
    if SLICE.exists():
        return
    from openpyxl import Workbook
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Online Retail")
    with open(CSV, newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        ws.append(next(r))
        for i, row in enumerate(r):
            if i >= N:
                break
            ws.append([row[0], row[1], row[2], int(row[3]) if row[3] else None,
                       datetime.strptime(row[4], "%Y-%m-%d %H:%M:%S") if row[4] else None,
                       float(row[5]) if row[5] else None,
                       int(row[6]) if row[6] else None, row[7]])
    wb.save(SLICE)


def _t(label, fn):
    t0 = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t0
    print(f"  {label:28s} {dt:7.2f}s   ~{dt * FACTOR:7.1f}s @541k")
    return out, dt


def main() -> int:
    build()
    p = str(SLICE)
    out_csv = str(Path(tempfile.gettempdir()) / "slice.csv")
    duck = str(Path(tempfile.gettempdir()) / "slice.duckdb")
    Path(duck).unlink(missing_ok=True)
    print(f"Profiling a {N:,}-row slice (x{FACTOR:.1f} -> 541,909):")

    _t("validate", lambda: xlsx.validate(p))
    _t("visible_nonempty_sheets", lambda: xlsx.visible_nonempty_sheets(p))

    pr = cProfile.Profile()
    t0 = time.perf_counter()
    pr.enable()
    summary = xlsx.sheet_to_csv(p, "Online Retail", out_csv)
    pr.disable()
    conv = time.perf_counter() - t0
    print(f"  {'sheet_to_csv (total)':28s} {conv:7.2f}s   ~{conv * FACTOR:7.1f}s @541k")
    print(f"      summary: {summary}")

    _t("ensure_utf8+count_rows", lambda: profiling.count_rows(profiling.ensure_utf8(out_csv)[0]))
    _t("profile (ingest->duckdb)", lambda: profiling.profile(out_csv, duck))

    print("\n  top cumulative inside sheet_to_csv:")
    st = pstats.Stats(pr).sort_stats("cumulative")
    st.print_stats(12)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
