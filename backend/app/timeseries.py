"""EXT-1: time-series prep for forecast + anomaly. API-side, sklearn-free. Builds the
guarded aggregation SQL, parses the worker's rows into a contiguous period series (dropping
an incomplete last period, interpolating small gaps), and enforces the refusal rules. The
model math lives in app.forecast and runs in the isolated ML subprocess.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

PERIODS = ("month", "week")
AGGS = ("sum", "mean", "count")
MIN_FORECAST = 24
MIN_ANOMALY = 12
MAX_GAP_FRAC = 0.20
WEEK_REQUIRED = 104


class Refused(Exception):
    """Plain, owner-facing refusal message."""


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def build_sql(date_col: str, num_col: str, agg: str, period: str) -> str:
    if agg not in AGGS or period not in PERIODS:
        raise Refused("Unsupported aggregation or period.")
    nq = _q(num_col)
    expr = {"sum": f"SUM(TRY_CAST({nq} AS DOUBLE))",
            "mean": f"AVG(TRY_CAST({nq} AS DOUBLE))",
            "count": f"COUNT({nq})"}[agg]
    dq = _q(date_col)
    return (f"SELECT DATE_TRUNC('{period}', {dq}) AS period, {expr} AS value, "
            f"MAX({dq}) AS maxd FROM data GROUP BY period ORDER BY period")


def _d(s) -> date:
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def _next(d: date, period: str) -> date:
    if period == "week":
        return d + timedelta(days=7)
    return date(d.year + (d.month == 12), 1 if d.month == 12 else d.month + 1, 1)


def _last_day(d: date, period: str) -> date:
    return _next(d, period) - timedelta(days=1)


def _poy(d: date, period: str) -> int:
    return int(d.isocalendar()[1]) if period == "week" else d.month


def prepare(rows: list, period: str) -> dict:
    """Return {periods:[iso...], values:[float...], poy:[int...], future_poy:[6],
    dropped_partial:bool, gap_frac:float}. Raises Refused on empty or excessive gaps."""
    pts = [(_d(r[0]), r[1], r[2]) for r in rows if r and r[0] is not None]
    if not pts:
        raise Refused("There are no dated rows to analyse.")
    max_date = _d(pts[-1][2])                                   # overall max (last bucket's MAX)

    dropped = max_date < _last_day(pts[-1][0], period)          # last period still in progress
    if dropped:
        pts = pts[:-1]
    if not pts:
        raise Refused("The only period is incomplete, so there is nothing to analyse.")

    start, end = pts[0][0], pts[-1][0]
    have = {d: (float(v) if v is not None else None) for d, v, _ in pts}
    cal: list[date] = []
    cur = start
    while cur <= end:
        cal.append(cur)
        cur = _next(cur, period)
    missing = sum(1 for d in cal if have.get(d) is None)
    gap_frac = missing / len(cal) if cal else 0.0
    if gap_frac > MAX_GAP_FRAC:
        raise Refused(f"This series has too many gaps ({gap_frac:.0%} of periods missing); "
                      "forecasting needs a mostly complete series.")

    values = _interpolate([have.get(d) for d in cal])
    future = [cal[-1]]
    for _ in range(6):
        future.append(_next(future[-1], period))
    return {
        "periods": [d.isoformat() for d in cal],
        "values": values,
        "poy": [_poy(d, period) for d in cal],
        "future_poy": [_poy(d, period) for d in future[1:]],
        "future_periods": [d.isoformat() for d in future[1:]],
        "dropped_partial": dropped,
        "gap_frac": gap_frac,
    }


def _interpolate(vals: list[float | None]) -> list[float]:
    """Linear fill of interior None; edge None filled with the nearest known value."""
    n = len(vals)
    known = [i for i, v in enumerate(vals) if v is not None]
    if not known:
        return [0.0] * n
    out = list(vals)
    for i in range(n):
        if out[i] is not None:
            continue
        lo = max([k for k in known if k < i], default=None)
        hi = min([k for k in known if k > i], default=None)
        if lo is None:
            out[i] = out[hi]
        elif hi is None:
            out[i] = out[lo]
        else:
            out[i] = out[lo] + (out[hi] - out[lo]) * (i - lo) / (hi - lo)
    return [float(x) for x in out]


def check_forecast(prepared: dict, period: str, week_count: int | None = None) -> None:
    n = len(prepared["values"])
    if n < MIN_FORECAST:
        raise Refused(f"Forecasting needs at least {MIN_FORECAST} complete periods; "
                      f"this series has {n}.")
    if period == "week" and (week_count or n) < WEEK_REQUIRED:
        raise Refused(f"Weekly forecasting needs at least {WEEK_REQUIRED} weeks of data.")


def check_anomaly(prepared: dict) -> None:
    n = len(prepared["values"])
    if n < MIN_ANOMALY:
        raise Refused(f"Finding unusual periods needs at least {MIN_ANOMALY} complete periods; "
                      f"this series has {n}.")


def seasonal_period(period: str) -> int:
    return 52 if period == "week" else 12
