"""EXT-1: forecast + anomaly. Unit tests on the sklearn-free prep (app.timeseries) and the
model math (app.forecast), plus endpoint + canary (0 provider) tests.
"""
import numpy as np
import pytest
from conftest import default_project_id, upload_csv

from app import forecast as fc, timeseries as ts


# ---------- prep (app.timeseries) ----------
def test_build_sql_passes_the_guard():
    from app.sql_validator import is_valid
    for agg in ("sum", "mean", "count"):
        ok, _ = is_valid(ts.build_sql("InvoiceDate", "UnitPrice", agg, "month"))
        assert ok


def test_prepare_drops_incomplete_last_period():
    rows = [["2011-10-01 00:00:00", 5.0, "2011-10-31 00:00:00"],
            ["2011-11-01 00:00:00", 6.0, "2011-11-30 00:00:00"],
            ["2011-12-01 00:00:00", 2.0, "2011-12-09 00:00:00"]]   # Dec ends on the 9th
    p = ts.prepare(rows, "month")
    assert p["dropped_partial"] is True
    assert p["periods"] == ["2011-10-01", "2011-11-01"]


def test_prepare_keeps_complete_last_period():
    rows = [["2011-10-01 00:00:00", 5.0, "2011-10-31 00:00:00"],
            ["2011-11-01 00:00:00", 6.0, "2011-11-30 00:00:00"]]     # Nov ends on the 30th
    p = ts.prepare(rows, "month")
    assert p["dropped_partial"] is False and len(p["periods"]) == 2


def test_prepare_refuses_too_many_gaps():
    rows = [["2020-01-01 00:00:00", 1.0, "2020-01-31 00:00:00"],
            ["2020-06-01 00:00:00", 2.0, "2020-06-30 00:00:00"]]     # Feb-May missing (4/6)
    with pytest.raises(ts.Refused, match="gaps"):
        ts.prepare(rows, "month")


def test_forecast_and_anomaly_length_refusals():
    few = {"values": [1.0] * 10, "periods": [], "poy": [], "future_poy": []}
    with pytest.raises(ts.Refused, match="at least 24"):
        ts.check_forecast(few, "month")
    with pytest.raises(ts.Refused, match="at least 12"):
        ts.check_anomaly({"values": [1.0] * 8})


# ---------- model math (app.forecast) ----------
def _synthetic(n=48, seed=0):
    rng = np.random.default_rng(seed)
    vals = [100 + 3 * i + 20 * np.sin(2 * np.pi * (i % 12) / 12) + rng.normal(0, 2) for i in range(n)]
    poy = [(i % 12) + 1 for i in range(n)]
    fpoy = [((n + k) % 12) + 1 for k in range(6)]
    return vals, poy, fpoy


def test_forecast_matches_independent_sklearn():
    from sklearn.linear_model import Ridge
    vals, poy, fpoy = _synthetic()
    r = fc.forecast(vals, poy, fpoy, 12)
    n, h = len(vals), fc.holdout_size(len(vals))
    levels = sorted(set(poy) | set(fpoy))
    X = np.array([[i] + [1.0 if p == l else 0.0 for l in levels] for i, p in zip(range(n), poy)], float)
    v = np.array(vals)
    tr, hold = list(range(0, n - h)), list(range(n - h, n))
    ridge = Ridge(alpha=1.0).fit(X[tr], v[tr])
    mae = float(np.mean(np.abs(v[hold] - ridge.predict(X[hold]))))
    base = float(np.mean(np.abs(v[hold] - np.array([v[i - 12] for i in hold]))))
    assert abs(round(mae, 4) - r["ridge_mae"]) < 1e-4
    assert abs(round(base, 4) - r["baseline_mae"]) < 1e-4
    assert r["verdict"] == "Yes" and r["ridge_mae"] < r["baseline_mae"]
    assert len(r["future"]) == 6


def test_anomaly_matches_independent_numpy_mad():
    vals = [10.0, 11.0, 9.0, 10.5, 10.0, 9.5, 10.2, 60.0, 10.1, 9.9, 10.3, 10.0]  # spike at i=7
    r = fc.anomalies(vals)
    v = np.array(vals); med = np.median(v); mad = np.median(np.abs(v - med))
    z = 0.6745 * (v - med) / mad
    expect = [i for i in range(1, len(v)) if abs(z[i]) > 3.5]
    assert [f["index"] for f in r["flags"]] == expect        # worker == independent numpy MAD
    assert 7 in expect                                        # the injected spike is flagged


# ---------- endpoints + canary ----------
def _monthly(months, last_day="15"):
    rows = ["d,v"]
    for i in range(months):
        y, m = 2018 + i // 12, i % 12 + 1
        rows.append(f"{y}-{m:02d}-{last_day},{100 + i}")
    return "\n".join(rows) + "\n"


def _confirm_series(client, csv):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "ts.csv", csv).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "d":
            cols.append({"name": "d", "sql_type": "TIMESTAMP", "unit": "none",
                         "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": "v", "sql_type": "BIGINT", "unit": "count",
                         "currency": None, "description": ""})
    assert client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols}).status_code == 200
    return ds["id"]


def test_forecast_endpoint_and_no_provider_call(client, monkeypatch):
    from app import llm
    calls = {"n": 0}
    monkeypatch.setattr(llm, "plan", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1))
    did = _confirm_series(client, _monthly(30))
    r = client.post(f"/api/datasets/{did}/forecast",
                    json={"date_column": "d", "value_column": "v", "aggregation": "sum",
                          "period": "month"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verdict"] in ("Yes", "Weakly", "No")
    assert len(body["future"]) == 6 and len(body["future_periods"]) == 6
    assert "holdout test" in " ".join(body["notes"])          # result-card wording
    assert calls["n"] == 0


def test_forecast_refuses_short_series(client):
    did = _confirm_series(client, _monthly(13))               # < 24 periods
    r = client.post(f"/api/datasets/{did}/forecast",
                    json={"date_column": "d", "value_column": "v", "aggregation": "sum"})
    assert r.status_code == 400 and "at least 24" in r.json()["detail"]


def test_anomaly_endpoint_and_no_provider_call(client, monkeypatch):
    from app import llm
    calls = {"n": 0}
    monkeypatch.setattr(llm, "plan", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1))
    did = _confirm_series(client, _monthly(15))
    r = client.post(f"/api/datasets/{did}/anomaly",
                    json={"date_column": "d", "value_column": "v", "aggregation": "sum"})
    assert r.status_code == 200, r.text
    assert "unusual" in r.json()["sentence"] and calls["n"] == 0


def test_forecast_refuses_unconfirmed_date(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "u.csv", _monthly(30)).json()  # not confirmed
    r = client.post(f"/api/datasets/{ds['id']}/forecast",
                    json={"date_column": "d", "value_column": "v", "aggregation": "sum"})
    assert r.status_code == 400 and "confirmed as a date" in r.json()["detail"]
