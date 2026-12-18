"""DQ-2: dataset edit operations. 10 tests (session budget): preview is read-only, each op's
data correctness, rename/drop consistency (metric+chart SQL rewrite, staleness, provider
payload exclusion, retrieval index), transaction rollback, cache invalidation, file-lock
handling, and reset.
"""
import json
import subprocess
import sys
from pathlib import Path

from conftest import default_project_id, upload_csv

from app import dataedit, embeddings
from app.db import get_sessionmaker
from app.models import Dataset

CSV = (
    "name,amount,qty\n"
    "Alice,10.5,5\n"
    "Alice,10.5,5\n"      # exact duplicate of row 1
    " Bob ,-2,3\n"
    "Carl,,2\n"
    "Dan,bad,1\n"
)


def _setup(client, with_metric=True):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "edit.csv", CSV).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "amount":
            cols.append({"name": "amount", "sql_type": "DOUBLE", "unit": "money",
                        "currency": "GBP", "description": ""})
        elif c["name"] == "qty":
            cols.append({"name": "qty", "sql_type": "BIGINT", "unit": "count",
                        "currency": None, "description": ""})
        else:
            cols.append({"name": "name", "sql_type": "VARCHAR", "unit": "none",
                        "currency": None, "description": ""})
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    mid = None
    if with_metric:
        mid = client.post(f"/api/datasets/{ds['id']}/metrics",
                          json={"name": "Total amount", "currency": "GBP",
                                "sql": "SELECT SUM(amount) AS t FROM data"}).json()["id"]
    ch = client.post("/api/charts", json={
        "dataset_id": ds["id"], "title": "c", "question": "q",
        "sql": "SELECT amount FROM data WHERE amount > 0", "chart_spec": {"type": "stat"},
        "matched_metric": None, "explanation": "", "currency": None,
        "prompt_version": "p", "workflow_version": "w"}).json()
    return ds["id"], mid, ch["id"]


def _content_version(did: int) -> str:
    with get_sessionmaker()() as s:
        return s.get(Dataset, did).content_version


def test_preview_makes_no_write(client):
    did, _mid, _cid = _setup(client)
    before = client.get(f"/api/datasets/{did}").json()["row_count"]
    pv = client.post(f"/api/datasets/{did}/edit/preview", json={"op": "trim", "column": "name"}).json()
    assert pv["rows_affected"] == 1 and pv["columns_affected"] == 1
    after = client.get(f"/api/datasets/{did}").json()["row_count"]
    assert after == before   # no write happened


def test_delete_duplicates_preserves_order_and_keeps_first(client):
    did, _mid, _cid = _setup(client)
    r = client.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"}).json()
    assert r["rows_affected"] == 1 and r["dataset"]["row_count"] == 4
    prev = client.get(f"/api/datasets/{did}/preview?limit=10").json()
    names = [row[0] for row in prev["rows"]]
    assert names == ["Alice", " Bob ", "Carl", "Dan"]   # original relative order, first kept


def test_trim_replace_fill_produce_correct_values(client):
    did, _mid, _cid = _setup(client)
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "trim", "column": "name"})
    client.post(f"/api/datasets/{did}/edit/apply",
               json={"op": "replace", "column": "name", "find": "Bob", "replace_to": "Bobby",
                     "case_sensitive": True})
    client.post(f"/api/datasets/{did}/edit/apply",
               json={"op": "fill", "column": "amount", "fill_value": "0"})
    prev = client.get(f"/api/datasets/{did}/preview?limit=10").json()
    by_name = {row[0]: row[1] for row in prev["rows"]}
    assert "Bobby" in by_name and by_name["Bobby"] == -2.0   # trimmed + renamed value kept
    assert by_name["Carl"] == 0.0                             # missing filled


def test_rename_rewrites_metric_and_chart_sql_and_blocked_rename_refuses(client):
    did, _mid, _cid = _setup(client)
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "rename", "column": "amount", "new_name": "amt"})
    met = client.get(f"/api/datasets/{did}/metrics").json()[0]
    ch = client.get(f"/api/charts?project_id={default_project_id(client)}").json()[0]
    opened = client.get(f"/api/charts/{ch['id']}").json()
    assert met["sql"] == "SELECT SUM(amt) AS t FROM data"
    assert opened["sql"] == "SELECT amt FROM data WHERE amt > 0"

    # renaming to a name that collides is refused up front; nothing changed
    before = _content_version(did)
    r = client.post(f"/api/datasets/{did}/edit/preview", json={"op": "rename", "column": "amt", "new_name": "qty"})
    assert r.status_code == 400
    assert _content_version(did) == before


