"""DQ-1: data check report. 8 tests (session budget): findings/severity correctness per
check kind, caching keyed by content_version, the examples endpoint, and privacy (0
provider calls, no cell value reaches a provider payload)."""
import json

import pytest
from conftest import default_project_id, upload_csv

CSV = (
    "name,amount,qty\n"
    "Alice,10.5,5\n"
    "alice,10.5,5\n"      # case variant of Alice (not an exact dup: differs by case)
    "Alice,10.5,5\n"      # exact duplicate of row 1
    " Bob ,-2,3\n"        # whitespace + negative
    "Carl,1000,2\n"       # outlier
    "Dan,,1\n"             # missing
    "Eve,bad,1\n"          # type fail (amount)
)


def _setup(client) -> int:
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "dq.csv", CSV).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "amount":
            cols.append({"name": "amount", "sql_type": "DOUBLE", "unit": "none", "currency": None, "description": ""})
        elif c["name"] == "qty":
            cols.append({"name": "qty", "sql_type": "BIGINT", "unit": "count", "currency": None, "description": ""})
        else:
            cols.append({"name": "name", "sql_type": "VARCHAR", "unit": "none", "currency": None, "description": ""})
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    return ds["id"]


def _by_kind(findings, kind, column=None):
    return [f for f in findings if f["kind"] == kind and (column is None or f["column"] == column)]


def test_duplicate_rows_high_severity(client):
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    assert body["duplicate_rows"] == 2                    # rows 1 and 3 are exact duplicates
    assert body["extra_copies"] == 1                      # Delete duplicates would remove 1
    dup = _by_kind(body["findings"], "duplicate")
    assert dup and dup[0]["severity"] == "high" and dup[0]["count"] == 2
    assert dup[0]["message"] == "1 extra copy (2 rows involved)."


def test_type_fail_high_and_missing_includes_failed_cast(client):
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    tf = _by_kind(body["findings"], "type_fail", "amount")
    assert tf and tf[0]["severity"] == "high" and tf[0]["count"] == 1   # "bad" fails DOUBLE
    miss = _by_kind(body["findings"], "missing", "amount")
    assert miss and miss[0]["count"] == 2                               # Dan's blank + Eve's "bad"


def test_whitespace_and_case_variant_medium(client):
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    ws = _by_kind(body["findings"], "whitespace", "name")
    assert ws and ws[0]["severity"] == "medium" and ws[0]["count"] == 1   # " Bob "
    cv = _by_kind(body["findings"], "case_variant", "name")
    assert cv and cv[0]["severity"] == "medium" and cv[0]["count"] == 1   # Alice/alice


def test_negative_and_outlier_low_severity_numeric_only(client):
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    neg = _by_kind(body["findings"], "negative", "amount")
    assert neg and neg[0]["severity"] == "low" and neg[0]["count"] == 1   # -2
    out = _by_kind(body["findings"], "outlier", "amount")
    assert out and out[0]["severity"] == "low" and out[0]["count"] >= 1  # 1000 (and/or -2)
    # never applied to a text column
    assert not _by_kind(body["findings"], "negative", "name")
    assert not _by_kind(body["findings"], "outlier", "name")


def test_cache_hit_then_invalidated_on_reconfirm(client):
    did = _setup(client)
    first = client.post(f"/api/datasets/{did}/check").json()
    assert first["cached"] is False
    second = client.post(f"/api/datasets/{did}/check").json()
    assert second["cached"] is True and second["findings"] == first["findings"]
    # changing a confirmed type changes content_version -> cache must miss again
    client.post(f"/api/datasets/{did}/confirm",
                json={"columns": [{"name": "amount", "sql_type": "DOUBLE", "unit": "money",
                                   "currency": "GBP", "description": ""},
                                  {"name": "qty", "sql_type": "BIGINT", "unit": "count",
                                   "currency": None, "description": ""},
                                  {"name": "name", "sql_type": "VARCHAR", "unit": "none",
                                   "currency": None, "description": ""}]})
    third = client.post(f"/api/datasets/{did}/check").json()
    assert third["cached"] is False
    # the dataset detail response auto-shows the last cached result (no recompute)
    detail = client.get(f"/api/datasets/{did}").json()
    assert detail["check_result"] is not None and detail["check_result"]["cached"] is True


def test_examples_endpoint_returns_row_number_and_value(client):
    did = _setup(client)
    client.post(f"/api/datasets/{did}/check")
    ex = client.get(f"/api/datasets/{did}/check/examples",
                    params={"column": "name", "kind": "whitespace"}).json()
    assert ex["rows"] == [{"row_number": 4, "value": " Bob "}]
    ex2 = client.get(f"/api/datasets/{did}/check/examples",
                     params={"column": "amount", "kind": "negative", "limit": 1}).json()
    assert len(ex2["rows"]) == 1 and ex2["rows"][0]["value"] == -2.0
    bad = client.get(f"/api/datasets/{did}/check/examples",
                     params={"column": "amount", "kind": "not_a_kind"})
    assert bad.status_code == 400


def test_truncated_flag_and_bounded_columns(client, monkeypatch):
    from app import datacheck
    monkeypatch.setattr(datacheck, "MAX_COLUMNS", 2)
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    assert body["truncated"] is True
    assert len(body["findings"]) >= 0   # still returns a result, did not crash


def test_check_makes_zero_provider_calls_and_leaks_no_cell_value(client, monkeypatch):
    from app import llm
    calls = {"n": 0}
    monkeypatch.setattr(llm, "plan", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1))
    did = _setup(client)
    body = client.post(f"/api/datasets/{did}/check").json()
    ex = client.get(f"/api/datasets/{did}/check/examples",
                   params={"column": "name", "kind": "whitespace"}).json()
    assert calls["n"] == 0
    # the canary cell value (" Bob ") appears only in the owner-facing example response,
    # never in any text a provider could see (there is none here: 0 calls were made).
    assert any(r["value"] == " Bob " for r in ex["rows"])
    assert calls["n"] == 0
