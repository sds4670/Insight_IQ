"""XLSX-1: .xlsx import with a sheet picker. Fixtures are built with openpyxl; a few use a
raw-XML swap to craft cells openpyxl can't write (a cached formula value, an error cell, a
merged range) and a forged ZIP header (declared size < actual decompressed size).
"""
import io
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest
from conftest import default_project_id
from openpyxl import Workbook

from app import xlsx
from app.settings import settings

CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _bytes(wb) -> bytes:
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _file(tmp_path, wb, name="t.xlsx") -> str:
    p = tmp_path / name
    p.write_bytes(_bytes(wb))
    return str(p)


def _swap_sheetdata(src: bytes, inner: str, merge_ref: str | None = None) -> bytes:
    """Replace sheet1's <sheetData> with `inner`, optionally adding one merged range."""
    with zipfile.ZipFile(io.BytesIO(src)) as z:
        items = {n: z.read(n) for n in z.namelist()}
    body = f"<sheetData>{inner}</sheetData>"
    if merge_ref:
        body += f'<mergeCells count="1"><mergeCell ref="{merge_ref}"/></mergeCells>'
    xmlb = items["xl/worksheets/sheet1.xml"].decode()
    xmlb = re.sub(r"<dimension[^>]*/>", "", xmlb)        # stale dim would clip read_only reads
    xmlb = re.sub(r"<sheetData.*?</sheetData>", body, xmlb, flags=re.DOTALL)
    items["xl/worksheets/sheet1.xml"] = xmlb.encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in items.items():
            z.writestr(n, d)
    return out.getvalue()


def _upload(client, pid, data, name="book.xlsx", sheet=None):
    form = {"project_id": pid}
    if sheet is not None:
        form["sheet"] = sheet
    return client.post("/api/datasets/upload", data=form, files={"file": (name, data, CT)})


def _uploads_dir() -> Path:
    return Path(settings.catalog_path).parent / "uploads"


def _duckdb_dir() -> Path:
    return Path(settings.catalog_path).parent / "duckdb"


# ---------- conversion rules ----------
def test_cell_text_rules(tmp_path):
    wb = Workbook(); ws = wb.active; ws.title = "S"
    ws.append(["i", "f1", "f2", "d", "dt", "b", "note"])
    ws.append([5, 2.5, 3.0, date(2021, 1, 2), datetime(2021, 1, 2, 9, 30, 0), True, "x"])
    ws.append([10, 0.1, 4.0, date(2021, 2, 3), datetime(2021, 2, 3, 0, 0, 0), False, None])
    out = str(tmp_path / "o.csv")
    xlsx.sheet_to_csv(_file(tmp_path, wb), "S", out)
    lines = Path(out).read_text(encoding="utf-8").splitlines()
    assert lines[0] == "i,f1,f2,d,dt,b,note"
    assert lines[1] == "5,2.5,3,2021-01-02,2021-01-02 09:30:00,TRUE,x"
    assert lines[2] == "10,0.1,4,2021-02-03,2021-02-03 00:00:00,FALSE,"


def test_datetime_all_midnight_becomes_date_only(tmp_path):
    wb = Workbook(); ws = wb.active; ws.title = "S"
    ws.append(["when"]); ws.append([datetime(2021, 1, 1)]); ws.append([datetime(2021, 2, 2)])
    out = str(tmp_path / "o.csv")
    s = xlsx.sheet_to_csv(_file(tmp_path, wb), "S", out)
    assert s["dateonly_columns"] == 1
    assert Path(out).read_text(encoding="utf-8").splitlines() == ["when", "2021-01-01", "2021-02-02"]


def test_formula_cached_vs_no_cache_error_and_merged(tmp_path):
    base = _bytes(Workbook())
    inner = ('<row r="1"><c r="A1" t="inlineStr"><is><t>a</t></is></c>'
             '<c r="B1" t="inlineStr"><is><t>b</t></is></c></row>'
             '<row r="2"><c r="A2"><f>1+1</f><v>2</v></c><c r="B2" t="e"><v>#DIV/0!</v></c></row>'
             '<row r="3"><c r="A3"><f>2+2</f><v/></c><c r="B3" t="n"><v>7</v></c></row>')
    p = tmp_path / "f.xlsx"
    p.write_bytes(_swap_sheetdata(base, inner, merge_ref="A2:B2"))
    out = str(tmp_path / "o.csv")
    s = xlsx.sheet_to_csv(str(p), "Sheet", out)
    assert s == {"rows": 2, "columns": 2, "error_cells": 1, "formula_no_cache": 1,
                 "merged_cells": 1, "renamed_headers": False, "dateonly_columns": 0,
                 "pass2_seconds": 0.0}
    assert Path(out).read_text(encoding="utf-8").splitlines() == ["a,b", "2,", ",7"]


