"""P4: saved charts, dashboard pin/unpin, and PDF export.

Reopen re-executes on CURRENT data (no stored rows): changing the data changes the number,
and a guard failure on reopen is refused. Charts are project-scoped. Pin order, the 20-item
cap, the data-changed flag, and that the PDF endpoint returns non-empty application/pdf
(and does not crash on hostile/long titles) are all covered here. The page-count and
value-equality assertions live in the dev pypdf script (scripts/dev/pdf_check.py), which is
outside the app's requirements.
"""
import duckdb
import sqlite3
import tempfile
from pathlib import Path

from conftest import default_project_id, upload_csv
from test_metrics import setup_dataset

from app.catalog import migrate_catalog
from app.charts import GUARD_REFUSED
from app.db import get_sessionmaker
from app.models import Chart


def _save(client, dataset_id, title, sql, question="q", spec=None):
    return client.post("/api/charts", json={
        "dataset_id": dataset_id, "title": title, "question": question, "sql": sql,
        "chart_spec": spec or {"type": "stat"}, "explanation": "excl cancellations"}).json()


# ---------- migration ----------
def test_migration_v5_to_v6_keeps_data():
    p = str(Path(tempfile.mkdtemp()) / "c.db")
    c = sqlite3.connect(p)
    c.executescript(
        "CREATE TABLE schema_version(version INTEGER PRIMARY KEY); INSERT INTO schema_version VALUES(5);"
        "CREATE TABLE datasets(id INTEGER PRIMARY KEY, content_version TEXT, row_count INTEGER,"
        " share_category_values BOOLEAN);"
        "INSERT INTO datasets(content_version, row_count) VALUES('x', 9);")
    c.commit(); c.close()
    migrate_catalog(p, 6)
    migrate_catalog(p, 6)  # idempotent
    c = sqlite3.connect(p)
    assert c.execute("SELECT version FROM schema_version").fetchone()[0] == 6
    assert c.execute("SELECT row_count FROM datasets").fetchone()[0] == 9
    c.close()


# ---------- save + reopen ----------
def test_save_then_reopen_reexecutes_on_current_data(client):
    ds = setup_dataset(client)
    ch = _save(client, ds, "Row count", "SELECT COUNT(*) AS n FROM data")
    r = client.get(f"/api/charts/{ch['id']}").json()
    assert "3" in r["sentence"] and "refused" not in r
    # change the DATA (append a row to raw) -> reopen must show the new number.
    from app.models import Dataset
    with get_sessionmaker()() as s:
        duck = s.get(Dataset, ds).duckdb_path
    con = duckdb.connect(duck)
    con.execute("INSERT INTO raw SELECT * FROM raw LIMIT 1")
    con.close()
    r2 = client.get(f"/api/charts/{ch['id']}").json()
    assert "4" in r2["sentence"]


def test_reopen_refused_when_guard_fails(client):
    ds = setup_dataset(client)
    ch = _save(client, ds, "ok", "SELECT COUNT(*) AS n FROM data")
    # Tamper the stored SQL to a forbidden statement (as if a guard rule tightened).
    with get_sessionmaker()() as s:
        s.get(Chart, ch["id"]).sql = "DROP TABLE data"
        s.commit()
    r = client.get(f"/api/charts/{ch['id']}").json()
    assert r.get("refused") == GUARD_REFUSED
    assert "sentence" not in r


# ---------- project isolation ----------
def test_charts_are_project_scoped(client):
    pa = default_project_id(client)
    pb = client.post("/api/projects", json={"name": "B"}).json()["id"]
    dsa = setup_dataset(client)
    cha = _save(client, dsa, "A chart", "SELECT COUNT(*) AS n FROM data")
    assert [c["id"] for c in client.get(f"/api/charts?project_id={pa}").json()] == [cha["id"]]
    assert client.get(f"/api/charts?project_id={pb}").json() == []
    # project B cannot pin project A's chart
    r = client.post("/api/dashboard/pin", json={"project_id": pb, "chart_id": cha["id"]})
    assert r.status_code == 400


# ---------- pin / unpin order + data-changed ----------
def test_pin_unpin_order_and_data_changed_flag(client):
    pid = default_project_id(client)
    ds = setup_dataset(client)
    c1 = _save(client, ds, "one", "SELECT COUNT(*) AS n FROM data")
    c2 = _save(client, ds, "two", "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)) AS q FROM data")
    client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": c1["id"]})
    client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": c2["id"]})
    items = client.get(f"/api/projects/{pid}/dashboard").json()["items"]
    assert [i["chart_id"] for i in items] == [c1["id"], c2["id"]]   # pin order
    client.post("/api/dashboard/unpin", json={"project_id": pid, "chart_id": c1["id"]})
    items = client.get(f"/api/projects/{pid}/dashboard").json()["items"]
    assert [i["chart_id"] for i in items] == [c2["id"]]
    # changing a mapping changes content_version -> reopen reports data_changed + both hashes
    r0 = client.get(f"/api/charts/{c2['id']}").json()
    assert r0["data_changed"] is False
    cur = client.get(f"/api/datasets/{ds}").json()["columns"]
    payload = [{"name": c["name"], "sql_type": ("DOUBLE" if c["name"] == "Quantity" else c["sql_type"]),
                "unit": c["unit"], "currency": c["currency"]} for c in cur]
    client.post(f"/api/datasets/{ds}/confirm", json={"columns": payload})
    r1 = client.get(f"/api/charts/{c2['id']}").json()
    assert r1["data_changed"] is True
    assert r1["saved_hash"] != r1["current_hash"]


def test_pin_cap_at_20(client):
    pid = default_project_id(client)
    ds = setup_dataset(client)
    ids = [_save(client, ds, f"c{i}", "SELECT COUNT(*) AS n FROM data")["id"] for i in range(21)]
    for cid in ids[:20]:
        assert client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": cid}).status_code == 200
    r = client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": ids[20]})
    assert r.status_code == 400 and "20" in r.json()["detail"]


# ---------- PDF ----------
def test_dashboard_and_chart_pdf_bytes(client):
    pid = default_project_id(client)
    ds = setup_dataset(client)
    ch = _save(client, ds, "Row count", "SELECT COUNT(*) AS n FROM data")
    client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": ch["id"]})
    dr = client.get(f"/api/projects/{pid}/dashboard/pdf")
    assert dr.status_code == 200
    assert dr.headers["content-type"] == "application/pdf"
    assert 'filename="dashboard.pdf"' in dr.headers["content-disposition"]
    assert dr.content[:4] == b"%PDF" and len(dr.content) > 1000
    cr = client.get(f"/api/charts/{ch['id']}/pdf")
    assert 'filename="chart.pdf"' in cr.headers["content-disposition"]
    assert cr.content[:4] == b"%PDF"


def test_pdf_does_not_crash_on_hostile_or_long_title(client):
    pid = default_project_id(client)
    ds = setup_dataset(client)
    _save(client, ds, "<b>x</b> & <script>alert(1)</script>", "SELECT COUNT(*) AS n FROM data")
    _save(client, ds, "L" * 600, "SELECT COUNT(*) AS n FROM data")
    for c in client.get(f"/api/charts?project_id={pid}").json():
        client.post("/api/dashboard/pin", json={"project_id": pid, "chart_id": c["id"]})
    r = client.get(f"/api/projects/{pid}/dashboard/pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_empty_dashboard_pdf_refused(client):
    pid = default_project_id(client)
    assert client.get(f"/api/projects/{pid}/dashboard/pdf").status_code == 400
