"""Dashboard cross-filter: POST /api/projects/{id}/dashboard/filter re-renders each
pinned item, applying only the filters that target its own dataset and a real confirmed
column of it. 6 tests (session budget): category eq filter matches an independently
computed sum (also exercises the Top-5 shape and the "filtered" flag), date-range
between filter matches an independently computed sum (also exercises the date-series
shape), a filter naming a column that isn't confirmed on that dataset is ignored (and
flagged "not filtered"), a filter for a different dataset_id doesn't touch an item's
output (and is flagged "not filtered"), apply_filters rewrites CTE/subquery/self-join/
nested-UNION/window-function SQL shapes correctly (FILTER-FIX item 2), and a pinned
share tile's SQL reproduces the exact same top-4 + "Other" percentages the propose()
response showed (FILTER-FIX item 4).
"""
import duckdb

from conftest import default_project_id, upload_csv

from app.sql_validator import apply_filters

CSV = ("country,revenue,odate\n" + "\n".join(
    f"{['UK','France'][i % 2]},{round(5 + i * 1.3, 2)},2024-{1 + (i % 6):02d}-15 00:00:00"
    for i in range(30)) + "\n")


def _confirm(client, csv_text):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "f.csv", csv_text).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "revenue":
            cols.append({"name": "revenue", "sql_type": "DOUBLE", "unit": "money",
                        "currency": "GBP", "description": ""})
        elif c["name"] == "odate":
            cols.append({"name": "odate", "sql_type": "TIMESTAMP", "unit": "none",
                        "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": c["name"], "sql_type": "VARCHAR", "unit": "none",
                        "currency": None, "description": ""})
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    return pid, ds["id"]


def _pin(client, did, kind):
    propose = client.post(f"/api/datasets/{did}/dashboard/propose").json()
    spec = next(t["spec"] for t in propose["tiles"] if t["spec"]["kind"] == kind)
    created = client.post(f"/api/datasets/{did}/dashboard/create",
                          json={"tiles": [{"spec": spec, "title": kind}]})
    return created.json()["created_chart_ids"][0], propose


def _confirm_and_pin(client, csv_text):
    pid, did = _confirm(client, csv_text)
    chart_id, _ = _pin(client, did, "kpi")
    return pid, did, chart_id


def test_category_filter_matches_independent_sum(client):
    pid, did, _ = _confirm_and_pin(client, CSV)
    top5_id, _ = _pin(client, did, "top5")
    expected = round(sum(5 + i * 1.3 for i in range(30) if i % 2 == 0), 2)   # UK rows
    r = client.post(f"/api/projects/{pid}/dashboard/filter", json={
        "filters": [{"dataset_id": did, "column": "country", "op": "eq", "value": "UK"}],
    })
    assert r.status_code == 200
    items = {i["chart_id"]: i for i in r.json()["items"]}
    kpi_item = next(i for i in items.values() if i["chart"]["type"] == "stat")
    assert abs(kpi_item["chart"]["value"] - expected) < 0.05
    assert kpi_item["filtered"] is True
    # Top-5 (ORDER BY + LIMIT) shape: only the UK bar should remain.
    top5_item = items[top5_id]
    assert top5_item["filtered"] is True
    assert [d["name"] for d in top5_item["chart"]["data"]] == ["UK"]
    assert abs(top5_item["chart"]["data"][0]["value"] - expected) < 0.05


def test_date_range_filter_matches_independent_sum(client):
    pid, did, _ = _confirm_and_pin(client, CSV)
    date_id, _ = _pin(client, did, "date")
    # Months 1-3 (1-indexed) -> i % 6 in (0, 1, 2)
    expected = round(sum(5 + i * 1.3 for i in range(30) if i % 6 in (0, 1, 2)), 2)
    r = client.post(f"/api/projects/{pid}/dashboard/filter", json={
        "filters": [{"dataset_id": did, "column": "odate", "op": "between",
                    "value": ["2024-01-01", "2024-03-31"]}],
    })
    assert r.status_code == 200
    items = {i["chart_id"]: i for i in r.json()["items"]}
    kpi_item = next(i for i in items.values() if i["chart"]["type"] == "stat")
    assert abs(kpi_item["chart"]["value"] - expected) < 0.05
    assert kpi_item["filtered"] is True
    # Date-series shape (FILTER-FIX-2): every row's day is the 15th, so the last period in
    # any result is always "incomplete" (timeseries.prepare drops it, same as the AutoDash
    # review screen) -- filtering to Jan-Mar leaves Jan and Feb. Expected per-period sums
    # computed independently of the app, straight from the known CSV generator.
    date_item = items[date_id]
    assert date_item["filtered"] is True
    assert date_item["chart"]["type"] == "line"
    jan_total = round(sum(5 + i * 1.3 for i in range(30) if i % 6 == 0), 2)
    feb_total = round(sum(5 + i * 1.3 for i in range(30) if i % 6 == 1), 2)
    data = date_item["chart"]["data"]
    assert len(data) == 2
    assert abs(data[0]["value"] - jan_total) < 0.05
    assert abs(data[1]["value"] - feb_total) < 0.05