def test_blank_leading_rows_and_empty_duplicate_headers(tmp_path):
    wb = Workbook(); ws = wb.active; ws.title = "S"
    ws.append([None, None]); ws.append([None, None])        # blank leading rows
    ws.append(["city", "", "city"])                          # empty + duplicate header names
    ws.append(["A", 1, "B"])
    out = str(tmp_path / "o.csv")
    s = xlsx.sheet_to_csv(_file(tmp_path, wb), "S", out)
    assert s["renamed_headers"] is True
    assert Path(out).read_text(encoding="utf-8").splitlines()[0] == "city,Column 2,city_2"


def test_visible_nonempty_sheets_excludes_hidden_and_empty(tmp_path):
    wb = Workbook(); ws = wb.active; ws.title = "Data"
    ws.append(["x"]); ws.append([1])
    wb.create_sheet("Empty")                                 # no cells
    h = wb.create_sheet("Secret"); h["A1"] = "s"; h.sheet_state = "hidden"
    wb.create_sheet("Two")["A1"] = "y"
    names = [s["name"] for s in xlsx.visible_nonempty_sheets(_file(tmp_path, wb))]
    assert names == ["Data", "Two"]


# ---------- rejections ----------
def test_reject_csv_renamed_xlsx(tmp_path):
    p = tmp_path / "x.xlsx"; p.write_bytes(b"a,b\n1,2\n")
    with pytest.raises(xlsx.XlsxError):
        xlsx.validate(str(p))


def test_reject_encrypted_ole2(tmp_path):
    p = tmp_path / "e.xlsx"; p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    with pytest.raises(xlsx.XlsxError):
        xlsx.validate(str(p))


def test_reject_declared_size_over_cap(tmp_path, monkeypatch):
    wb = Workbook(); wb.active["A1"] = "x"
    p = _file(tmp_path, wb)
    monkeypatch.setattr(xlsx, "DECLARED_CAP", 10)
    with pytest.raises(xlsx.XlsxError):
        xlsx.validate(p)


def test_reject_forged_header_actual_bytes(tmp_path, monkeypatch):
    # A member that decompresses to ~2 MB but whose header declares 1 byte uncompressed.
    big = b"\x00" * 2_000_000
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"<x/>")
        z.writestr("big.bin", big)
    forged = buf.getvalue().replace((2_000_000).to_bytes(4, "little"),
                                    (1).to_bytes(4, "little"))  # forge uncompressed-size fields
    p = tmp_path / "forged.xlsx"; p.write_bytes(forged)
    with zipfile.ZipFile(p) as z:                              # declared total is now tiny
        assert sum(i.file_size for i in z.infolist()) < 1000
    monkeypatch.setattr(xlsx, "READ_CAP", 100_000)
    with pytest.raises(xlsx.XlsxError):
        xlsx.validate(str(p))


def test_reject_too_many_columns(tmp_path):
    wb = Workbook(); ws = wb.active; ws.append([f"c{i}" for i in range(101)])
    ws.append(list(range(101)))
    with pytest.raises(xlsx.XlsxError):
        xlsx.sheet_to_csv(_file(tmp_path, wb), "Sheet", str(tmp_path / "o.csv"))


def test_produced_csv_over_cap_aborts(tmp_path, monkeypatch):
    wb = Workbook(); ws = wb.active; ws.append(["a"])
    for i in range(500):
        ws.append([f"value-{i}-xxxxxxxxxxxxxxxxxxxx"])
    monkeypatch.setattr(xlsx, "CSV_CAP", 200)
    with pytest.raises(xlsx.XlsxError):
        xlsx.sheet_to_csv(_file(tmp_path, wb), "Sheet", str(tmp_path / "o.csv"))


@pytest.mark.parametrize("name", ["x.xls", "x.xlsm", "x.xlsb"])
def test_endpoint_rejects_old_excel_extensions(client, name):
    pid = default_project_id(client)
    r = _upload(client, pid, b"anything", name=name)
    assert r.status_code == 400 and "xlsx" in r.json()["detail"].lower()


def test_endpoint_rejects_over_row_limit(client, monkeypatch):
    monkeypatch.setattr("app.api.MAX_ROWS", 2)
    wb = Workbook(); ws = wb.active; ws.append(["n"])
    for i in range(5):
        ws.append([i])
    r = _upload(client, default_project_id(client), _bytes(wb))
    assert r.status_code == 413


# ---------- sheet picker + ingest ----------
def _single(wb_vals):
    wb = Workbook(); ws = wb.active; ws.title = "Sheet1"
    for row in wb_vals:
        ws.append(row)
    return _bytes(wb)


