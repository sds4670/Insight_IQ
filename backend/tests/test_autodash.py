"""AUTO-DASH-1: auto-propose a dashboard. 6 tests (session budget): KPI value correctness,
date-tile incomplete-period exclusion, top-5 exclusions, share-tile SUM/COUNT-only gate,
create() never trusting client sql/currency/chart_spec, and privacy (0 provider calls, no
cell value reaching a provider payload).
"""
from conftest import default_project_id, upload_csv

CSV = ("country,revenue,price,qty,odate,email,cid\n" + "\n".join(
    f"{['UK','France','Germany','Spain','Italy'][i % 5]},"
    f"{round(5 + i * 1.3, 2)},{round(2.5 + (i % 7) * 0.4, 2)},{i % 10 + 1},"
    f"2021-{(i % 12) + 1:02d}-28 00:00:00,user{i}@x.com,{1000 + i}"
    for i in range(60)) + "\n")

# Same shape but the last month is cut short (day 9, not month-end) -> incomplete period.
CSV_INCOMPLETE = CSV.rstrip("\n") + "\nUK,99.0,3.0,1,2021-12-09 00:00:00,userZ@x.com,9999\n"


def _confirm(client, csv_text, price_unit="none"):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "ad.csv", csv_text).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "revenue":
            cols.append({"name": "revenue", "sql_type": "DOUBLE", "unit": "money",
                        "currency": "GBP", "description": ""})
        elif c["name"] == "price":
            cols.append({"name": "price", "sql_type": "DOUBLE", "unit": price_unit,
                        "currency": "GBP" if price_unit == "money" else None, "description": ""})
        elif c["name"] == "qty":
            cols.append({"name": "qty", "sql_type": "BIGINT", "unit": "count",
                        "currency": None, "description": ""})
        elif c["name"] == "odate":
            cols.append({"name": "odate", "sql_type": "TIMESTAMP", "unit": "none",
                        "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": c["name"], "sql_type": "VARCHAR", "unit": "none",
                        "currency": None, "description": ""})
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    return ds["id"]


def _tiles_by_kind(tiles, kind):
    return [t for t in tiles if t["spec"]["kind"] == kind]


def test_kpi_tile_matches_independent_sum(client):
    did = _confirm(client, CSV)
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    kpi = next(t for t in body["tiles"] if t["spec"] == {"kind": "kpi", "column": "revenue"})
    expected = round(sum(5 + i * 1.3 for i in range(60)), 2)
    assert abs(kpi["chart"]["value"] - expected) < 0.05


def test_date_tile_excludes_incomplete_period_and_notes_it(client):
    did = _confirm(client, CSV_INCOMPLETE)
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    date_tiles = _tiles_by_kind(body["tiles"], "date")
    assert date_tiles and date_tiles[0]["subtitle"] == "The last (incomplete) period was excluded."
    periods = [d["name"] for d in date_tiles[0]["chart"]["data"]]
    assert "2021-12" not in "".join(periods[-1:])  # the cut-short December is dropped


def test_top5_excludes_id_like_personal_name_contact_and_too_many_distinct(client):
    did = _confirm(client, CSV)
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    top5 = _tiles_by_kind(body["tiles"], "top5")
    assert top5 and top5[0]["spec"]["category"] == "country"   # only eligible candidate
    assert not any(t["spec"]["category"] in ("email", "cid") for t in top5)


def test_share_tile_only_for_sum_count_measure(client):
    # revenue (money, plain name) -> Total -> share tile allowed.
    did = _confirm(client, CSV, price_unit="none")
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    share = _tiles_by_kind(body["tiles"], "share")
    assert share
    # The share tile is a pie: all 5 countries fit, so top-4 + "Other" = 5 slices
    # summing to ~100% (independently: the slices are just each country's % of the total).
    chart = share[0]["chart"]
    assert chart["type"] == "pie"
    assert len(chart["data"]) == 5
    assert abs(sum(d["value"] for d in chart["data"]) - 100) < 0.5
    # Rebuild a share tile directly for a rate-like/average measure -> must be refused.
    from app import autodash
    cols = [{"name": "country", "sql_type": "VARCHAR", "confirmed": True, "unit": "none"},
            {"name": "price", "sql_type": "DOUBLE", "confirmed": True, "unit": "none"}]
    assert autodash.build_tile({"kind": "share", "category": "country", "measure": "price"},
                               cols, "unused") is None


