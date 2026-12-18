"""INTERACT-1: the change badge on a date-series tile. Detects the EXACT SQL shape that
app.timeseries.build_sql produces (so detection is a round-trip of that one function, not a
general SQL parser) and computes the badge from a result the caller already fetched -- no
extra query is issued here. Any other SQL shape simply has no badge.
"""
from __future__ import annotations

import re

from .answer import _fmt_number, _humanize
from .timeseries import Refused, prepare

_SQL_RE = re.compile(
    r"^SELECT DATE_TRUNC\('(?P<period>month|week)', \"(?P<date_col>(?:[^\"]|\"\")+)\"\) AS period, "
    r"(?:SUM\(TRY_CAST\(\"(?P<sum_col>(?:[^\"]|\"\")+)\" AS DOUBLE\)\)"
    r"|AVG\(TRY_CAST\(\"(?P<avg_col>(?:[^\"]|\"\")+)\" AS DOUBLE\)\)"
    r"|COUNT\(\"(?P<count_col>(?:[^\"]|\"\")+)\"\)) AS value, "
    r"MAX\(\"(?P<date_col2>(?:[^\"]|\"\")+)\"\) AS maxd FROM data GROUP BY period ORDER BY period$"
)


def detect(sql: str) -> dict | None:
    """{period, date_col, num_col, fn} if `sql` is exactly timeseries.build_sql's output,
    else None."""
    m = _SQL_RE.match((sql or "").strip())
    if not m:
        return None
    fn, col = next(
        (fn, m.group(g)) for fn, g in (("SUM", "sum_col"), ("AVG", "avg_col"), ("COUNT", "count_col"))
        if m.group(g) is not None
    )
    return {"period": m.group("period"), "date_col": m.group("date_col").replace('""', '"'),
            "num_col": col.replace('""', '"'), "fn": fn}


def badge(sql: str, result: dict, col_meta: dict) -> dict | None:
    """The change badge for a date-series tile's own already-executed `result`
    ({columns, rows} from timeseries.build_sql), or None if it does not apply."""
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
    if prior == 0:
        return None
    cur_period, prior_period = prepared["periods"][-1], prepared["periods"][-2]
    meta = col_meta.get(info["num_col"]) or {}
    currency = meta.get("currency") if info["fn"] == "SUM" and meta.get("unit") == "money" else None
    diff = cur - prior
    pct = round(abs(diff) / abs(prior) * 100, 1)
    direction = "up" if diff >= 0 else "down"
    label = _humanize(info["num_col"])
    text = (f"{label}: {_fmt_number(cur, currency)} in {cur_period}, {direction} {pct}% "
            f"vs {prior_period}")
    return {"text": text, "direction": direction, "pct": pct, "value": cur, "prior_value": prior,
            "period": cur_period, "prior_period": prior_period}
