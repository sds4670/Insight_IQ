"""P8-lite: EVAL_MODE flag. When off, the eval-only /api/ask fields are ignored and
behaviour is unchanged. When on, a request can turn retrieval off and bypass the cache,
and the response carries eval fields (repairs, result)."""
from app import embeddings
from app.settings import settings
from test_metrics import NET_REVENUE, setup_dataset


def _plan(**kw):
    base = {"sql": None, "clarification": None, "choices": None, "explanation": ""}
    base.update(kw)
    return base


def _counting(calls, **kw):
    def fake(*a, **k):
        calls["n"] = calls.get("n", 0) + 1
        return _plan(**kw)
    return fake


def _ask(client, did, q, **extra):
    return client.post("/api/ask", json={"dataset_id": did, "question": q, **extra}).json()


def test_eval_flags_ignored_when_eval_mode_off(client, monkeypatch):
    did = setup_dataset(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting(calls, sql=NET_REVENUE, explanation="x"))
    r1 = _ask(client, did, "total revenue", use_cache=False, retrieval=False)
    _ask(client, did, "total revenue", use_cache=False, retrieval=False)
    assert calls["n"] == 1                      # cache NOT bypassed (flag ignored) -> 2nd is a hit
    assert "repairs" not in r1 and "result" not in r1   # no eval fields when off


def test_eval_mode_bypasses_cache_and_adds_eval_fields(client, monkeypatch):
    monkeypatch.setattr(settings, "eval_mode", True)
    did = setup_dataset(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting(calls, sql=NET_REVENUE, explanation="x"))
    _ask(client, did, "total revenue", use_cache=False)
    r2 = _ask(client, did, "total revenue", use_cache=False)
    assert calls["n"] == 2                      # cache bypassed -> 2nd calls the provider again
    assert "repairs" in r2 and "result" in r2   # eval fields present
    assert r2["result"]["rows"][0][0] is not None


def test_eval_retrieval_off_skips_retrieval_only(client, monkeypatch):
    monkeypatch.setattr(settings, "eval_mode", True)
    did = setup_dataset(client)
    rcalls = {"n": 0}
    real = embeddings.retrieve
    monkeypatch.setattr(embeddings, "retrieve",
                        lambda *a, **k: (rcalls.__setitem__("n", rcalls["n"] + 1), real(*a, **k))[1])
    captured = {}

    def cap(question, columns, row_count, retrieved_docs, thread=None, clarification_choice=None):
        captured["docs"] = retrieved_docs
        captured["cols"] = columns
        return _plan(sql=NET_REVENUE, explanation="x")

    monkeypatch.setattr("app.llm.plan", cap)
    _ask(client, did, "total revenue", retrieval=False, use_cache=False)
    assert rcalls["n"] == 0 and captured["docs"] == []     # retrieval step skipped, no docs
    assert len(captured["cols"]) > 0                        # full column list still sent

    _ask(client, did, "total revenue", retrieval=True, use_cache=False)
    assert rcalls["n"] == 1                                 # retrieval on -> retrieve called


def test_exact_saved_metric_still_applies_with_retrieval_off(client, monkeypatch):
    monkeypatch.setattr(settings, "eval_mode", True)
    did = setup_dataset(client)
    client.post(f"/api/datasets/{did}/metrics",
                json={"name": "Net revenue", "sql": NET_REVENUE, "currency": "GBP"})
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting(calls, sql="SELECT 1 FROM data"))
    r = _ask(client, did, "Net revenue", retrieval=False, use_cache=False)
    assert r["sql"] == NET_REVENUE and calls.get("n", 0) == 0  # metric rule holds, no provider call