def test_create_ignores_tampered_sql_currency_and_drops_bogus_spec(client):
    did = _confirm(client, CSV)
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    kpi_spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == "kpi")

    tampered = {"tiles": [{"spec": kpi_spec, "title": "tampered",
               "sql": "DROP TABLE data", "currency": "XXX", "chart_spec": {"type": "bogus"}}]}
    r = client.post(f"/api/datasets/{did}/dashboard/create", json=tampered)
    assert r.status_code == 200
    cid = r.json()["created_chart_ids"][0]
    opened = client.get(f"/api/charts/{cid}").json()
    assert opened["sql"] == 'SELECT SUM(TRY_CAST("revenue" AS DOUBLE)) AS total FROM data'
    assert opened["currency"] == "GBP"                          # server-recomputed, not "XXX"

    bogus = {"tiles": [{"spec": {"kind": "kpi", "column": "no_such_col"}, "title": "x"}]}
    r2 = client.post(f"/api/datasets/{did}/dashboard/create", json=bogus)
    assert r2.status_code == 200 and r2.json()["created_chart_ids"] == []   # dropped, not crashed


def test_metric_kpi_tile_listed_first_matches_independent_sum_and_currency(client):
    did = _confirm(client, CSV)
    client.post(f"/api/datasets/{did}/metrics", json={
        "name": "net revenue", "sql": "SELECT SUM(revenue) FROM data", "currency": "GBP"})
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    assert body["tiles"][0]["spec"]["kind"] == "metric"   # listed first
    expected = round(sum(5 + i * 1.3 for i in range(60)), 2)
    assert abs(body["tiles"][0]["chart"]["value"] - expected) < 0.05
    assert body["tiles"][0]["currency"] == "GBP"
    assert body["tiles"][0]["title"] == "net revenue"


def test_stale_metric_excluded_from_propose_and_create(client):
    did = _confirm(client, CSV)
    m = client.post(f"/api/datasets/{did}/metrics", json={
        "name": "net revenue", "sql": "SELECT SUM(revenue) FROM data", "currency": "GBP"}).json()
    from app import autodash
    cols = [{"name": "revenue", "confirmed": True, "unit": "none", "currency": None}]
    stale_metrics = [{**m, "stale": True}]
    assert autodash.build_tile({"kind": "metric", "metric_id": m["id"]}, cols, "unused",
                               stale_metrics) is None
    specs = autodash.propose(cols, "unused", stale_metrics)
    assert not any(t["spec"]["kind"] == "metric" for t in specs["tiles"])


def test_create_recomputes_metric_tile_from_current_db_row_not_client(client):
    did = _confirm(client, CSV)
    m = client.post(f"/api/datasets/{did}/metrics", json={
        "name": "net revenue", "sql": "SELECT SUM(revenue) FROM data", "currency": "GBP"}).json()
    # Owner edits the saved metric after propose() ran -- create() must use the NEW row.
    client.put(f"/api/metrics/{m['id']}", json={
        "name": "net revenue", "sql": "SELECT COUNT(*) FROM data", "currency": "USD"})
    tampered = {"tiles": [{"spec": {"kind": "metric", "metric_id": m["id"]}, "title": "x",
               "sql": "DROP TABLE data", "currency": "XXX"}]}
    r = client.post(f"/api/datasets/{did}/dashboard/create", json=tampered)
    cid = r.json()["created_chart_ids"][0]
    opened = client.get(f"/api/charts/{cid}").json()
    assert opened["sql"] == "SELECT COUNT(*) FROM data"     # the NEW sql, not "DROP TABLE data"
    assert opened["currency"] == "USD"                       # the NEW currency, not "XXX"


