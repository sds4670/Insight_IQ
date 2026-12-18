"""INTERACT-1: "What changed" between a date-series tile's last two complete periods.
Every SQL statement is generated here from the tile's own (date_col, measure, agg, period)
-- the SAME parts app.timeseries.build_sql used to build the tile itself -- and run through
the shared guard (app.sql_validator) + the read-only worker (app.worker). 0 provider calls.
"""
from __future__ import annotations

from .answer import _humanize
from .autodash import _category_candidates
from .change import detect
from .sql_validator import is_valid
from .timeseries import Refused, prepare
from .worker import run_sql

TOP_N = 5
SEASONAL_CAUTION_BELOW = 24
BASE_CAUTION = "This shows where the change came from, not why it happened."
SEASONAL_CAUTION = "With under 2 years of data, seasonal swings can look like changes."

_FN_SQL = {"SUM": "SUM(TRY_CAST({c} AS DOUBLE))", "AVG": "AVG(TRY_CAST({c} AS DOUBLE))",
           "COUNT": "COUNT({c})"}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _run(duckdb_path: str, sql: str) -> dict | None:
    ok, _msg = is_valid(sql)
    if not ok:
        return None
    return run_sql(duckdb_path, sql).get("ok")


def _by_category(duckdb_path: str, cat: str, measure: str, fn: str, date_col: str,
                  period: str, period_value: str) -> dict[str, float]:
    cq, mq, dq = _q(cat), _q(measure), _q(date_col)
    expr = _FN_SQL[fn].format(c=mq)
    sql = (f"SELECT {cq}, {expr} AS v FROM data "
           f"WHERE DATE_TRUNC('{period}', {dq}) = DATE '{period_value}' GROUP BY {cq}")
    res = _run(duckdb_path, sql)
    if res is None:
        return {}
    return {str(r[0]): float(r[1]) for r in res["rows"] if r[0] is not None and r[1] is not None}


def explain_from_sql(sql: str, columns: list[dict], duckdb_path: str, result: dict) -> dict | None:
    """`result` is the tile's own already-executed rows (never a second query for the two
    period totals -- only the per-category breakdown below needs new, guard-checked SQL)."""
    info = detect(sql)
    if info is None:
        return None
    try:
        prepared = prepare(result["rows"], info["period"])
    except Refused:
        return None
    values = prepared["values"]
    if len(values) < 3:
        return None
    cur, prior = values[-1], values[-2]
    cur_period, prior_period = prepared["periods"][-1], prepared["periods"][-2]
    total_change = cur - prior
    additive = info["fn"] in ("SUM", "COUNT")

    confirmed = [c for c in columns if c.get("confirmed")]
    cats = _category_candidates(confirmed, duckdb_path)[:3]
    category_breakdowns = []
    for cat in cats:
        cur_vals = _by_category(duckdb_path, cat["name"], info["num_col"], info["fn"],
                                 info["date_col"], info["period"], cur_period)
        prior_vals = _by_category(duckdb_path, cat["name"], info["num_col"], info["fn"],
                                   info["date_col"], info["period"], prior_period)
        names = set(cur_vals) | set(prior_vals)
        rows = []
        for name in names:
            c = cur_vals.get(name, 0.0 if additive else None)
            p = prior_vals.get(name, 0.0 if additive else None)
            if c is None or p is None:
                continue
            change = c - p
            row = {"category": name, "prior": p, "current": c, "change": change}
            if additive and total_change:
                row["share_pct"] = round(change / total_change * 100, 1)
            rows.append(row)
        rows.sort(key=lambda r: abs(r["change"]), reverse=True)
        category_breakdowns.append({"column": cat["name"], "rows": rows[:TOP_N]})

    label = _humanize(info["num_col"])
    num_meta = next((c for c in columns if c["name"] == info["num_col"]), None)
    currency = (num_meta.get("currency") if additive and info["fn"] == "SUM"
                and num_meta and num_meta.get("unit") == "money" else None)
    cautions = [BASE_CAUTION]
    if len(values) < SEASONAL_CAUTION_BELOW:
        cautions.append(SEASONAL_CAUTION)

    return {
        "measure_label": label, "period": cur_period, "prior_period": prior_period,
        "value": cur, "prior_value": prior, "change": total_change, "additive": additive,
        "currency": currency, "categories": category_breakdowns, "cautions": cautions,
    }
