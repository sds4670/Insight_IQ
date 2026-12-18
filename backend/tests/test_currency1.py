"""CURRENCY-1: the optional display-currency conversion. Every expected value below is
computed independently in this file (plain Python), never by the app's own fx/answer code.
fx.get_rate is monkeypatched everywhere -- the suite never reaches the real FX API."""
from app import fx
from test_metrics import NET_REVENUE, setup_dataset


def test_convert_scalar_uses_the_given_rate(monkeypatch):
    monkeypatch.setattr(fx, "get_rate", lambda base, target: 1.25)
    value, currency = fx.convert(-1.10, "GBP", "USD")
    assert abs(value - (-1.10 * 1.25)) < 1e-9
    assert currency == "USD"


def test_convert_is_a_no_op_without_both_currencies_or_when_equal():
    assert fx.convert(10, None, "USD") == (10, None)
    assert fx.convert(10, "GBP", None) == (10, "GBP")
    assert fx.convert(10, "GBP", "GBP") == (10, "GBP")


def test_convert_leaves_value_unchanged_when_the_rate_is_unavailable(monkeypatch):
    monkeypatch.setattr(fx, "get_rate", lambda base, target: None)
    assert fx.convert(10, "GBP", "USD") == (10, "GBP")


def test_convert_series_applies_one_rate_to_every_value(monkeypatch):
    monkeypatch.setattr(fx, "get_rate", lambda base, target: 2.0)
    values, currency = fx.convert_series([1.0, 2.5, -3.0], "GBP", "JPY")
    assert values == [2.0, 5.0, -6.0]
    assert currency == "JPY"


def test_set_currency_rejects_unsupported_code(client):
    pid = client.get("/api/projects").json()[0]["id"]
    r = client.put(f"/api/projects/{pid}/currency", json={"currency": "XYZ"})
    assert r.status_code == 400


def test_set_currency_then_clear_it(client):
    pid = client.get("/api/projects").json()[0]["id"]
    r = client.put(f"/api/projects/{pid}/currency", json={"currency": "USD"})
    assert r.status_code == 200 and r.json()["display_currency"] == "USD"
    assert any(p["display_currency"] == "USD" for p in client.get("/api/projects").json())

    r = client.put(f"/api/projects/{pid}/currency", json={"currency": None})
    assert r.status_code == 200 and r.json()["display_currency"] is None


def test_ask_converts_a_saved_metrics_money_answer_to_the_display_currency(client, monkeypatch):
    monkeypatch.setattr(fx, "get_rate", lambda base, target: 1.25)
    did = setup_dataset(client)
    pid = client.get(f"/api/datasets/{did}").json().get("project_id") or \
        next(p["id"] for p in client.get("/api/projects").json() if p["is_default"])

    client.post(f"/api/datasets/{did}/metrics",
                json={"name": "Net revenue", "sql": NET_REVENUE, "currency": "GBP"})

    before = client.post("/api/ask", json={"dataset_id": did, "question": "Net revenue"}).json()
    assert before["currency"] == "GBP"
    assert abs(before["chart"]["value"] - (-1.10)) < 1e-6

    client.put(f"/api/projects/{pid}/currency", json={"currency": "USD"})
    after = client.post("/api/ask", json={"dataset_id": did, "question": "Net revenue"}).json()
    assert after["currency"] == "USD"
    # -1.10 GBP independently converted at the mocked 1.25 rate = -1.375 USD.
    assert abs(after["chart"]["value"] - (-1.10 * 1.25)) < 1e-6
    assert "$" in after["sentence"]


def test_currency_parse_without_a_currency_word_never_calls_the_llm(client, monkeypatch):
    called = {"n": 0}
    monkeypatch.setattr("app.llm.parse_currency", lambda *a, **k: called.__setitem__("n", called["n"] + 1) or None)
    pid = client.get("/api/projects").json()[0]["id"]
    r = client.post(f"/api/projects/{pid}/currency/parse", json={"text": "total revenue by month"})
    assert r.json() == {"currency": None}
    assert called["n"] == 0


def test_currency_parse_with_no_llm_configured_is_a_safe_no_op(client):
    pid = client.get("/api/projects").json()[0]["id"]
    r = client.post(f"/api/projects/{pid}/currency/parse",
                    json={"text": "show this in dollars instead"})
    assert r.json() == {"currency": None}
