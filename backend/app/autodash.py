"""AUTO-DASH-1: auto-propose a dashboard for a dataset. Deterministic, 0 provider calls, no
new chart types: a tile's SQL is a fixed template, every query runs through the shared guard
(app.sql_validator) + the read-only worker (app.worker), and its chart spec/currency is
built with the EXISTING app.answer.build() -- the same shape Ask and saved charts already
use, never forked. Column selection reuses app.suggestions's measure/id-like/aggregation-
word helpers.

A tile's `spec` (kind + the confirmed column name(s) it names) is the only thing carried
from propose() to create(). create() always re-derives the SQL/chart/currency from the
CURRENT catalog via build_tile() -- the same function propose() itself uses -- so nothing
the client sends (beyond a tile's edited title) is ever trusted.
"""
from __future__ import annotations

from . import change, fx, profiling
from .answer import _fmt_number, _norm_sql, build as build_answer
from .suggestions import _agg, _is_id_like, _measures
from .sql_validator import is_valid
from .timeseries import build_sql as _ts_build_sql, prepare as _ts_prepare
from .worker import run_sql

MAX_TILES = 8
TOP5_MAX_DISTINCT = 50


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _label(name: str) -> str:
    return name.replace("_", " ").strip()


def _col_meta(columns: list[dict]) -> dict:
    return {c["name"]: {"unit": c.get("unit", "none"), "currency": c.get("currency"),
                        "confirmed": c.get("confirmed", False)} for c in columns}


def _run(duckdb_path: str, sql: str) -> dict | None:
    ok, _msg = is_valid(sql)
    if not ok:
        return None
    return run_sql(duckdb_path, sql).get("ok")


def _all_null(result: dict) -> bool:
    return not result["rows"] or all(all(v is None for v in r) for r in result["rows"])


def _dedupe_key(tile: dict) -> tuple:
    """UI-3a: a key two tiles share only when they would show the SAME number/breakdown --
    never two tiles that merely touch the same column differently (e.g. Top 5 and Share of
    the same category+measure are intentionally both kept side by side). Same measure+
    aggregation within a kind (two "kpi" tiles on the same column, or two "top5"/"share"
    tiles on the same category+measure) is one dedupe family; everything else (a saved
    "metric", whose SQL is user-written) is deduped only by identical SQL text."""
    spec = tile["spec"]
    kind = spec.get("kind") if isinstance(spec, dict) else None
    if kind == "kpi":
        return ("kpi-total", spec.get("column"))
    if kind in ("top5", "share"):
        return (kind, spec.get("category"), spec.get("measure"))
    if kind == "date":
        return ("date", spec.get("measure"), spec.get("date_column"))
    return ("sql", _norm_sql(tile["sql"]))


def dedupe_tiles(tiles: list[dict]) -> list[dict]:
    """Drop a later tile whose _dedupe_key was already seen -- keeps the first."""
    seen: set[tuple] = set()
    out = []
    for t in tiles:
        key = _dedupe_key(t)
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def kpi_spec(col: str) -> dict:
    return {"kind": "kpi", "column": col}


def metric_spec(metric_id: int) -> dict:
    return {"kind": "metric", "metric_id": metric_id}


def top5_spec(cat: str, measure: str) -> dict:
    return {"kind": "top5", "category": cat, "measure": measure}


def share_spec(cat: str, measure: str) -> dict:
    return {"kind": "share", "category": cat, "measure": measure}


def date_spec(measure: str, date_col: str) -> dict:
    return {"kind": "date", "measure": measure, "date_column": date_col}