def test_single_sheet_auto_ingests_with_name_and_summary(client):
    pid = default_project_id(client)
    data = _single([["city", "amount"], ["A", 2], ["B", 3]])
    r = _upload(client, pid, data, name="sales.xlsx")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "sales.xlsx - Sheet1"
    assert body["row_count"] == 2
    assert body["import_summary"].startswith("Imported: 2 rows, 2 columns")


def test_multi_sheet_requires_pick_then_ingests(client):
    pid = default_project_id(client)
    wb = Workbook(); a = wb.active; a.title = "Alpha"; a.append(["x"]); a.append([1])
    b = wb.create_sheet("Beta"); b.append(["y"]); b.append([2]); b.append([3])
    data = _bytes(wb)

    r = _upload(client, pid, data, name="two.xlsx")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["needs_sheet"] is True
    assert {s["name"] for s in detail["sheets"]} == {"Alpha", "Beta"}

    r2 = _upload(client, pid, data, name="two.xlsx", sheet="Beta")
    assert r2.status_code == 200
    assert r2.json()["name"] == "two.xlsx - Beta" and r2.json()["row_count"] == 2


# ---------- cleanup: nothing left behind ----------
def _counts(client, pid):
    return (len(list(_uploads_dir().glob("*"))), len(list(_duckdb_dir().glob("*"))),
            len(client.get(f"/api/datasets?project_id={pid}").json()))


def test_no_leftovers_after_sheet_list_rejection_or_abort(client, monkeypatch):
    pid = default_project_id(client)
    _upload(client, pid, _single([["a"], [1]]))          # create the data dirs
    base = _counts(client, pid)

    wb = Workbook(); a = wb.active; a.title = "A"; a.append(["x"]); a.append([1])
    wb.create_sheet("B").append(["y"])
    assert _upload(client, pid, _bytes(wb), name="m.xlsx").status_code == 409  # sheet list
    assert _upload(client, pid, b"a,b\n1,2\n", name="c.xlsx").status_code == 400  # rejection
    monkeypatch.setattr(xlsx, "CSV_CAP", 50)
    big = Workbook(); bs = big.active
    bs.append(["a"])
    for i in range(50):
        bs.append([f"row-{i}-padding-padding"])
    assert _upload(client, pid, _bytes(big), name="big.xlsx").status_code == 400  # mid-abort
    assert _counts(client, pid) == base                  # nothing added: files or datasets


# ---------- migration + cache ----------
def test_migration_v6_to_v7_adds_source_file_hash(tmp_path):
    import sqlite3
    from app import catalog
    db = str(tmp_path / "cat.db")
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE schema_version(version INTEGER PRIMARY KEY); INSERT INTO schema_version VALUES(6);"
        "CREATE TABLE datasets(id INTEGER PRIMARY KEY, name TEXT);"
        "INSERT INTO datasets(name) VALUES('keep');")
    con.commit(); con.close()
    catalog.migrate_catalog(db, 7)
    con = sqlite3.connect(db)
    assert con.execute("SELECT version FROM schema_version").fetchone()[0] == 7
    cols = {r[1] for r in con.execute("PRAGMA table_info(datasets)")}
    assert "source_file_hash" in cols
    assert con.execute("SELECT name FROM datasets").fetchone()[0] == "keep"
    con.close()


def test_row_cap_boundary_exactly_n_passes_n_plus_one_fails(tmp_path):
    def sheet(n):
        wb = Workbook(); ws = wb.active; ws.title = "S"; ws.append(["x"])
        for i in range(n):
            ws.append([i])
        return _file(tmp_path, wb, f"n{n}.xlsx")
    assert xlsx.sheet_to_csv(sheet(3), "S", str(tmp_path / "ok.csv"), max_rows=3)["rows"] == 3
    with pytest.raises(xlsx.XlsxError, match="more than 3 rows"):
        xlsx.sheet_to_csv(sheet(4), "S", str(tmp_path / "bad.csv"), max_rows=3)


def test_trailing_blank_rows_do_not_count_toward_cap(tmp_path):
    base = _bytes(Workbook())
    inner = ('<row r="1"><c r="A1" t="inlineStr"><is><t>x</t></is></c></row>'
             + "".join(f'<row r="{i}"><c r="A{i}" t="n"><v>{i}</v></c></row>' for i in (2, 3, 4))
             + '<row r="5"/><row r="6"><c r="A6"/></row>')          # 2 trailing blank rows
    p = tmp_path / "blanks.xlsx"; p.write_bytes(_swap_sheetdata(base, inner))
    s = xlsx.sheet_to_csv(str(p), "Sheet", str(tmp_path / "o.csv"), max_rows=3)
    assert s["rows"] == 3                                            # blanks excluded -> cap not hit


