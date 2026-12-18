"""Deterministic answer builder: one templated sentence, one chart, and the
currency rule. No free-form model text is ever shown.

Currency is attached to a value ONLY when (a) it is a direct SUM/AVG/MIN/MAX of one
confirmed money column, (b) a SUM/AVG of (confirmed count column x confirmed money
column), or (c) the query is identical to a saved metric that has a currency. Never
money x money, never a unit carried through other arithmetic.
"""

import re

import sqlglot
from sqlglot import exp

from . import fx

_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€", "JPY": "¥"}
_TEMPORAL_HINT = re.compile(r"(date|month|year|day|week|quarter|time|period)", re.I)
_DATEISH = re.compile(r"^\s*\d{4}(-\d{2}(-\d{2})?)?")


# ---------- currency ----------
def _norm_sql(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().rstrip(";").strip().lower())


def _only_column_or_cast(node: exp.Expression) -> exp.Column | None:
    """The single column in `node` if it contains no arithmetic, else None."""
    if any(node.find(t) for t in (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return None
    cols = list(node.find_all(exp.Column))
    return cols[0] if len(cols) == 1 else None


def _one_col(side: exp.Expression) -> exp.Column | None:
    if any(side.find(t) for t in (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return None
    cols = list(side.find_all(exp.Column))
    return cols[0] if len(cols) == 1 else None


def currency_for(sql: str, col_meta: dict, saved_metrics: list[dict]) -> str | None:
    # (c) identical to a saved metric that carries a currency.
    n = _norm_sql(sql)
    for m in saved_metrics:
        if m.get("currency") and _norm_sql(m["sql"]) == n:
            return m["currency"]

    def money(name: str) -> bool:
        c = col_meta.get(name)
        return bool(c and c["unit"] == "money" and c["confirmed"] and c["currency"])

    def count(name: str) -> bool:
        c = col_meta.get(name)
        return bool(c and c["unit"] == "count" and c["confirmed"])

    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return None
    if not isinstance(stmt, exp.Select):
        return None

    for sel in stmt.expressions:
        agg = sel.this if isinstance(sel, exp.Alias) else sel
        if not isinstance(agg, (exp.Sum, exp.Avg, exp.Min, exp.Max)):
            continue
        inner = agg.this
        # (a) direct aggregate of one confirmed money column.
        col = _only_column_or_cast(inner)
        if col is not None and money(col.name):
            return col_meta[col.name]["currency"]
        # (b) SUM/AVG of (count column x money column).
        if isinstance(agg, (exp.Sum, exp.Avg)) and isinstance(inner, exp.Mul):
            left, right = _one_col(inner.left), _one_col(inner.right)
            if left is not None and right is not None:
                names = {left.name, right.name}
                moneys = [x for x in names if money(x)]
                counts = [x for x in names if count(x)]
                if len(moneys) == 1 and len(counts) == 1:
                    return col_meta[moneys[0]]["currency"]
        return None  # first aggregate decides; anything else -> no currency
    return None


# ---------- formatting ----------
def _fmt_number(v, currency: str | None) -> str:
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        is_int = float(v).is_integer()
        if currency:
            sym = _SYMBOLS.get(currency, currency + " ")
            return f"{sym}{v:,.2f}"
        return f"{int(v):,}" if is_int else f"{v:,.2f}"
    return str(v)


def _humanize(alias: str) -> str:
    text = re.sub(r"_pct$", " (%)", alias)
    text = text.replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else "Value"


# ---------- shape + sentence + chart ----------
def classify(columns: list[str], rows: list[list]) -> str:
    if not rows:
        return "empty"
    if len(columns) == 1:
        return "single" if len(rows) == 1 else "list"
    # Two or more columns: a category/value list, or a time series.
    first_vals = [r[0] for r in rows]
    temporal = bool(_TEMPORAL_HINT.search(columns[0])) or all(
        isinstance(v, str) and _DATEISH.match(v) for v in first_vals
    )
    return "series" if (temporal and len(rows) > 1) else "list"


def _unwrap(e: exp.Expression) -> exp.Expression:
    """Strip ROUND(...)/CAST(...)/parens around a measure so a share can still apply."""
    while True:
        if isinstance(e, (exp.Paren, exp.Cast, exp.TryCast)):
            e = e.this
        elif isinstance(e, exp.Func) and e.sql_name().upper() == "ROUND" and e.this is not None:
            e = e.this
        else:
            return e


def _share_eligible(sql: str, col_meta: dict) -> bool:
    """A top-as-share-of-total line is only honest when the measure is an additive count
    of the whole result: a bare SUM, COUNT(*) or COUNT(col) (optionally ROUND/CAST-wrapped)
    with no LIMIT. Never COUNT(DISTINCT), AVG/MIN/MAX/MEDIAN, a ratio like SUM(a)/SUM(b), or
    a SUM of a confirmed percent column. (A successful result is never truncated: the worker
    errors past 1,000 rows rather than cutting the set.)"""
    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return False
    if not isinstance(stmt, exp.Select) or stmt.args.get("limit") is not None:
        return False
    measure = stmt.expressions[-1] if stmt.expressions else None
    agg = _unwrap(measure.this if isinstance(measure, exp.Alias) else measure) if measure else None
    if isinstance(agg, exp.Count):
        return not (agg.args.get("distinct") or isinstance(agg.this, exp.Distinct))
    if isinstance(agg, exp.Sum):
        col = _only_column_or_cast(agg.this)
        c = col_meta.get(col.name) if col is not None else None
        return not (c and c.get("unit") == "percent")   # never sum a percent column
    return False


def explain_and_next(sql: str, columns: list[str], rows: list[list], shape: str,
                     col_meta: dict, value_label: str, currency: str | None,
                     categories: list[str]) -> tuple[list[str], list[str]]:
    """Deterministic, fact-only explain lines + up to 3 next-question templates.
    Every number in an explain line is computed here from the executed rows."""
    categories = categories or []
    grp = columns[0] if columns else None
    date_present = any((m or {}).get("date_format") for m in col_meta.values())
    explain: list[str] = []
    topname = None
    grouped = shape in ("list", "series") and len(rows) >= 2
    if grouped:
        pairs = [(str(r[0]), r[len(columns) - 1]) for r in rows]
        vals = [v for _, v in pairs]
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            n, total = len(pairs), sum(vals)
            top, bot = max(pairs, key=lambda p: p[1]), min(pairs, key=lambda p: p[1])
            topname = top[0]
            explain.append(f"{n} groups in total.")
            explain.append(f"Highest: {top[0]} at {_fmt_number(top[1], currency)}.")
            explain.append(f"Lowest: {bot[0]} at {_fmt_number(bot[1], currency)}.")
            if total > 0 and _share_eligible(sql, col_meta):
                share = round(top[1] / total * 100, 1)
                explain.append(f"{top[0]} is {share}% of the total {_fmt_number(total, currency)}.")
            explain.append(f"On average each group has {_fmt_number(total / n, currency)}.")

    nqs: list[str] = []
    others = [c for c in categories if c != grp]
    if others:
        nqs.append(f"{value_label} by {_humanize(others[0])}")
    if date_present and topname:
        nqs.append(f"{value_label} for {topname} by month")
    if grouped and grp:
        nqs.append(f"Which {_humanize(grp)} has the lowest {value_label.lower()}?")
    return explain, nqs[:3]


def build(sql: str, explanation: str, result: dict, col_meta: dict,
          saved_metrics: list[dict], label: str | None,
          categories: list[str] | None = None, display_currency: str | None = None) -> dict:
    columns, rows = result["columns"], result["rows"]
    shape = classify(columns, rows)
    currency = currency_for(sql, col_meta, saved_metrics)
    value_label = label or _humanize(columns[-1] if columns else "value")

    # CURRENCY-1: the value column is always the last one, in every shape below -- convert
    # it once here (same rate for the whole result) so every sentence/chart/explain line
    # built from `rows`/`currency` further down is already in the display currency, with
    # no change to the formatting logic itself.
    if currency and display_currency and rows and columns:
        val_i = len(columns) - 1
        values, currency = fx.convert_series([r[val_i] for r in rows], currency, display_currency)
        if currency == display_currency:
            rows = [list(r[:val_i]) + [v] + list(r[val_i + 1:]) for r, v in zip(rows, values)]

    if shape == "empty":
        sentence = "No rows matched that question."
        chart = {"type": "none"}
    elif shape == "single":
        v = rows[0][0]
        sentence = f"{value_label} is {_fmt_number(v, currency)}."
        chart = {"type": "stat", "label": value_label, "value": v,
                 "display": _fmt_number(v, currency)}
    elif shape == "list":
        cat_i, val_i = 0, len(columns) - 1
        items = [(str(r[cat_i]), r[val_i]) for r in rows[:10]]
        parts = ", ".join(f"{name} ({_fmt_number(val, currency)})" for name, val in items)
        sentence = f"{_humanize(columns[0])} by {value_label.lower()}: {parts}."
        chart = {"type": "bar", "x": columns[cat_i], "y": columns[val_i],
                 "data": [{"name": n, "value": v} for n, v in items]}
    else:  # series
        val_i = len(columns) - 1
        pts = [(str(r[0]), r[val_i]) for r in rows]
        first, last = pts[0], pts[-1]
        sentence = (
            f"{value_label} by {_humanize(columns[0]).lower()}: "
            f"{first[0]} {_fmt_number(first[1], currency)} to "
            f"{last[0]} {_fmt_number(last[1], currency)}."
        )
        chart = {"type": "line", "x": columns[0], "y": columns[val_i],
                 "data": [{"name": n, "value": v} for n, v in pts]}

    explain, next_questions = explain_and_next(
        sql, columns, rows, shape, col_meta, value_label, currency, categories)
    return {
        "sentence": sentence,
        "chart": chart,
        "sql": sql,
        "explanation": explanation,
        "currency": currency,
        "explain": explain,
        "next_questions": next_questions,
    }
