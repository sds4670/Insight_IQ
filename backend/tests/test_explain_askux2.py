"""ASK-UX-2: deterministic "Explain this answer" + next questions.

Number-check: every number in the explain text must equal a fact recomputed here from the
executed rows (numbers inside a group label count only when that label is a verbatim row
value). Tamper: altering a fact makes the check fail. Share rules: a "share of total" line
appears only for a bare SUM / COUNT(*) / COUNT(col) with no LIMIT, never for COUNT(DISTINCT),
AVG/MIN/MAX, a ratio, or a percent column.
"""
import re

import pytest

from app import answer


def mk(sql, columns, rows, col_meta, categories=None):
    return answer.build(sql, "", {"columns": columns, "rows": rows}, col_meta, [], None, categories)


def _nums(text: str) -> list[float]:
    return [float(t.replace(",", "")) for t in re.findall(r"-?\d[\d,]*\.?\d*", text)]


# revenue by country: bare SUM of (count x money) -> currency + share.
CM = {
    "Country": {"unit": "none", "currency": None, "confirmed": True, "sql_type": "VARCHAR", "date_format": None},
    "Quantity": {"unit": "count", "currency": None, "confirmed": True, "sql_type": "BIGINT", "date_format": None},
    "UnitPrice": {"unit": "money", "currency": "GBP", "confirmed": True, "sql_type": "DOUBLE", "date_format": None},
}
SUM_SQL = "SELECT Country, SUM(Quantity*UnitPrice) AS revenue FROM data GROUP BY Country"
ROWS = [["United Kingdom", 100.0], ["France", 60.0], ["Germany", 40.0]]


def test_number_check_every_number_is_a_fact():
    ans = mk(SUM_SQL, ["Country", "revenue"], ROWS, CM)
    vals = [r[1] for r in ROWS]
    n, total = len(vals), sum(vals)
    allowed = set()
    for f in (n, max(vals), min(vals), round(max(vals) / total * 100, 1), total, total / n):
        allowed |= set(_nums(answer._fmt_number(f, None))) | set(_nums(answer._fmt_number(f, "GBP")))
    for label, _ in ROWS:                      # numbers that come verbatim from a row label
        allowed |= set(_nums(label))
    for line in ans["explain"]:
        for x in _nums(line):
            assert any(abs(x - a) <= 0.05 for a in allowed), f"unsupported number {x} in {line!r}"
    assert any("% of the total" in s for s in ans["explain"])        # share present for SUM


def test_tamper_one_fact_breaks_the_check():
    ans = mk(SUM_SQL, ["Country", "revenue"], ROWS, CM)
    tampered = [s.replace("£100.00", "£123.45") for s in ans["explain"]]  # invent a number
    allowed = {100.0, 60.0, 40.0, 200.0, 50.0, round(200 / 3, 2), 3.0}
    bad = [x for s in tampered for x in _nums(s) if not any(abs(x - a) <= 0.05 for a in allowed)]
    assert 123.45 in bad                                            # the tampered number is caught


def test_label_digits_allowed_only_when_from_rows():
    rows = [["Store 5", 30.0], ["Store 9", 10.0]]                   # labels carry digits
    ans = mk("SELECT shop, SUM(x) AS v FROM data GROUP BY shop",
             ["shop", "v"], rows, {"shop": {"unit": "none", "confirmed": True, "sql_type": "VARCHAR"}})
    allowed = {2.0, 30.0, 10.0, 40.0, 75.0, 20.0} | {5.0, 9.0}      # 5,9 come from the labels
    for line in ans["explain"]:
        for x in _nums(line):
            assert any(abs(x - a) <= 0.05 for a in allowed), f"{x} in {line!r}"


@pytest.mark.parametrize("sql", [
    "SELECT Country, AVG(UnitPrice) AS m FROM data GROUP BY Country",
    "SELECT Country, MIN(UnitPrice) AS m FROM data GROUP BY Country",
    "SELECT Country, MAX(UnitPrice) AS m FROM data GROUP BY Country",
    "SELECT Country, COUNT(DISTINCT Quantity) AS m FROM data GROUP BY Country",
    "SELECT Country, SUM(Quantity)/SUM(UnitPrice) AS m FROM data GROUP BY Country",
    "SELECT Country, SUM(margin) AS m FROM data GROUP BY Country",   # percent -> never summed
    "SELECT Country, SUM(Quantity) AS m FROM data GROUP BY Country LIMIT 2",  # LIMIT -> no total
])
def test_share_skipped(sql):
    cm = {**CM, "margin": {"unit": "percent", "confirmed": True, "sql_type": "DOUBLE"}}
    ans = mk(sql, ["Country", "m"], ROWS, cm)
    assert ans["explain"] and all("% of the total" not in s for s in ans["explain"])


@pytest.mark.parametrize("sql", [
    "SELECT Country, COUNT(*) AS n FROM data GROUP BY Country",
    "SELECT Country, COUNT(Quantity) AS n FROM data GROUP BY Country",
    "SELECT Country, ROUND(SUM(Quantity), 2) AS n FROM data GROUP BY Country",
])
def test_share_shown_for_additive_count_and_sum(sql):
    ans = mk(sql, ["Country", "n"], ROWS, CM)
    assert any("% of the total" in s for s in ans["explain"])


def test_single_scalar_has_no_explain():
    ans = mk("SELECT SUM(Quantity) AS n FROM data", ["n"], [[5]], CM)
    assert ans["explain"] == []


def test_average_wording_is_per_group():
    ans = mk(SUM_SQL, ["Country", "revenue"], ROWS, CM)
    assert any(s.startswith("On average each group has ") for s in ans["explain"])


def test_next_questions_templates():
    cm = {**CM, "InvoiceDate": {"unit": "none", "confirmed": True, "sql_type": "TIMESTAMP",
                                "date_format": "iso_datetime"}}
    ans = mk(SUM_SQL, ["Country", "revenue"], ROWS, cm, categories=["Country", "Channel"])
    nq = ans["next_questions"]
    assert nq == ["Revenue by Channel",                             # breakdown by another category
                  "Revenue for United Kingdom by month",            # top item by month (date present)
                  "Which Country has the lowest revenue?"]          # which group is lowest
