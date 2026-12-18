"""INTERACT-1: change badge + "What changed" explain panel. 6 tests (session budget):
change.detect/badge round-trip against timeseries.build_sql, the dashboard view renders
chart+badge from a single query per item, explain's contributors match an independent
calculation, an unsaved propose-tile explain matches the pinned-chart explain, a non-date
chart has no badge and its explain is refused, and the 0-provider-call privacy canary.
"""
from conftest import default_project_id, upload_csv

CSV = (
    "country,qty,odate\n"
    "UK,10,2021-01-31 00:00:00\n"
    "UK,5,2021-01-31 00:00:00\n"
    "France,3,2021-01-31 00:00:00\n"
    "UK,8,2021-02-28 00:00:00\n"
    "France,12,2021-02-28 00:00:00\n"
    "Germany,4,2021-02-28 00:00:00\n"
    "UK,20,2021-03-31 00:00:00\n"
    "France,1,2021-03-31 00:00:00\n"
    "Germany,1,2021-03-31 00:00:00\n"
)


def _confirm(client, csv_text=CSV):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "it.csv", csv_text).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "qty":
            cols.append({"name": "qty", "sql_type": "BIGINT", "unit": "count",
                        "currency": None, "description": ""})
        elif c["name"] == "odate":
            cols.append({"name": "odate", "sql_type": "TIMESTAMP", "unit": "none",
                        "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": "country", "sql_type": "VARCHAR", "unit": "none",
                        "currency": None, "description": ""})
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    return pid, ds["id"]


def _pin_date_tile(client, pid, did):
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    date_spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == "date")
    created = client.post(f"/api/datasets/{did}/dashboard/create",
                          json={"tiles": [{"spec": date_spec, "title": "Qty by month"}]}).json()
    cid = created["created_chart_ids"][0]
    dash = client.get(f"/api/projects/{pid}/dashboard").json()
    item_id = next(i["item_id"] for i in dash["items"] if i["chart_id"] == cid)
    return date_spec, cid, item_id


def test_change_badge_detects_both_build_sql_periods_else_none():
    from app import change
    from app.timeseries import build_sql
    for period in ("month", "week"):
        assert change.detect(build_sql("d", "v", "sum", period))["period"] == period
    assert change.detect("SELECT 1") is None   # any other SQL shape -> no badge

    rows = [["2021-01-01", 10.0, "2021-01-31"], ["2021-02-01", 24.0, "2021-02-28"],
            ["2021-03-01", 22.0, "2021-03-31"]]
    sql = build_sql("odate", "qty", "sum", "month")
    b = change.badge(sql, {"rows": rows}, {"qty": {"unit": "count", "currency": None}})
    assert b["direction"] == "down" and b["pct"] == round(2 / 24 * 100, 1)


def test_dashboard_item_shows_chart_and_badge_from_one_query(client, monkeypatch):
    pid, did = _confirm(client)
    _spec, cid, _item_id = _pin_date_tile(client, pid, did)

    from app import worker
    calls = {"n": 0}
    real = worker.run_sql

    def counting(path, sql):
        calls["n"] += 1
        return real(path, sql)
    monkeypatch.setattr(worker, "run_sql", counting)

    body = client.get(f"/api/projects/{pid}/dashboard").json()
    item = next(i for i in body["items"] if i["chart_id"] == cid)
    assert item["chart"]["type"] in ("bar", "line")
    assert item["badge"]["direction"] == "down"
    assert calls["n"] == 1   # the same result rendered the chart AND produced the badge


def test_explain_item_contributors_match_independent_calculation(client):
    pid, did = _confirm(client)
    _spec, _cid, item_id = _pin_date_tile(client, pid, did)

    r = client.post(f"/api/dashboard/items/{item_id}/explain").json()
    assert r["value"] == 22.0 and r["prior_value"] == 24.0
    assert round(r["change"], 1) == -2.0
    by_country = {row["category"]: row for row in r["categories"][0]["rows"]}
    # independent calc straight from the known CSV rows above, not via any app code
    expected = {"UK": (8.0, 20.0, 12.0), "France": (12.0, 1.0, -11.0), "Germany": (4.0, 1.0, -3.0)}
    for name, (prior, cur, change) in expected.items():
        assert by_country[name]["prior"] == prior
        assert by_country[name]["current"] == cur
        assert by_country[name]["change"] == change
    assert sum(row["change"] for row in r["categories"][0]["rows"]) == -2.0


def test_explain_for_unsaved_propose_tile_matches_pinned_explain(client):
    pid, did = _confirm(client)
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    date_spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == "date")
    r1 = client.post(f"/api/datasets/{did}/dashboard/explain", json={"spec": date_spec}).json()

    _spec, _cid, item_id = _pin_date_tile(client, pid, did)
    r2 = client.post(f"/api/dashboard/items/{item_id}/explain").json()
    assert r1["value"] == r2["value"] and r1["categories"] == r2["categories"]


def test_non_date_chart_has_no_badge_and_explain_is_refused(client):
    pid, did = _confirm(client)
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    kpi_spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == "kpi")
    created = client.post(f"/api/datasets/{did}/dashboard/create",
                          json={"tiles": [{"spec": kpi_spec, "title": "x"}]}).json()
    cid = created["created_chart_ids"][0]
    dash = client.get(f"/api/projects/{pid}/dashboard").json()
    item = next(i for i in dash["items"] if i["chart_id"] == cid)
    assert item["badge"] is None
    r = client.post(f"/api/dashboard/items/{item['item_id']}/explain")
    assert r.status_code == 400


def test_explain_zero_provider_calls(client, monkeypatch):
    from app import llm
    calls = {"n": 0}
    monkeypatch.setattr(llm, "plan", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1))
    pid, did = _confirm(client)
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    date_spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == "date")
    client.post(f"/api/datasets/{did}/dashboard/explain", json={"spec": date_spec})
    _spec, _cid, item_id = _pin_date_tile(client, pid, did)
    client.post(f"/api/dashboard/items/{item_id}/explain")
    assert calls["n"] == 0