def _category_candidates(columns: list[dict], duckdb_path: str) -> list[dict]:
    """Confirmed VARCHAR columns eligible for a Top-5/share tile: not id-like, not a
    personal-name-looking column, no email/phone-looking value, and 2..50 distinct values
    -- the SAME exclusions category-values applies (profiling.is_personal_name /
    profiling._looks_contact), just a higher distinct cap: the catalog's own
    `values_eligible` is capped at 20 for a different feature (C1 sharing)."""
    out = []
    for c in columns:
        if not (c.get("confirmed") and c.get("sql_type") == "VARCHAR"):
            continue
        name = c["name"]
        if _is_id_like(name) or profiling.is_personal_name(name):
            continue
        cq = _q(name)
        res = _run(duckdb_path,
                   f"SELECT DISTINCT {cq} FROM data WHERE {cq} IS NOT NULL "
                   f"LIMIT {TOP5_MAX_DISTINCT + 1}")
        if res is None:
            continue
        vals = [r[0] for r in res["rows"] if r[0] is not None]
        if not (2 <= len(vals) <= TOP5_MAX_DISTINCT):
            continue
        if any(profiling._looks_contact(str(v)) for v in vals):
            continue
        out.append((c, len(vals)))
    out.sort(key=lambda t: (-t[1], t[0].get("ordinal", 0)))
    return [c for c, _ in out]


