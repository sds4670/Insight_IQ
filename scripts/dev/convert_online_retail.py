"""THROWAWAY dev-only converter: UCI "Online Retail.xlsx" -> data/online_retail.csv.

One-off, owner-authorised. Uses openpyxl (NOT a backend dependency). Not imported
by the app. Conversion choices (also recorded in docs/DATA.md):
  - Output UTF-8, header row, all columns as text.
  - InvoiceDate -> ISO "YYYY-MM-DD HH:MM:SS".
  - CustomerID -> integer text, no ".0"; empty string when missing.
  - InvoiceNo, StockCode kept as strings (cancellations start with "C").
  - Quantity -> integer text; UnitPrice -> shortest round-tripping numeric text.

Usage:  python convert_online_retail.py <src.xlsx> <dst.csv>
"""
import csv
import sys
from datetime import datetime

from openpyxl import load_workbook

HEADER = ["InvoiceNo", "StockCode", "Description", "Quantity",
          "InvoiceDate", "UnitPrice", "CustomerID", "Country"]


def as_str(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def as_num(v):  # Quantity, UnitPrice
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else repr(float(v))
    return str(v)


def as_customer(v):
    if v is None or v == "":
        return ""
    if isinstance(v, str):
        v = v.strip()
        return "" if v == "" else str(int(float(v)))
    return str(int(round(float(v))))


def as_date(v):
    if v is None or v == "":
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v)


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    wb = load_workbook(src, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    head = [str(h).strip() if h is not None else "" for h in next(rows_iter)]
    if head != HEADER:
        raise SystemExit(f"Header mismatch.\n expected {HEADER}\n got      {head}")
    n = 0
    with open(dst, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for r in rows_iter:
            if r is None or all(c is None for c in r):
                continue
            inv, stock, desc, qty, date, price, cust, country = r
            w.writerow([
                as_str(inv), as_str(stock), as_str(desc), as_num(qty),
                as_date(date), as_num(price), as_customer(cust), as_str(country),
            ])
            n += 1
    wb.close()
    print(f"wrote {n} data rows to {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
