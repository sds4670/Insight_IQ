"""ASK-UX-1 / 1b: deterministic suggested questions.

Part A: unit tests on crafted profiles (no DB, no provider) covering the aggregation-word
rule (Total only for money/count non-rate names; Average for percent / rate-like / unit-
none), metric-by-month-first, the category + Top 5 + by-month wordings, the numeric-only
average/highest fallback, id-like / personal-name exclusion, and the fixed order + cap of 6.

Part B: an endpoint test whose expected labels are derived independently from the dataset's
own confirmed columns and saved metrics -- every column named in a suggestion must be a
real confirmed column (and every metric named a real metric).
"""
import re

import pytest
from conftest import default_project_id, upload_csv

from app import suggestions
from app.suggestions import FALLBACK


def col(name, *, unit="none", confirmed=True, currency=None, date_format=None,
        values_eligible=False, category_values=None, ordinal=0, sql_type="DOUBLE"):
    return {
        "name": name, "unit": unit, "confirmed": confirmed, "currency": currency,
        "date_format": date_format, "values_eligible": values_eligible,
        "category_values": list(category_values or []), "ordinal": ordinal, "sql_type": sql_type,
    }


MONEY = col("revenue", unit="money", currency="GBP", ordinal=1, sql_type="DOUBLE")
CAT = col("region", values_eligible=True, category_values=["North", "South", "East"],
          ordinal=2, sql_type="VARCHAR")
DATE = col("order_date", date_format="iso_datetime", ordinal=3, sql_type="TIMESTAMP")


# ---------- Part A: aggregation word ----------
@pytest.mark.parametrize("c, expected", [
    (col("future_spend", unit="none", sql_type="DOUBLE"), "Average"),   # unit-none numeric
    (col("orders", unit="count", sql_type="BIGINT"), "Total"),          # plain count
    (col("amount", unit="money", sql_type="DOUBLE"), "Total"),          # money amount
    (col("unit_price", unit="money", sql_type="DOUBLE"), "Average"),    # money, price-like name
    (col("margin", unit="percent", sql_type="DOUBLE"), "Average"),      # percent
])
def test_agg_word(c, expected):
    assert suggestions._agg(c) == expected


def test_price_like_money_is_averaged():
    price = col("unit_price", unit="money", currency="GBP", sql_type="DOUBLE", ordinal=1)
    assert "Average unit price by region" in suggestions.build([price, CAT], [])


def test_amount_money_is_totalled():
    amount = col("amount", unit="money", currency="GBP", sql_type="DOUBLE", ordinal=1)
    assert "Total amount by region" in suggestions.build([amount, CAT], [])


def test_unit_none_numeric_is_averaged_never_totalled():
    out = suggestions.build([col("score", unit="none", sql_type="DOUBLE", ordinal=1), CAT], [])
    assert "Average score by region" in out
    assert all("total score" not in s.lower() for s in out)


def test_plain_count_is_totalled():
    assert "Total orders by region" in suggestions.build(
        [col("orders", unit="count", sql_type="BIGINT", ordinal=1), CAT], [])


def test_percent_measure_is_averaged_never_totalled():
    percent = col("margin_pct", unit="percent", sql_type="DOUBLE", ordinal=1)
    out = suggestions.build([percent, CAT], [])
    assert "Average margin pct by region" in out
    assert all("total margin" not in s.lower() for s in out)


# ---------- Part A: exclusions, order, fallbacks ----------
def test_id_like_excluded_as_measure_and_category():
    idc = col("customer_id", unit="count", sql_type="BIGINT", ordinal=2)
    out = suggestions.build([MONEY, idc], [])            # no category, no date -> numeric fallback
    assert all("customer id" not in s.lower() for s in out)
    assert "What is the average revenue?" in out and "What is the highest revenue?" in out


def test_personal_name_category_is_excluded():
    person = col("first_name", values_eligible=True, category_values=["Al", "Bo", "Cy"],
                 sql_type="VARCHAR", ordinal=2)
    out = suggestions.build([MONEY, person], [])
    assert all("first name" not in s.lower() for s in out)
    assert "What is the average revenue?" in out


def test_no_date_means_no_month_trend():
    out = suggestions.build([MONEY, CAT], [])
    assert out == ["Total revenue by region", "Top 5 region by total revenue"]


def test_unconfirmed_money_gives_no_total():
    unconf = col("revenue", unit="money", confirmed=False, currency="GBP", sql_type="DOUBLE", ordinal=1)
    assert suggestions.build([unconf, CAT], []) == [FALLBACK]


def test_records_fallback_when_nothing_eligible():
    assert suggestions.build([col("notes", unit="none", sql_type="VARCHAR", ordinal=1)], []) == [FALLBACK]


