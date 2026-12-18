"""DQ-1: data check report. All SQL is generated here, server-side, and run through the
shared guard (app.sql_validator) + the read-only worker (app.worker) -- the same path Ask
uses. One query per column (bounded at MAX_COLUMNS) plus one duplicate-row query and one
query per confirmed date column; no UNION is used, so the shared guard's architecture is
untouched beyond one addition (PERCENTILE_CONT, for the IQR quartiles).

"Missing" = NULL in the typed `data` view. For an unconfirmed column `data` still holds the
raw text verbatim, so whitespace/case-variant checks run there too; a confirmed non-VARCHAR
column is already cast, so those two checks only apply to columns that are textual in the
view (unconfirmed, or confirmed VARCHAR). Numeric checks (negative, IQR outliers) use
TRY_CAST(col AS DOUBLE), so they work whether or not the column is confirmed numeric yet.
"Type fail count" reuses Column.failed_count from the catalog (already computed against the
confirmed-or-detected type at upload/confirm) rather than re-deriving it here.
"""
from __future__ import annotations

from .sql_validator import is_valid
from .worker import run_sql

MAX_COLUMNS = 100
CASE_VARIANT_MAX_DISTINCT = 50
OUTLIER_PERCENT_WARN = 0.05   # > 5% missing -> medium severity


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _texty(col: dict) -> bool:
    return (not col.get("confirmed")) or col.get("sql_type") == "VARCHAR"


def _numeric(col: dict) -> bool:
    return bool(col.get("confirmed")) and col.get("sql_type") in ("BIGINT", "DOUBLE")


def column_sql(col: dict) -> str:
    """One single-row SELECT for one column: missing, distinct, whitespace, case-variant
    groups, negative count and IQR outlier count (NULL where a check does not apply)."""
    c = _q(col["name"])
    texty, numeric = _texty(col), _numeric(col)
    whitespace = (f"SUM(CASE WHEN {c} IS NOT NULL AND TRIM({c}) <> {c} THEN 1 ELSE 0 END)"
                 if texty else "NULL")
    case_variant = (
        f"(SELECT COUNT(*) FROM (SELECT LOWER(TRIM({c})) AS g FROM data "
        f"WHERE {c} IS NOT NULL GROUP BY g HAVING COUNT(DISTINCT TRIM({c})) > 1) t)"
        if texty else "NULL"
    )
    if numeric:
        v = f"TRY_CAST({c} AS DOUBLE)"
        negative = f"SUM(CASE WHEN {v} < 0 THEN 1 ELSE 0 END)"
        outlier = (f"SUM(CASE WHEN {v} < q.q1 - 1.5*(q.q3-q.q1) OR {v} > q.q3 + 1.5*(q.q3-q.q1) "
                  f"THEN 1 ELSE 0 END)")
        sql = (
            f"WITH q AS (SELECT QUANTILE_CONT({v}, 0.25) AS q1, QUANTILE_CONT({v}, 0.75) AS q3 "
            f"FROM data) "
            f"SELECT SUM(CASE WHEN {c} IS NULL THEN 1 ELSE 0 END) AS missing, "
            f"COUNT(DISTINCT {c}) AS distinct_n, {whitespace} AS whitespace_n, "
            f"{case_variant} AS case_variant_n, {negative} AS negative_n, {outlier} AS outlier_n "
            f"FROM data CROSS JOIN q"
        )
    else:
        sql = (
            f"SELECT SUM(CASE WHEN {c} IS NULL THEN 1 ELSE 0 END) AS missing, "
            f"COUNT(DISTINCT {c}) AS distinct_n, {whitespace} AS whitespace_n, "
            f"{case_variant} AS case_variant_n, NULL AS negative_n, NULL AS outlier_n FROM data"
        )
    return sql


