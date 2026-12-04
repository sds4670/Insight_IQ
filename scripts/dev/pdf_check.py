#!/usr/bin/env python
"""Dev-only PDF check (uses pypdf, which is NOT in backend/requirements.txt).

Reads a generated PDF and asserts, independently of the app:
  - page count == 2 * N  (one summary + one calculation page per pinned item)
  - every --expect substring appears in the extracted text (e.g. independent pandas
    numbers, the top country, the literal SQL, a hostile title rendered literally)
  - no --forbid substring appears (e.g. a currency symbol on an unprovable number)

Usage:
  python scripts/dev/pdf_check.py --pdf out.pdf --items 3 \
      --expect "9,747,747.93" --expect "25,900" --expect "United Kingdom" --expect "SELECT" \
      --forbid "$25,900" --forbid "£25,900"
"""
import argparse
import sys

from pypdf import PdfReader


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--items", type=int, required=True)
    ap.add_argument("--expect", action="append", default=[])
    ap.add_argument("--forbid", action="append", default=[])
    args = ap.parse_args()

    reader = PdfReader(args.pdf)
    pages = len(reader.pages)
    text = "\n".join((p.extract_text() or "") for p in reader.pages)

    problems = []
    if pages != 2 * args.items:
        problems.append(f"page count {pages} != 2*{args.items}")
    if "SELECT" not in text:
        problems.append("no SQL (SELECT) text found")
    for e in args.expect:
        if e not in text:
            problems.append(f"missing expected substring: {e!r}")
    for f in args.forbid:
        if f in text:
            problems.append(f"forbidden substring present: {f!r}")

    print(f"pages={pages} (expect {2*args.items}) | expect_ok="
          f"{all(e in text for e in args.expect)} | forbid_ok="
          f"{all(f not in text for f in args.forbid)}")
    if problems:
        print("FAIL:")
        for p in problems:
            print("  -", p)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