def test_numeric_only_profile_gives_average_and_highest():
    cols = [col("first_order_value", unit="none", sql_type="DOUBLE", ordinal=1),
            col("first_order_items", unit="count", sql_type="BIGINT", ordinal=2),
            col("customer_id", unit="count", sql_type="BIGINT", ordinal=0)]  # id-like -> skipped
    assert suggestions.build(cols, []) == [
        "What is the average first order value?", "What is the highest first order value?",
        "What is the average first order items?", "What is the highest first order items?",
    ]


def test_metric_by_month_first_when_single_aggregate_and_date():
    out = suggestions.build([DATE], [{"name": "Net sales", "sql": "SELECT SUM(x) FROM data"}])
    assert out[0] == "Net sales by month"
    assert "What is Net sales?" in out


def test_metric_by_month_skipped_when_not_single_aggregate():
    out = suggestions.build([DATE], [{"name": "Weird", "sql": "SELECT a, SUM(b) FROM data GROUP BY a"}])
    assert "Weird by month" not in out
    assert out[0] == "What is Weird?"


def test_metric_exact_name_rule_capped_at_two_in_order():
    from app.workflow import _match_metric
    metrics = [{"name": "Gross margin", "sql": "x"},
               {"name": "Revenue by region", "sql": "y"},
               {"name": "Net sales", "sql": "z"}]
    out = suggestions.build([], metrics)
    assert out == ["What is Gross margin?", "What is Revenue by region?"]
    for q, m in zip(out, metrics[:2]):
        assert _match_metric(q, [m]) is m
    assert suggestions.build([], [{"name": "  ", "sql": "x"}]) == [FALLBACK]


def test_full_order_and_cap():
    metrics = [{"name": "Gross margin", "sql": "SELECT SUM(x) FROM data"},
               {"name": "Net sales", "sql": "SELECT SUM(y) FROM data"},
               {"name": "Churn", "sql": "SELECT SUM(z) FROM data"}]
    out = suggestions.build([MONEY, CAT, DATE], metrics)
    assert out == [
        "Gross margin by month",
        "What is Gross margin?", "What is Net sales?",
        "Total revenue by region", "Top 5 region by total revenue",
        "Total revenue by month",
    ]
    assert len(out) <= suggestions.MAX_SUGGESTIONS


# ---------- Part B: endpoint, labels verified against the dataset's real columns ----------
MINI = ("region,sales,day\n"
        "North,100,2021-01-01\n"
        "South,200,2021-02-01\n"
        "East,50,2021-03-01\n"
        "North,75,2021-04-01\n")


def _check_labels(s: str, valid: set[str], metric_names: set[str]) -> None:
    low = s.lower()
    if (mt := re.match(r"^what is the (?:average|highest) (.+)\?$", low)):
        assert mt.group(1) in valid
    elif (mt := re.match(r"^what is (.+)\?$", low)):
        assert mt.group(1) in metric_names
    elif (mt := re.match(r"^(?:total|average) (.+) by month$", low)):
        assert mt.group(1) in valid
    elif low.endswith(" by month"):
        assert low[: -len(" by month")] in metric_names        # <metric> by month
    elif (mt := re.match(r"^top 5 (.+) by (?:total |average )?(.+)$", low)):
        assert mt.group(1) in valid and mt.group(2) in valid
    elif (mt := re.match(r"^(?:total|average) (.+) by (.+)$", low)):
        assert mt.group(1) in valid and mt.group(2) in valid
    else:
        assert low == FALLBACK.lower()


def test_suggestions_endpoint_names_only_confirmed_columns(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "mini.csv", MINI).json()
    cols = []
    for c in ds["columns"]:
        if c["name"] == "sales":
            cols.append({"name": "sales", "sql_type": "BIGINT", "unit": "money",
                         "currency": "USD", "description": ""})
        elif c["name"] == "day":
            cols.append({"name": "day", "sql_type": "TIMESTAMP", "unit": "none",
                         "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": "region", "sql_type": "VARCHAR", "unit": "none",
                         "currency": None, "description": ""})
    assert client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols}).status_code == 200
    client.post(f"/api/datasets/{ds['id']}/metrics",
                json={"name": "Gross margin", "sql": "SELECT SUM(sales) AS gross_margin FROM data",
                      "currency": "USD"})

    sug = client.get(f"/api/datasets/{ds['id']}/suggestions").json()["suggestions"]
    assert sug == [
        "Gross margin by month",
        "What is Gross margin?",
        "Total sales by region",
        "Top 5 region by total sales",
        "Total sales by month",
    ]

    detail = client.get(f"/api/datasets/{ds['id']}").json()
    valid = {c["name"].replace("_", " ").strip().lower()
             for c in detail["columns"] if c["confirmed"]}
    metric_names = {m["name"].lower()
                    for m in client.get(f"/api/datasets/{ds['id']}/metrics").json()}
    for s in sug:
        _check_labels(s, valid, metric_names)