def test_endpoint_row_cap_message_and_no_leftover(client, monkeypatch):
    from app.settings import settings as _s
    monkeypatch.setattr(_s, "xlsx_max_rows", 2)
    pid = default_project_id(client)
    _upload(client, pid, _single([["a"], [1]]))                      # create the data dirs
    base = _counts(client, pid)
    wb = Workbook(); ws = wb.active; ws.title = "S"; ws.append(["a"])
    for i in range(5):
        ws.append([i])
    r = _upload(client, pid, _bytes(wb), name="big.xlsx")
    assert r.status_code == 400
    assert r.json()["detail"] == ("This sheet has more than 2 rows. Excel import supports up to "
                                  "2 rows; save it as CSV for larger files (up to 1,000,000).")
    assert _counts(client, pid) == base                              # nothing left behind


def _et_counts(path: str, sheet: str) -> tuple[int, int]:
    """Reference: the pre-XLSX-1b ElementTree logic (formula-without-cache, merged)."""
    import defusedxml.ElementTree as ET
    from app.xlsx import _sheet_target
    import zipfile as _zip
    with _zip.ZipFile(path) as z:
        target = _sheet_target(z, sheet)
        fnc = merged = 0
        with z.open(target) as fh:
            for _ev, el in ET.iterparse(fh, events=("end",)):
                tag = el.tag.rsplit("}", 1)[-1]
                if tag == "c":
                    has_f = cached = False
                    for k in el:
                        kt = k.tag.rsplit("}", 1)[-1]
                        if kt == "f":
                            has_f = True
                        elif kt == "v" and (k.text or "").strip():
                            cached = True
                    if has_f and not cached:
                        fnc += 1
                    el.clear()
                elif tag == "mergeCells":
                    merged = int(el.get("count", merged))
                    el.clear()
    return fnc, merged


def _replace_sheet1(base: bytes, worksheet_xml: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        items = {n: z.read(n) for n in z.namelist()}
    items["xl/worksheets/sheet1.xml"] = worksheet_xml.encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in items.items():
            z.writestr(n, d)
    return out.getvalue()


def test_scan_counts_matches_elementtree(tmp_path):
    base = _bytes(Workbook())
    # (a) existing-style: cached formula, error, no-cache formula, + a merged range.
    a = ('<row r="1"><c r="A1"><f>1+1</f><v>2</v></c><c r="B1" t="e"><v>#REF!</v></c></row>'
         '<row r="2"><c r="A2"><f>2+2</f><v/></c><c r="B2" t="n"><v>7</v></c></row>')
    # (b) <f> carrying attributes (shared/array), self-closing shared child, empty <v/>.
    b = ('<row r="1"><c r="A1"><f t="shared" ref="A1:A2" si="0">1+1</f><v>2</v></c>'
         '<c r="B1"><f ca="1">2+2</f></c></row>'
         '<row r="2"><c r="A2"><f t="shared" si="0"/><v>3</v></c>'
         '<c r="B2"><f>9/0</f><v/></c></row>')
    for inner, ref in [(a, "A2:B2"), (b, "A1:A2")]:
        p = tmp_path / "x.xlsx"
        p.write_bytes(_swap_sheetdata(base, inner, merge_ref=ref))
        assert xlsx._scan_counts(str(p), "Sheet") == _et_counts(str(p), "Sheet")

    # (c) mergeCells in a DIFFERENT position (before sheetData) and an <f> with attributes.
    ws = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<dimension ref="A1:B1"/>'
          '<mergeCells count="2"><mergeCell ref="A1:B1"/><mergeCell ref="C1:D1"/></mergeCells>'
          '<sheetData><row r="1"><c r="A1"><f aca="1">1+1</f></c></row></sheetData>'
          '</worksheet>')
    p = tmp_path / "c.xlsx"
    p.write_bytes(_replace_sheet1(base, ws))
    assert xlsx._scan_counts(str(p), "Sheet") == _et_counts(str(p), "Sheet") == (1, 2)


def test_cache_works_for_an_xlsx_dataset(client, monkeypatch):
    from test_cache_p3b import _ask, _counting_plan
    pid = default_project_id(client)
    ds = _upload(client, pid, _single([["city", "amount"], ["A", 2], ["B", 3]])).json()
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": c["suggested_unit"],
             "currency": c["suggested_currency"], "description": ""} for c in ds["columns"]]
    assert client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols}).status_code == 200
    calls = {}
    monkeypatch.setattr("app.llm.plan",
                        _counting_plan(calls, sql="SELECT COUNT(*) AS n FROM data", explanation="x"))
    _ask(client, ds["id"], "how many rows")
    r = _ask(client, ds["id"], "how many rows")
    assert calls["llm"] == 1 and r["cached"] is True