def duplicate_sql(column_names: list[str]) -> str:
    """One pass: total rows, extra copies (rows Delete duplicates would remove -- SUM(n-1)
    per group), and rows involved (every row belonging to a duplicate group -- SUM(n))."""
    cols = ", ".join(_q(c) for c in column_names)
    return (
        f"WITH g AS (SELECT COUNT(*) AS n FROM data GROUP BY {cols}) "
        f"SELECT (SELECT COUNT(*) FROM data) AS total_rows, "
        f"(SELECT COALESCE(SUM(CASE WHEN n > 1 THEN n - 1 ELSE 0 END), 0) FROM g) AS extra_copies, "
        f"(SELECT COALESCE(SUM(CASE WHEN n > 1 THEN n ELSE 0 END), 0) FROM g) AS rows_involved"
    )


def date_range_sql(col: str) -> str:
    c = _q(col)
    return f"SELECT CAST(MIN({c}) AS VARCHAR) AS lo, CAST(MAX({c}) AS VARCHAR) AS hi FROM data"


def _run(duckdb_path: str, sql: str) -> dict | None:
    ok, _msg = is_valid(sql)
    if not ok:
        return None
    res = run_sql(duckdb_path, sql)
    return res.get("ok")


def run_check(duckdb_path: str, columns: list[dict], row_count: int) -> dict:
    """columns: [{name, sql_type, confirmed, failed_count, date_format}]. Returns the raw
    computed facts (no severity/wording yet -- see build_findings)."""
    used = columns[:MAX_COLUMNS]
    truncated = len(columns) > MAX_COLUMNS
    per_column: dict[str, dict] = {}
    for col in used:
        res = _run(duckdb_path, column_sql(col))
        if res is None or not res["rows"]:
            continue
        row = res["rows"][0]
        keys = ["missing", "distinct_n", "whitespace_n", "case_variant_n", "negative_n", "outlier_n"]
        per_column[col["name"]] = dict(zip(keys, row))

    dup = _run(duckdb_path, duplicate_sql([c["name"] for c in used])) if used else None
    total_rows = dup["rows"][0][0] if dup and dup["rows"] else row_count
    extra_copies = dup["rows"][0][1] if dup and dup["rows"] else 0
    rows_involved = dup["rows"][0][2] if dup and dup["rows"] else 0

    date_ranges = []
    for col in used:
        if col.get("confirmed") and col.get("sql_type") == "TIMESTAMP" and col.get("date_format"):
            res = _run(duckdb_path, date_range_sql(col["name"]))
            if res and res["rows"]:
                lo, hi = res["rows"][0]
                date_ranges.append({"column": col["name"], "min": lo, "max": hi})

    return {
        "row_count": total_rows or 0, "duplicate_rows": int(rows_involved or 0),
        "extra_copies": int(extra_copies or 0),
        "date_ranges": date_ranges, "per_column": per_column,
        "columns_checked": [c["name"] for c in used], "truncated": truncated,
    }