def build_tile(spec: dict, columns: list[dict], duckdb_path: str,
                metrics: list[dict] | None = None,
                display_currency: str | None = None) -> dict | None:
    """Re-derive exactly one tile's SQL/chart/currency/subtitle from `spec` plus the CURRENT
    catalog (and, for a "metric" tile, the CURRENT saved-metrics list). Returns None if the
    spec no longer names valid confirmed column(s)/metric, the guard rejects the SQL, the
    query fails, or the result is empty/all-NULL/not a single value."""
    by_name = {c["name"]: c for c in columns}
    col_meta = _col_meta(columns)
    kind = spec.get("kind") if isinstance(spec, dict) else None

    if kind == "metric":
        m = next((m for m in (metrics or [])
                  if m["id"] == spec.get("metric_id") and not m["stale"]), None)
        if m is None:
            return None
        sql = m["sql"]
        res = _run(duckdb_path, sql)
        if res is None or len(res["columns"]) != 1 or len(res["rows"]) != 1 \
                or res["rows"][0][0] is None:
            return None
        ans = build_answer(sql, "", res, col_meta, [m], m["name"], display_currency=display_currency)
        return {"title": m["name"], "question": m["name"], "sql": sql, "chart": ans["chart"],
                "sentence": ans["sentence"], "currency": ans["currency"], "subtitle": None}

    if kind == "kpi":
        col = by_name.get(spec.get("column"))
        if not col or not col.get("confirmed") or col.get("unit") not in ("money", "count"):
            return None
        if _agg({"name": col["name"], "unit": col["unit"]}) != "Total":
            return None
        c = _q(col["name"])
        sql = f"SELECT SUM(TRY_CAST({c} AS DOUBLE)) AS total FROM data"
        res = _run(duckdb_path, sql)
        if res is None or _all_null(res):
            return None
        label = f"Total {_label(col['name'])}"
        ans = build_answer(sql, "", res, col_meta, [], label, display_currency=display_currency)
        return {"title": label, "question": f"What is the {label.lower()}?", "sql": sql,
                "chart": ans["chart"], "sentence": ans["sentence"], "currency": ans["currency"],
                "subtitle": None}

    if kind == "top5":
        cat, measure = by_name.get(spec.get("category")), by_name.get(spec.get("measure"))
        if not cat or not measure or not (cat.get("confirmed") and measure.get("confirmed")):
            return None
        if cat.get("sql_type") != "VARCHAR" or _is_id_like(cat["name"]) \
                or profiling.is_personal_name(cat["name"]):
            return None
        agg = _agg({"name": measure["name"], "unit": measure.get("unit", "none")})
        fn = "SUM" if agg == "Total" else "AVG"
        cq, mq = _q(cat["name"]), _q(measure["name"])
        sql = f"SELECT {cq}, {fn}(TRY_CAST({mq} AS DOUBLE)) AS v FROM data GROUP BY {cq} ORDER BY v DESC LIMIT 5"
        res = _run(duckdb_path, sql)
        if res is None or _all_null(res):
            return None
        label = f"Top 5 {_label(cat['name'])} by {agg.lower()} {_label(measure['name'])}"
        ans = build_answer(sql, "", res, col_meta, [], _label(measure["name"]), display_currency=display_currency)
        return {"title": label, "question": label, "sql": sql, "chart": ans["chart"],
                "sentence": ans["sentence"], "currency": ans["currency"], "subtitle": None}

    if kind == "share":
        cat, measure = by_name.get(spec.get("category")), by_name.get(spec.get("measure"))
        if not cat or not measure or not (cat.get("confirmed") and measure.get("confirmed")):
            return None
        if cat.get("sql_type") != "VARCHAR" or _is_id_like(cat["name"]) \
                or profiling.is_personal_name(cat["name"]):
            return None
        # Share-of-total is only honest for an additive (SUM/COUNT) measure -- never an
        # average or a per-unit price (same Total-vs-Average rule as suggestions._agg).
        if _agg({"name": measure["name"], "unit": measure.get("unit", "none")}) != "Total":
            return None
        cq, mq = _q(cat["name"]), _q(measure["name"])
        simple_sql = f"SELECT {cq}, SUM(TRY_CAST({mq} AS DOUBLE)) AS v FROM data GROUP BY {cq} ORDER BY v DESC"
        res = _run(duckdb_path, simple_sql)
        if res is None or not res["rows"]:
            return None
        vals = [r[1] for r in res["rows"] if r[1] is not None]
        if not vals or sum(vals) <= 0:
            return None
        top_name, top_val, total = res["rows"][0][0], vals[0], sum(vals)
        pct = round(top_val / total * 100, 1)
        currency = col_meta[measure["name"]]["currency"] if measure.get("unit") == "money" else None
        total, currency = fx.convert(total, currency, display_currency)
        m_label = _label(measure["name"])
        label = f"Share of total {m_label}"
        sentence = f"{top_name} is {pct}% of total {m_label} ({_fmt_number(total, currency)})."
        # FILTER-FIX: the pie's top-4 + "Other" percentages are computed IN this SQL (a
        # CTE self-join ranks by count-of-greater-values, no window function needed) so a
        # PINNED tile re-running THIS SAME SQL shows the identical breakdown this
        # propose() response shows -- never a Python-only split a re-run would lose.
        pie_sql = (
            f"WITH agg AS (SELECT {cq} AS cat, SUM(TRY_CAST({mq} AS DOUBLE)) AS v "
            f"FROM data GROUP BY {cq}), "
            f"ranked AS (SELECT a.cat AS cat, a.v AS v, COUNT(b.v) AS higher "
            f"FROM agg a LEFT JOIN agg b ON b.v > a.v GROUP BY a.cat, a.v), "
            f"totals AS (SELECT SUM(v) AS t FROM agg) "
            f"SELECT CASE WHEN higher < 4 THEN cat ELSE 'Other' END AS name, "
            f"ROUND(SUM(v) * 100.0 / (SELECT t FROM totals), 1) AS value "
            f"FROM ranked GROUP BY CASE WHEN higher < 4 THEN cat ELSE 'Other' END "
            f"ORDER BY value DESC"
        )
        pie_res = _run(duckdb_path, pie_sql)
        if pie_res is None or not pie_res["rows"]:
            return None
        slices = [{"name": str(n), "value": v} for n, v in pie_res["rows"] if v is not None]
        return {"title": label, "question": label, "sql": pie_sql,
                "chart": {"type": "pie", "label": label, "value": pct, "display": f"{pct}%",
                          "data": slices},
                "sentence": sentence, "currency": None,
                "subtitle": f"Measure: total {m_label} (sum)"}

    if kind == "date":
        measure, date_col = by_name.get(spec.get("measure")), by_name.get(spec.get("date_column"))
        if not measure or not date_col or not (measure.get("confirmed") and date_col.get("confirmed")):
            return None
        if date_col.get("sql_type") != "TIMESTAMP" or not date_col.get("date_format"):
            return None
        if measure.get("unit") not in ("money", "count", "none"):
            return None
        agg = _agg({"name": measure["name"], "unit": measure.get("unit", "none")})
        fn = "sum" if agg == "Total" else "mean"
        sql = _ts_build_sql(date_col["name"], measure["name"], fn, "month")
        res = _run(duckdb_path, sql)
        if res is None or not res["rows"]:
            return None
        try:
            prepared = _ts_prepare(res["rows"], "month")
        except Exception:
            return None
        if len(prepared["values"]) < 2:
            return None
        currency = col_meta[measure["name"]]["currency"] if measure.get("unit") == "money" else None
        values, currency = fx.convert_series(prepared["values"], currency, display_currency)
        data = [{"name": p, "value": v} for p, v in zip(prepared["periods"], values)]
        label = f"{agg} {_label(measure['name'])} by month"
        subtitle = "The last (incomplete) period was excluded." if prepared["dropped_partial"] else None
        # INTERACT-1: the change badge comes from THIS SAME already-run `res` -- no extra query.
        badge = change.badge(sql, res, col_meta)
        return {"title": label, "question": label, "sql": sql,
                "chart": {"type": "line", "x": "period", "y": "value", "data": data},
                "sentence": label, "currency": currency, "subtitle": subtitle, "badge": badge}

    return None


