"""XLSX-1: read a chosen .xlsx sheet into a UTF-8 CSV that feeds the existing CSV ingest
path unchanged. Read-only streaming, data_only=True -> cached cell values only, formulas
are never evaluated. defusedxml guards the XML parsing against entity/bomb attacks.

Cell -> text (deterministic): int / integral float -> "5" (never "5.0"); other floats ->
shortest round-trip repr; datetime -> ISO "YYYY-MM-DD HH:MM:SS" (date-only when every time
in the column is midnight, decided by a second pass); date -> "YYYY-MM-DD"; bool ->
"TRUE"/"FALSE"; empty -> missing; error cell (#DIV/0! ...) -> missing and counted.
"""
from __future__ import annotations

import csv
import re
import time
import zipfile
from datetime import date, datetime
from datetime import time as _time

import defusedxml.ElementTree as ET

DECLARED_CAP = 300 * 1024 * 1024    # sum of ZIP entry declared uncompressed sizes
READ_CAP = 300 * 1024 * 1024        # actual decompressed bytes (catches a forged header)
CSV_CAP = 60 * 1024 * 1024          # produced CSV text (matches the upload byte limit)
MAX_COLS = 100
_OLE2 = b"\xd0\xcf\x11\xe0"         # old .xls / encrypted .xlsx container magic
_ERRORS = {"#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!",
           "#SPILL!", "#CALC!", "#GETTING_DATA"}
# Regex counts over the raw sheet XML (XLSX-1b): far cheaper than an ElementTree pass.
# A formula start is "<f ", "<f>" or "<f/>"; it HAS a cached value only when an <f> is
# followed by a non-empty <v> (so "<v/>" or "<v></v>" count as no cache).
_F_RE = re.compile(rb"<f[ >/]")
_FV_RE = re.compile(rb"(?:</f>|<f[^>]*/>)\s*<v>\s*[^<\s]")
_MERGE_RE = re.compile(rb'<mergeCells count="(\d+)"')


class XlsxError(Exception):
    """Carries a plain, owner-facing message."""


def validate(path: str) -> None:
    """Reject anything that is not a safe, plain .xlsx zip, before parsing."""
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(_OLE2):
        raise XlsxError("This file looks password-protected or encrypted (or is an old .xls). "
                        "Please re-save it as an unprotected .xlsx.")
    if not zipfile.is_zipfile(path):
        raise XlsxError("This file is not a valid .xlsx workbook. If it is a CSV, upload it as .csv.")
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "xl/workbook.xml" not in names:
            raise XlsxError("This file is not a valid .xlsx workbook.")
        if "xl/vbaProject.bin" in names:
            raise XlsxError("This workbook contains macros (.xlsm). Please save it as a plain .xlsx.")
        if sum(i.file_size for i in z.infolist()) > DECLARED_CAP:
            raise XlsxError("This .xlsx declares more than the 300 MB uncompressed limit.")
    total = 0
    try:
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                with z.open(i) as fh:
                    while chunk := fh.read(1 << 20):
                        total += len(chunk)
                        if total > READ_CAP:
                            raise XlsxError("This .xlsx expands to more than the 300 MB limit "
                                            "and was not opened.")
    except zipfile.BadZipFile:
        raise XlsxError("This .xlsx is corrupt and could not be opened.")


def _sheet_target(z: zipfile.ZipFile, name: str) -> str | None:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rid = None
    for s in wb.iter():
        if s.tag.rsplit("}", 1)[-1] == "sheet" and s.get("name") == name:
            rid = next((v for k, v in s.attrib.items() if k.rsplit("}", 1)[-1] == "id"), None)
            break
    if rid is None:
        return None
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    for r in rels:
        if r.get("Id") == rid:
            tgt = r.get("Target")
            if not tgt:
                return None
            return tgt.lstrip("/") if tgt.startswith("/") else "xl/" + tgt
    return None