def test_kpi_tile_excludes_id_like_column(client):
    # UI-3a: an id-like column (e.g. a customer id) must never get a "Total" KPI tile,
    # even if its confirmed unit is money/count -- reuses suggestions._is_id_like.
    did = _confirm(client, CSV)
    client.post(f"/api/datasets/{did}/edit/preview",
                json={"op": "rename", "column": "cid", "new_name": "customer_id"})
    client.post(f"/api/datasets/{did}/edit/apply",
                json={"op": "rename", "column": "cid", "new_name": "customer_id"})
    client.post(f"/api/datasets/{did}/confirm", json={"columns": [
        {"name": "revenue", "sql_type": "DOUBLE", "unit": "money", "currency": "GBP", "description": ""},
        {"name": "qty", "sql_type": "BIGINT", "unit": "count", "currency": None, "description": ""},
        {"name": "customer_id", "sql_type": "BIGINT", "unit": "count", "currency": None, "description": ""},
        {"name": "price", "sql_type": "DOUBLE", "unit": "none", "currency": None, "description": ""},
        {"name": "odate", "sql_type": "TIMESTAMP", "unit": "none", "currency": None, "description": "",
         "date_format": "iso_datetime"},
        {"name": "country", "sql_type": "VARCHAR", "unit": "none", "currency": None, "description": ""},
        {"name": "email", "sql_type": "VARCHAR", "unit": "none", "currency": None, "description": ""},
    ]})
    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    kpi_cols = {t["spec"]["column"] for t in _tiles_by_kind(body["tiles"], "kpi")}
    assert "customer_id" not in kpi_cols
    assert "revenue" in kpi_cols and "qty" in kpi_cols


def test_propose_and_create_dedupe_identical_metric_sql_keeping_the_first(client):
    # UI-3a: two saved metrics with the SAME sql must only ever produce one KPI tile, at
    # both propose() and create() -- keeping the first.
    did = _confirm(client, CSV)
    m1 = client.post(f"/api/datasets/{did}/metrics", json={
        "name": "net revenue", "sql": "SELECT SUM(revenue) FROM data", "currency": "GBP"}).json()
    m2 = client.post(f"/api/datasets/{did}/metrics", json={
        "name": "total revenue (dup)", "sql": "SELECT SUM(revenue) FROM data", "currency": "GBP"}).json()

    body = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    metric_tiles = _tiles_by_kind(body["tiles"], "metric")
    assert len(metric_tiles) == 1
    assert metric_tiles[0]["spec"]["metric_id"] == m1["id"]   # the first one created

    r = client.post(f"/api/datasets/{did}/dashboard/create", json={"tiles": [
        {"spec": {"kind": "metric", "metric_id": m1["id"]}, "title": "net revenue"},
        {"spec": {"kind": "metric", "metric_id": m2["id"]}, "title": "total revenue (dup)"},
    ]})
    assert len(r.json()["created_chart_ids"]) == 1


def test_propose_and_create_zero_provider_calls_no_cell_value_leak(client, monkeypatch):
    from app import llm
    calls = {"n": 0}
    monkeypatch.setattr(llm, "plan", lambda *a, **k: calls.__setitem__("n", calls["n"] + 1))
    did = _confirm(client, CSV)
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    tiles_in = [{"spec": t["spec"], "title": t["title"]} for t in propose["tiles"]]
    create = client.post(f"/api/datasets/{did}/dashboard/create", json={"tiles": tiles_in})
    assert calls["n"] == 0
    # no actual cell value (a distinct country/price/email) appears verbatim in the SQL text
    # returned to the owner -- only column names, aggregates and literals we generated.
    for t in propose["tiles"]:
        assert "user" not in t["sql"] and "@x.com" not in t["sql"]
    assert create.status_code == 200