def test_drop_marks_stale_and_excludes_from_provider_payload(client, monkeypatch):
    from app import llm
    did, _mid, _cid = _setup(client)
    captured = []
    monkeypatch.setattr(llm, "plan", lambda *a, **k: (captured.append(a), {
        "sql": "SELECT 1 FROM data", "clarification": None, "choices": None, "explanation": "x"})[1])
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "drop", "column": "amount"})
    met = client.get(f"/api/datasets/{did}/metrics").json()[0]
    ch = client.get(f"/api/charts?project_id={default_project_id(client)}").json()[0]
    assert met["stale"] is True and ch["stale"] is True

    client.post("/api/ask", json={"dataset_id": did, "question": "anything"})
    assert captured, "plan() was not called"
    columns_arg = captured[0][1]
    # the stale metric's SQL must never reach the payload the provider would see
    assert all("SUM(amount)" not in str(col) for col in columns_arg)


def test_retrieval_index_has_new_name_not_old_after_rename(client):
    did, _mid, _cid = _setup(client)
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "rename", "column": "amount", "new_name": "amt"})
    docs = json.loads((embeddings._index_dir(did) / "docs.json").read_text(encoding="utf-8"))
    text = json.dumps(docs)
    assert "amt" in text and "\"amount\"" not in text


def test_apply_rolls_back_on_failure(client, monkeypatch):
    did, _mid, _cid = _setup(client)
    before_cols = {c["name"] for c in client.get(f"/api/datasets/{did}").json()["columns"]}
    from app import profiling
    monkeypatch.setattr(profiling, "rebuild_typed_view",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = client.post(f"/api/datasets/{did}/edit/apply",
                    json={"op": "rename", "column": "amount", "new_name": "amt"})
    assert r.status_code == 400
    after_cols = {c["name"] for c in client.get(f"/api/datasets/{did}").json()["columns"]}
    assert after_cols == before_cols   # catalog AND physical table unchanged


def test_file_locked_returns_plain_message_no_stack(client):
    # Simulates a concurrent Ask worker / ML job: both mark the same dataset file "busy"
    # via app.datalock.mark_busy (see app/dataedit.py's module docstring for why DuckDB's
    # own cross-process file lock cannot be relied on here -- this sidecar marker is real
    # protection, wired into app.worker.run_sql, not merely a test fixture).
    did, _mid, _cid = _setup(client)
    with get_sessionmaker()() as s:
        path = s.get(Dataset, did).duckdb_path
    child = (f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
             "from app import datalock\nimport time\n"
             f"with datalock.mark_busy(r'{path}'):\n"
             "    print('locked', flush=True)\n    time.sleep(3)\n")
    proc = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True)
    proc.stdout.readline()   # wait for the child to actually hold the marker
    try:
        r = client.post(f"/api/datasets/{did}/edit/apply", json={"op": "trim", "column": "name"})
        assert r.status_code == 409
        assert r.json()["detail"] == dataedit.LOCK_MESSAGE
        assert "Traceback" not in r.text
    finally:
        proc.wait()


def test_cache_invalidated_after_edit_same_question_then_hit(client, monkeypatch):
    from test_cache_p3b import _ask, _counting_plan
    did, _mid, _cid = _setup(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting_plan(calls, sql="SELECT COUNT(*) AS n FROM data", explanation="x"))
    _ask(client, did, "how many rows")
    assert calls["llm"] == 1
    _ask(client, did, "how many rows")
    assert calls["llm"] == 1   # cache hit before any edit

    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"})
    _ask(client, did, "how many rows")
    assert calls["llm"] == 2   # content_version changed -> cache miss after the edit


def test_reset_restores_row_count_content_version_and_metric(client):
    did, _mid, _cid = _setup(client)
    cv0 = _content_version(did)
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"})
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "rename", "column": "amount", "new_name": "amt"})
    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "drop", "column": "amt"})
    r = client.post(f"/api/datasets/{did}/edit/reset").json()
    assert r["row_count"] == 5
    assert _content_version(did) == cv0
    assert {c["name"] for c in r["columns"]} == {"name", "amount", "qty"}
    met = client.get(f"/api/datasets/{did}/metrics").json()[0]
    assert met["sql"] == "SELECT SUM(amount) AS t FROM data" and met["stale"] is False