def propose(columns: list[dict], duckdb_path: str, metrics: list[dict] | None = None,
            display_currency: str | None = None) -> dict:
    """Up to MAX_TILES tiles from confirmed columns only, plus one KPI tile per non-stale
    saved metric that returns a single value (listed first). 0 provider calls."""
    confirmed = [c for c in columns if c.get("confirmed")]
    if not confirmed:
        return {"tiles": [], "message": "Confirm your columns' types and units first."}

    specs: list[dict] = [metric_spec(m["id"]) for m in (metrics or []) if not m["stale"]]
    measures = _measures(confirmed)   # money-first, ordinal order, confirmed numeric, not id-like
    # UI-3a: a KPI "Total" tile is only meaningful for an additive measure -- never an
    # id-like column (e.g. CustomerID), which _measures already excludes elsewhere but this
    # KPI path built its own column list and had not applied the same exclusion.
    money_count_cols = sorted(
        [c for c in confirmed if c.get("unit") in ("money", "count") and not _is_id_like(c["name"])],
        key=lambda c: c.get("ordinal", 0))
    for c in money_count_cols[:4]:
        specs.append(kpi_spec(c["name"]))

    date_cols = [c for c in confirmed if c.get("sql_type") == "TIMESTAMP" and c.get("date_format")]
    if measures and date_cols:
        specs.append(date_spec(measures[0]["name"], date_cols[0]["name"]))

    cats = _category_candidates(confirmed, duckdb_path)
    if cats and measures:
        # Top 5 / share rank "which group contributes most" -- prefer an additive (Total)
        # measure (e.g. a plain count) over a rate-like one (e.g. a unit price), which would
        # rank by an average instead and answer a different question. Fall back to the best
        # available measure if none of them are additive.
        total_measures = [m for m in measures
                          if _agg({"name": m["name"], "unit": m.get("unit", "none")}) == "Total"]
        best = total_measures[0] if total_measures else measures[0]
        specs.append(top5_spec(cats[0]["name"], best["name"]))
        specs.append(share_spec(cats[0]["name"], best["name"]))

    tiles = []
    for spec in specs:
        if len(tiles) >= MAX_TILES:
            break
        t = build_tile(spec, confirmed, duckdb_path, metrics, display_currency=display_currency)
        if t is not None:
            tiles.append({**t, "spec": spec})
    return {"tiles": dedupe_tiles(tiles), "message": None}
