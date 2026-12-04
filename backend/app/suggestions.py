"""ASK-UX-1 / 1b: deterministic suggested questions from confirmed columns + saved metrics.

Pure functions over catalog metadata only -- no provider calls, no embeddings. A suggestion
travels the normal Ask path (so the SQL cache applies). Saved-metric "What is <name>?"
suggestions use the workflow's exact-name rule so they hit the saved metric unchanged;
"<metric> by month" deliberately re-groups a saved metric via the planner (the exact-name
rule treats "by month" as a qualifier, so it is not returned unchanged).

Aggregation wording (ASK-UX-1b rule 1 + 3): every measure suggestion states its aggregate.
`_agg` chooses the WORD only -- it never infers a unit or currency, and the answer still
goes through the normal Ask path:
  - "Total"   only when the column's confirmed unit is money or count AND its name is not
              a per-unit/rate/price name;
  - "Average" for a percent unit, a per-unit/rate/price NAME (price, rate, unit, avg,
              average, per), or a unit-"none" numeric column (never a Total for unit-none).

Measures are confirmed numeric columns (BIGINT/DOUBLE) that are not id-like; money columns
are preferred, then column order. Category reuses C1 `values_eligible` plus not-a-personal-
name and 2..20 distinct values, so id-like / percent / unconfirmed columns are never
grouped, and only money/count columns are ever totalled.
"""
from __future__ import annotations

import re

from .profiling import is_personal_name
from .workflow import _match_metric

MAX_SUGGESTIONS = 6
MAX_METRIC_SUGGESTIONS = 2
MAX_NUMERIC_FALLBACK_COLS = 2
MIN_CATEGORY_VALUES = 2
MAX_CATEGORY_VALUES = 20
NUMERIC_TYPES = ("BIGINT", "DOUBLE")
RATE_TOKENS = {"price", "rate", "unit", "avg", "average", "per"}
FALLBACK = "How many records does this dataset have?"

_SINGLE_AGG_RE = re.compile(r"^\s*select\s+(sum|avg|average|min|max|count)\s*\(", re.IGNORECASE)


def _label(col: str) -> str:
    """Plain label: underscores to spaces, trimmed. No quotes."""
    return col.replace("_", " ").strip()


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _tokens(name: str) -> list[str]:
    """Split a column name into lowercase word tokens (camelCase + separators), so 'per'
    matches 'price_per_item' but not 'superstore'."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name or "")
    return [t for t in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if t]


def _is_rate_like(name: str) -> bool:
    return any(t in RATE_TOKENS for t in _tokens(name))


def _is_id_like(name: str) -> bool:
    low = (name or "").strip().lower()
    return low == "id" or low.endswith("id")


def _agg(col: dict) -> str:
    """The aggregation WORD only (see module docstring). No unit/currency is inferred."""
    unit = col.get("unit")
    if unit == "percent" or _is_rate_like(col.get("name", "")):
        return "Average"
    if unit in ("money", "count"):
        return "Total"
    return "Average"  # unit "none" numeric -> never a Total


def _is_measure(col: dict) -> bool:
    return bool(col.get("confirmed")) and col.get("sql_type") in NUMERIC_TYPES \
        and not _is_id_like(col.get("name", ""))


def _measures(columns: list[dict]) -> list[dict]:
    """Confirmed numeric, non-id-like; money columns first, then column order."""
    ms = [c for c in columns if _is_measure(c)]
    return sorted(ms, key=lambda c: (0 if c.get("unit") == "money" else 1, c.get("ordinal", 0)))


def _is_category(c: dict) -> bool:
    if not c.get("confirmed") or not c.get("values_eligible"):
        return False
    if is_personal_name(c.get("name", "")):
        return False
    return MIN_CATEGORY_VALUES <= len(c.get("category_values") or []) <= MAX_CATEGORY_VALUES


def _is_single_aggregate_over_data(sql: str) -> bool:
    s = (sql or "").lower()
    return bool(_SINGLE_AGG_RE.match(sql or "")) and " from data" in s and "group by" not in s


def build(columns: list[dict], metrics: list[dict]) -> list[str]:
    """Up to 6 plain-English suggestions in the stage's fixed order."""
    out: list[str] = []
    has_date = any(c.get("confirmed") and c.get("date_format") for c in columns)

    # 1. Metric-by-month FIRST: the first saved metric that is a single aggregate over
    #    `data`, when a confirmed date column exists (re-groups the metric via the planner).
    if has_date:
        for m in metrics:
            name = (m.get("name") or "").strip()
            if name and _is_single_aggregate_over_data(m.get("sql") or ""):
                out.append(_cap(f"{name} by month"))
                break

    # 2. Saved metrics "What is <name>?" (max 2), only names that satisfy the exact-name rule.
    n_metrics = 0
    for m in metrics:
        name = (m.get("name") or "").strip()
        if not name:
            continue
        q = f"What is {name}?"
        if _match_metric(q, [m]) is m:
            out.append(q)
            n_metrics += 1
            if n_metrics >= MAX_METRIC_SUGGESTIONS:
                break

    measures = _measures(columns)
    cats = sorted([c for c in columns if _is_category(c)],
                  key=lambda c: (-len(c.get("category_values") or []), c.get("ordinal", 0)))
    m0 = measures[0] if measures else None
    c0 = cats[0] if cats else None

    # 3. <agg> <measure> by <category>, and Top 5 <category> by <agg> <measure>.
    if m0 and c0:
        a = _agg(m0)
        out.append(_cap(f"{a} {_label(m0['name'])} by {_label(c0['name'])}"))
        out.append(_cap(f"Top 5 {_label(c0['name'])} by {a.lower()} {_label(m0['name'])}"))
    # 4. <agg> <measure> by month, when a confirmed date exists (aggregation always stated).
    if m0 and has_date:
        out.append(_cap(f"{_agg(m0)} {_label(m0['name'])} by month"))

    # 5. No eligible category AND no date: average/highest for up to 2 measures (id-like
    #    already excluded), before the records fallback.
    if not c0 and not has_date:
        for c in measures[:MAX_NUMERIC_FALLBACK_COLS]:
            out.append(_cap(f"What is the average {_label(c['name'])}?"))
            out.append(_cap(f"What is the highest {_label(c['name'])}?"))

    # 6. Plain record count -- only as the last fallback (worded to avoid colliding with
    #    any eval question, so the prompt-leak grep stays green).
    if not out:
        out.append(FALLBACK)

    return out[:MAX_SUGGESTIONS]