def visible_nonempty_sheets(path: str) -> list[dict]:
    """Visible sheets that contain at least one value, with best-effort rows x columns."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        out = []
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            nonempty = False
            for row in ws.iter_rows(values_only=True):
                if any(v is not None and v != "" for v in row):
                    nonempty = True
                    break
            if nonempty:
                out.append({"name": ws.title, "rows": int(ws.max_row or 0),
                            "cols": int(ws.max_column or 0)})
        return out
    finally:
        wb.close()


def _val_text(v) -> tuple[str, bool]:
    """(text, is_error) from a cell VALUE (values_only=True gives cached values; an error
    cell's value is its code string). Empty and error both yield ""; error is flagged."""
    if v is None:
        return "", False
    if isinstance(v, bool):
        return ("TRUE" if v else "FALSE"), False
    if isinstance(v, str):
        return ("", True) if v in _ERRORS else (v, False)
    if isinstance(v, int):
        return str(v), False
    if isinstance(v, float):
        return (str(int(v)) if v.is_integer() and abs(v) < 1e16 else repr(v)), False
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S"), False
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d"), False
    if isinstance(v, _time):
        return v.strftime("%H:%M:%S"), False
    return str(v), False


def _make_header(values) -> tuple[list[str], bool]:
    raw = [_val_text(v)[0] for v in values]
    while raw and raw[-1] == "":
        raw.pop()
    if len(raw) > MAX_COLS:
        raise XlsxError(f"This sheet has more than {MAX_COLS} columns. Please upload a smaller sheet.")
    names, renamed = [], False
    for i, nm in enumerate(raw):
        nm = nm.strip()
        if nm == "":
            nm, renamed = f"Column {i + 1}", True
        names.append(nm)
    seen: dict[str, int] = {}
    out: list[str] = []
    for nm in names:
        if nm in seen:
            seen[nm] += 1
            out.append(f"{nm}_{seen[nm]}")
            renamed = True
        else:
            seen[nm] = 1
            out.append(nm)
    return out, renamed


def _scan_counts(path: str, sheet_name: str) -> tuple[int, int]:
    """Formula cells with no cached value, and merged-cell ranges, by scanning the raw sheet
    XML with regexes (XLSX-1b: far cheaper than building an ElementTree). The decompressed
    bytes are capped here too, so a forged entry is caught before the regex runs."""
    with zipfile.ZipFile(path) as z:
        target = _sheet_target(z, sheet_name)
        if not target:
            return 0, 0
        total, chunks = 0, []
        with z.open(target) as fh:
            while chunk := fh.read(1 << 20):
                total += len(chunk)
                if total > READ_CAP:
                    raise XlsxError("This .xlsx expands to more than the 300 MB limit "
                                    "and was not opened.")
                chunks.append(chunk)
    data = b"".join(chunks)
    no_cache = len(_F_RE.findall(data)) - len(_FV_RE.findall(data))
    m = _MERGE_RE.search(data)
    return no_cache, (int(m.group(1)) if m else 0)


def sheet_to_csv(path: str, sheet_name: str, out_csv: str, max_rows: int = 200_000) -> dict:
    """Write the sheet to out_csv and return a summary. Raises XlsxError (and leaves no
    usable CSV) if the produced text would exceed the 60 MB cap, or if the non-blank data
    rows (after the header) exceed max_rows -- the check aborts early inside the loop, so an
    over-cap sheet is never read to the end."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    header: list[str] | None = None
    renamed = False
    ncols = 0
    nrows = error_cells = 0
    written = 0
    is_dt: list[bool] = []
    all_midnight: list[bool] = []
    try:
        ws = wb[sheet_name]
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            for values in ws.iter_rows(values_only=True):      # fast path: raw values, no Cell objects
                if header is None:
                    if not any(_val_text(v)[0] != "" for v in values):
                        continue                               # skip blank leading rows
                    header, renamed = _make_header(values)
                    ncols = len(header)
                    is_dt = [False] * ncols
                    all_midnight = [True] * ncols
                    w.writerow(header)
                    written += sum(len(h) for h in header) + ncols
                    continue
                if not any(v is not None and v != "" for v in values):
                    continue                                   # blank row: never written or counted
                out = []
                for i in range(ncols):
                    v = values[i] if i < len(values) else None
                    text, is_err = _val_text(v)
                    if is_err:
                        error_cells += 1
                    if isinstance(v, datetime) and not isinstance(v, bool):
                        is_dt[i] = True
                        if v.time() != _time(0, 0, 0):
                            all_midnight[i] = False
                    out.append(text)
                w.writerow(out)
                nrows += 1
                if nrows > max_rows:
                    raise XlsxError(
                        f"This sheet has more than {max_rows:,} rows. Excel import supports up "
                        f"to {max_rows:,} rows; save it as CSV for larger files (up to 1,000,000).")
                written += sum(len(x) for x in out) + ncols
                if written > CSV_CAP:
                    raise XlsxError("This sheet produces more than the 60 MB limit. "
                                    "Please upload a smaller sheet.")
    finally:
        wb.close()
    if header is None:
        raise XlsxError("This sheet is empty.")

    formula_no_cache, merged = _scan_counts(path, sheet_name)

    # Second pass: columns whose datetimes are ALL midnight become date-only (strip time).
    dateonly = [i for i in range(ncols) if is_dt[i] and all_midnight[i]]
    pass2_s = 0.0
    if dateonly:
        t0 = time.perf_counter()
        tmp = out_csv + ".2"
        with open(out_csv, newline="", encoding="utf-8") as fin, \
                open(tmp, "w", newline="", encoding="utf-8") as fout:
            r, wr = csv.reader(fin), csv.writer(fout)
            wr.writerow(next(r))
            for row in r:
                for i in dateonly:
                    if i < len(row) and len(row[i]) == 19 and row[i].endswith(" 00:00:00"):
                        row[i] = row[i][:10]
                wr.writerow(row)
        import os
        os.replace(tmp, out_csv)
        pass2_s = time.perf_counter() - t0

    return {"rows": nrows, "columns": ncols, "error_cells": error_cells,
            "formula_no_cache": formula_no_cache, "merged_cells": merged,
            "renamed_headers": renamed, "dateonly_columns": len(dateonly),
            "pass2_seconds": round(pass2_s, 3)}


def summary_line(s: dict) -> str:
    parts = [f"{s['rows']} rows", f"{s['columns']} columns",
             f"{s['error_cells']} error cells",
             f"{s['formula_no_cache']} formula cells without a cached value",
             f"{s['merged_cells']} merged cells"]
    if s.get("renamed_headers"):
        parts.append("some headers were renamed")
    return "Imported: " + ", ".join(parts) + "."
