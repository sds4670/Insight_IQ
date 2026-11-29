"""Privacy canary: a unique cell value must never reach a provider payload.

A column holds a unique canary string. A failing `CAST` (not `TRY_CAST`) on that cell
makes DuckDB raise a conversion error that *contains the cell value*. We prove:
  1. the child worker does carry the raw value (in `detail`) -- the leak vector is real;
  2. the parent `run_sql` returns only the generic `message`, not the value;
  3. neither the exec-repair payload nor the all-NULL-repair payload sent to the
     planner contains the canary (payload = SYSTEM_PROMPT + build_user_message, the
     exact text the provider would receive).
If the canary ever appeared in a captured payload this test would fail, and the audit
doc must not claim "no cell values leave".
"""
import pytest
from conftest import default_project_id, upload_csv

from app import llm, prompts, worker
from app.db import get_sessionmaker
from app.models import Dataset

CANARY = "ZZQCANARY7h3xLEAKvalue"
CSV = f"label,note\n{CANARY},first\nalso_text,second\n"


def _setup(client) -> tuple[int, str]:
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "canary.csv", CSV).json()
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": c["suggested_unit"],
             "currency": c["suggested_currency"], "description": ""} for c in ds["columns"]]
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    with get_sessionmaker()() as s:
        path = s.get(Dataset, ds["id"]).duckdb_path
    return ds["id"], path


def test_failing_cast_leaks_value_only_into_detail_not_message(client):
    """The leak vector is real in the child, and contained by the parent."""
    _did, path = _setup(client)
    res = worker.run_sql(path, "SELECT CAST(label AS BIGINT) AS v FROM data")
    assert res["error"] == "exec"
    assert CANARY in res["detail"]          # the raw DuckDB error does carry the cell value
    assert CANARY not in res["message"]     # but the parent returns only the generic message
    assert res["message"] == "The query could not run."


def _capturing_plan(captured, scripted):
    """Rebuild the exact payload the real plan() would send, record it, return a
    scripted result. scripted is a list of plan dicts, one per call."""
    calls = {"n": 0}

    def fake(question, columns, row_count, retrieved_docs, thread=None, clarification_choice=None):
        payload = prompts.SYSTEM_PROMPT + prompts.build_user_message(
            question, columns, row_count, retrieved_docs, thread, clarification_choice)
        captured.append(payload)
        p = scripted[min(calls["n"], len(scripted) - 1)]
        calls["n"] += 1
        return p
    return fake


def test_canary_absent_from_exec_repair_payload(client, monkeypatch):
    did, _ = _setup(client)
    captured: list[str] = []
    scripted = [
        {"sql": "SELECT CAST(label AS BIGINT) AS v FROM data", "clarification": None,
         "choices": None, "explanation": "x"},                       # fails -> triggers repair
        {"sql": None, "clarification": "Which column?", "choices": None, "explanation": "x"},
    ]
    monkeypatch.setattr(llm, "plan", _capturing_plan(captured, scripted))
    r = client.post("/api/ask", json={"dataset_id": did, "question": "sum of label"}).json()
    assert len(captured) >= 2, "repair path did not run a second plan call"
    for payload in captured:
        assert CANARY not in payload
    assert CANARY not in (r.get("sentence") or "")
    assert CANARY not in (r.get("clarification") or "")


def test_canary_absent_from_all_null_repair_payload(client, monkeypatch):
    did, _ = _setup(client)
    captured: list[str] = []
    scripted = [
        {"sql": "SELECT TRY_CAST(label AS BIGINT) AS v FROM data", "clarification": None,
         "choices": None, "explanation": "x"},                       # all-NULL -> one repair
        {"sql": None, "clarification": "Which column?", "choices": None, "explanation": "x"},
    ]
    monkeypatch.setattr(llm, "plan", _capturing_plan(captured, scripted))
    r = client.post("/api/ask", json={"dataset_id": did, "question": "sum of label"}).json()
    assert len(captured) >= 2, "all-NULL repair did not run a second plan call"
    for payload in captured:
        assert CANARY not in payload
    assert CANARY not in (r.get("sentence") or "")
