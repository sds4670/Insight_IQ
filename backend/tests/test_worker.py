import duckdb
import pytest

from app import worker


@pytest.fixture()
def db(tmp_path):
    p = str(tmp_path / "t.duckdb")
    con = duckdb.connect(p)
    con.execute("CREATE TABLE data AS SELECT * FROM range(5) t(x)")
    con.close()
    return p


def test_normal_result(db):
    r = worker.run_sql(db, "SELECT COUNT(*) AS n FROM data")
    assert r["ok"]["columns"] == ["n"] and r["ok"]["rows"] == [[5]]


def test_write_attempt_fails(db):
    r = worker.run_sql(db, "CREATE TABLE y AS SELECT 1")
    assert "ok" not in r and r["error"] == "exec"


def test_over_cap_rows_refused(db):
    r = worker.run_sql(db, "SELECT * FROM range(2000) t(x)")
    assert r["error"] == "too_many_rows" and "narrower" in r["message"]


def test_timeout_kills_child(db):
    r = worker.run_sql(db, "SELECT count(*) FROM range(100000000000)", timeout_s=3)
    assert r["error"] == "timeout" and "too long" in r["message"]