def test_unconfirmed_column_filter_is_ignored_and_flagged_not_filtered(client):
    pid, did, _ = _confirm_and_pin(client, CSV)
    expected_unfiltered = round(sum(5 + i * 1.3 for i in range(30)), 2)
    r = client.post(f"/api/projects/{pid}/dashboard/filter", json={
        "filters": [{"dataset_id": did, "column": "no_such_column", "op": "eq", "value": "x"}],
    })
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert abs(item["chart"]["value"] - expected_unfiltered) < 0.05
    assert item["filtered"] is False


def test_filter_for_a_different_dataset_does_not_affect_this_item(client):
    pid, did, _ = _confirm_and_pin(client, CSV)
    expected_unfiltered = round(sum(5 + i * 1.3 for i in range(30)), 2)
    r = client.post(f"/api/projects/{pid}/dashboard/filter", json={
        "filters": [{"dataset_id": did + 999, "column": "country", "op": "eq", "value": "UK"}],
    })
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert abs(item["chart"]["value"] - expected_unfiltered) < 0.05
    assert item["filtered"] is False


def test_apply_filters_handles_nested_sql_shapes(tmp_path):
    con = duckdb.connect(str(tmp_path / "t.db"))
    countries = ["UK", "France", "UK", "Germany", "UK", "France"]
    revenues = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]
    con.execute("CREATE TABLE data AS SELECT * FROM (VALUES " + ", ".join(
        f"('{c}', {v})" for c, v in zip(countries, revenues)) + ") AS t(country, revenue)")
    uk_total = sum(v for c, v in zip(countries, revenues) if c == "UK")
    cond = [{"column": "country", "op": "eq", "value": "UK"}]

    cte = apply_filters(
        "WITH agg AS (SELECT country, SUM(revenue) AS v FROM data GROUP BY country) "
        "SELECT SUM(v) AS total FROM agg", cond)
    assert con.execute(cte).fetchone()[0] == uk_total

    subquery = apply_filters(
        "SELECT * FROM (SELECT country, SUM(revenue) AS v FROM data GROUP BY country) t "
        "ORDER BY v DESC LIMIT 1", cond)
    assert con.execute(subquery).fetchone() == ("UK", uk_total)

    self_join = apply_filters(
        "SELECT SUM(a.revenue) FROM data a JOIN data b ON a.country = b.country", cond)
    assert con.execute(self_join).fetchone()[0] == uk_total * len([c for c in countries if c == "UK"])

    nested_union = apply_filters(
        "WITH u AS (SELECT country, revenue FROM data WHERE country = 'UK' "
        "UNION ALL SELECT country, revenue FROM data WHERE country = 'France') "
        "SELECT SUM(revenue) AS total FROM u", cond)
    assert con.execute(nested_union).fetchone()[0] == uk_total   # France branch filtered to nothing

    window = apply_filters(
        "SELECT country, SUM(revenue) AS v, RANK() OVER (ORDER BY SUM(revenue) DESC) AS r "
        "FROM data GROUP BY country", cond)
    rows = con.execute(window).fetchall()
    assert rows == [("UK", uk_total, 1)]   # only one group left, so it's rank 1


def test_pinned_share_tile_matches_propose_pie_breakdown(client):
    many = "country,revenue\n" + "\n".join(
        f"{['A', 'B', 'C', 'D', 'E', 'F'][i % 6]},{round(5 + i * 1.3, 2)}" for i in range(42)) + "\n"
    pid, did = _confirm(client, many)
    share_id, propose = _pin(client, did, "share")
    expected = next(t["chart"]["data"] for t in propose["tiles"] if t["spec"]["kind"] == "share")
    opened = client.get(f"/api/charts/{share_id}").json()
    assert opened["chart"]["type"] == "pie"
    assert opened["chart"]["data"] == expected
