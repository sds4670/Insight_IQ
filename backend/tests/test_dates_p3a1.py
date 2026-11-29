"""P3a.1: date-format detection, typed TIMESTAMP view, confirm, and migration."""
import sqlite3
import tempfile
from pathlib import Path

import duckdb

from app import profiling as P
from app.catalog import migrate_catalog
from conftest import default_project_id, upload_csv


def _detect(values, col="d"):
    con = duckdb.connect()
    cells = ", ".join("(NULL)" if v is None else f"('{v}')" for v in values)
    con.execute(f"CREATE TABLE raw AS SELECT * FROM (VALUES {cells}) t({col})")
    nm = con.execute(f'SELECT count(*) FROM raw WHERE "{col}" IS NOT NULL').fetchone()[0]
    out = P.detect_date_format(con, col, nm)
    con.close()
    return out


def test_detect_iso():
    assert _detect(["2010-12-01 08:26:00", "2011-06-15 00:00:00", "2011-01-02"]) == "iso_datetime"


def test_detect_dmy():  # at least one day > 12 -> only d/m/Y parses
    assert _detect(["13/02/2011", "25/12/2010", "01/06/2011"]) == "dmy"


def test_detect_mdy():  # at least one first-token > 12 -> only m/d/Y parses
    assert _detect(["12/31/2010", "06/21/2011", "02/13/2011"]) == "mdy"


def test_detect_ambiguous():  # all tokens <= 12 -> both readings valid
    assert _detect(["01/02/2011", "03/04/2011", "05/06/2011"]) == "ambiguous"


def test_detect_mixed_not_a_date():  # one dmy-only + one mdy-only -> neither family 100%
    assert _detect(["13/02/2011", "02/13/2011"]) is None


def test_detect_iso_t_separator_and_fractional_seconds():
    assert _detect(["2023-01-01T00:00:00.000", "2023-06-15T12:30:00.000"]) == "iso_datetime"
    assert _detect(["2023-01-01 08:26:00.5", "2023-02-01 09:00:00.123456789"]) == "iso_datetime"


def test_detect_iso_date_only():
    assert _detect(["2011-01-02", "2011-12-31"]) == "iso_datetime"


def test_detect_iso_timezone_offsets_and_z_rejected():
    assert _detect(["2023-01-01T00:00:00+05:00", "2023-01-02T00:00:00+05:00"]) is None
    assert _detect(["2023-01-01T00:00:00Z", "2023-01-02T00:00:00Z"]) is None


def test_detect_invalid_iso_date_rejected():
    assert _detect(["2023-13-40T00:00:00.000", "2023-01-01T00:00:00.000"]) is None


def test_detect_non_date():
    assert _detect(["hello", "world", "2011-13-40"]) is None


def test_typed_view_timestamp_and_failed_count(tmp_path):
    ddb = str(tmp_path / "t.duckdb")
    con = duckdb.connect(ddb)
    con.execute("CREATE TABLE raw AS SELECT * FROM (VALUES "
                "('2010-12-01 08:26:00','a'),('bad-date','b')) t(d, s)")
    con.close()
    P.rebuild_typed_view(ddb, [
        {"name": "d", "sql_type": "TIMESTAMP", "confirmed": True, "date_format": "iso_datetime"},
        {"name": "s", "sql_type": "VARCHAR", "confirmed": True, "date_format": None},
    ])
    con = duckdb.connect(ddb, read_only=True)
    types = {r[0]: r[1].upper() for r in con.execute("DESCRIBE data").fetchall()}
    rows = con.execute("SELECT d FROM data ORDER BY s").fetchall()
    con.close()
    assert types["d"].startswith("TIMESTAMP")
    assert types["s"].startswith("VARCHAR")
    assert rows[0][0] is not None and rows[1][0] is None  # bad date -> NULL
    assert P.recompute_failed(ddb, "d", "TIMESTAMP", "iso_datetime") == 1


def test_unconfirmed_date_like_stays_varchar(tmp_path):
    ddb = str(tmp_path / "u.duckdb")
    con = duckdb.connect(ddb)
    con.execute("CREATE TABLE raw AS SELECT * FROM (VALUES "
                "('2010-12-01 08:26:00'),('2011-06-15 00:00:00')) t(d)")
    con.close()
    # Not confirmed -> the typed view keeps the raw VARCHAR column.
    P.rebuild_typed_view(ddb, [{"name": "d", "sql_type": "VARCHAR",
                                "confirmed": False, "date_format": None}])
    con = duckdb.connect(ddb, read_only=True)
    t = {r[0]: r[1].upper() for r in con.execute("DESCRIBE data").fetchall()}["d"]
    con.close()
    assert t.startswith("VARCHAR")


def test_migration_v1_to_v2_preserves_data():
    p = str(Path(tempfile.mkdtemp()) / "cat.db")
    c = sqlite3.connect(p)
    c.executescript(
        "CREATE TABLE schema_version(version INTEGER PRIMARY KEY);"
        "INSERT INTO schema_version VALUES(1);"
        "CREATE TABLE columns(id INTEGER PRIMARY KEY, name TEXT, sql_type TEXT, confirmed BOOLEAN);"
        "INSERT INTO columns(name, sql_type, confirmed) VALUES('InvoiceDate','VARCHAR',0);"
    )
    c.commit()
    c.close()
    migrate_catalog(p, 2)
    migrate_catalog(p, 2)  # idempotent
    c = sqlite3.connect(p)
    ver = c.execute("SELECT version FROM schema_version").fetchone()[0]
    cols = {r[1] for r in c.execute("PRAGMA table_info(columns)")}
    row = c.execute("SELECT name, detected_date_format, date_format FROM columns").fetchone()
    c.close()
    assert ver == 2
    assert {"detected_date_format", "date_format"} <= cols
    assert row == ("InvoiceDate", None, None)  # existing row kept, new cols NULL


ISO_CSV = "d\n2010-12-01 08:26:00\n2011-06-15 00:00:00\n"
AMBIG_CSV = "d\n01/02/2011\n03/04/2011\n"


def test_confirm_iso_defaults_format_and_casts_timestamp(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "iso.csv", ISO_CSV).json()
    did = ds["id"]
    assert ds["columns"][0]["detected_date_format"] == "iso_datetime"
    # No date_format supplied -> defaults to the detected iso_datetime.
    r = client.post(f"/api/datasets/{did}/confirm",
                    json={"columns": [{"name": "d", "sql_type": "TIMESTAMP"}]})
    assert r.status_code == 200
    col = r.json()["columns"][0]
    assert col["sql_type"] == "TIMESTAMP" and col["date_format"] == "iso_datetime"


def test_confirm_ambiguous_requires_owner_pick(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "amb.csv", AMBIG_CSV).json()
    did = ds["id"]
    assert ds["columns"][0]["detected_date_format"] == "ambiguous"
    # Confirm as date WITHOUT a pick -> rejected, nothing applied.
    bad = client.post(f"/api/datasets/{did}/confirm",
                      json={"columns": [{"name": "d", "sql_type": "TIMESTAMP"}]})
    assert bad.status_code == 400
    assert client.get(f"/api/datasets/{did}").json()["columns"][0]["confirmed"] is False
    # With an explicit pick -> accepted.
    ok = client.post(f"/api/datasets/{did}/confirm",
                     json={"columns": [{"name": "d", "sql_type": "TIMESTAMP", "date_format": "dmy"}]})
    assert ok.status_code == 200
    assert ok.json()["columns"][0]["date_format"] == "dmy"