def build_findings(raw: dict, columns: list[dict]) -> list[dict]:
    """Plain-wording findings, ordered high -> medium -> low. Each carries enough to drive
    the examples endpoint (column, kind)."""
    by_name = {c["name"]: c for c in columns}
    total = raw["row_count"] or 1
    high: list[dict] = []
    medium: list[dict] = []
    low: list[dict] = []

    if raw["duplicate_rows"]:
        extra = raw.get("extra_copies", 0)
        high.append({"severity": "high", "kind": "duplicate", "column": None,
                    "count": raw["duplicate_rows"],
                    "message": f"{extra:,} extra cop{'y' if extra == 1 else 'ies'} "
                               f"({raw['duplicate_rows']:,} rows involved)."})

    for name in raw["columns_checked"]:
        stats = raw["per_column"].get(name)
        if not stats:
            continue
        col = by_name[name]
        failed = col.get("failed_count") or 0
        missing = stats["missing"] or 0
        pct = round(missing / total * 100, 1)

        if failed:
            high.append({"severity": "high", "kind": "type_fail", "column": name, "count": failed,
                        "message": f"{failed} values in {name} do not match its type and were "
                                   "dropped."})
        if missing and pct > OUTLIER_PERCENT_WARN * 100:
            medium.append({"severity": "medium", "kind": "missing", "column": name, "count": missing,
                          "message": f"{missing} rows ({pct}%) have no value in {name}."})
        elif missing:
            low.append({"severity": "low", "kind": "missing", "column": name, "count": missing,
                       "message": f"{missing} rows ({pct}%) have no value in {name}."})
        if stats["whitespace_n"]:
            medium.append({"severity": "medium", "kind": "whitespace", "column": name,
                          "count": stats["whitespace_n"],
                          "message": f"{stats['whitespace_n']} values in {name} have extra "
                                     "leading or trailing spaces."})
        if stats["case_variant_n"] and (stats["distinct_n"] or 0) <= CASE_VARIANT_MAX_DISTINCT:
            medium.append({"severity": "medium", "kind": "case_variant", "column": name,
                          "count": stats["case_variant_n"],
                          "message": f"{stats['case_variant_n']} groups of values in {name} "
                                     "only differ by letter case (e.g. \"uk\" vs \"UK\")."})
        if stats["negative_n"]:
            low.append({"severity": "low", "kind": "negative", "column": name,
                       "count": stats["negative_n"],
                       "message": f"{stats['negative_n']} values in {name} are negative."})
        if stats["outlier_n"]:
            low.append({"severity": "low", "kind": "outlier", "column": name,
                       "count": stats["outlier_n"],
                       "message": f"{stats['outlier_n']} values in {name} are far outside the "
                                  "usual range for this column."})
        if (stats["distinct_n"] or 0) <= 1 and missing < total:
            low.append({"severity": "low", "kind": "constant", "column": name, "count": total - missing,
                       "message": f"{name} has the same value in every row."})

    return high + medium + low


_CAST_TARGET = {"BIGINT": "BIGINT", "DOUBLE": "DOUBLE", "TIMESTAMP": "TIMESTAMP", "DATE": "DATE"}

_EXAMPLE_PREDICATES = {
    "missing": lambda c, t: f"{c} IS NULL",
    "whitespace": lambda c, t: f"{c} IS NOT NULL AND TRIM({c}) <> {c}",
    "negative": lambda c, t: f"TRY_CAST({c} AS DOUBLE) < 0",
}


def example_sql(kind: str, column: str, limit: int, offset: int, sql_type: str | None = None) -> str | None:
    """Up to `limit` example rows (row number + this column's value) for one finding.
    Never sent anywhere but to the owner; built here, run through the same guard+worker."""
    c = _q(column)
    if kind == "outlier":
        pred = ("value < q.q1 - 1.5*(q.q3-q.q1) OR value > q.q3 + 1.5*(q.q3-q.q1)")
        return (
            f"WITH numbered AS (SELECT ROW_NUMBER() OVER () AS rn, TRY_CAST({c} AS DOUBLE) AS value "
            f"FROM data), q AS (SELECT QUANTILE_CONT(TRY_CAST({c} AS DOUBLE), 0.25) AS q1, "
            f"QUANTILE_CONT(TRY_CAST({c} AS DOUBLE), 0.75) AS q3 FROM data) "
            f"SELECT rn, value FROM numbered CROSS JOIN q WHERE value IS NOT NULL AND ({pred}) "
            f"ORDER BY rn LIMIT {int(limit)} OFFSET {int(offset)}"
        )
    if kind == "type_fail":
        target = _CAST_TARGET.get(sql_type or "")
        if target is None:
            return None
        return (
            f"WITH numbered AS (SELECT ROW_NUMBER() OVER () AS rn, {c} AS value FROM data) "
            f"SELECT rn, value FROM numbered "
            f"WHERE value IS NOT NULL AND TRY_CAST(value AS {target}) IS NULL "
            f"ORDER BY rn LIMIT {int(limit)} OFFSET {int(offset)}"
        )
    pred_fn = _EXAMPLE_PREDICATES.get(kind)
    if pred_fn is None:
        return None
    return (
        f"WITH numbered AS (SELECT ROW_NUMBER() OVER () AS rn, {c} AS value FROM data) "
        f"SELECT rn, value FROM numbered WHERE {pred_fn('value', sql_type)} "
        f"ORDER BY rn LIMIT {int(limit)} OFFSET {int(offset)}"
    )
