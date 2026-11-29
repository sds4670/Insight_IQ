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


def build(sql: str, explanation: str, result: dict, col_meta: dict,
          saved_metrics: list[dict], label: str | None) -> dict:
    columns, rows = result["columns"], result["rows"]
    shape = classify(columns, rows)
    currency = currency_for(sql, col_meta, saved_metrics)
    value_label = label or _humanize(columns[-1] if columns else "value")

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

    return {
        "sentence": sentence,
        "chart": chart,
        "sql": sql,
        "explanation": explanation,
        "currency": currency,
    }
