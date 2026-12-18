"""P4: reopen a saved chart by re-running the guard and re-executing its SQL on the
current data. No result rows are ever stored; every number shown comes from this
re-execution. Shared by the reopen endpoint and the PDF builder."""
import hashlib
import json

from . import answer as answer_mod, change, fx, timeseries, worker
from .sql_validator import is_valid

GUARD_REFUSED = "This chart's saved query is no longer allowed, so it can't be reopened."
EXEC_REFUSED = "This chart's saved query could not run on the current data."
DATA_CHANGED = "Data changed since this chart was saved"


def short_hash(content_version: str | None) -> str:
    """A stable 12-char id of the full content version (changes if types, mappings, the
    data file, or the category-sharing setting change)."""
    return hashlib.sha256((content_version or "").encode("utf-8")).hexdigest()[:12]


def _col_meta(cols) -> dict:
    return {c.name: {"unit": c.unit, "currency": c.currency, "confirmed": c.confirmed}
            for c in cols}


def render(chart, dataset, cols, metrics, sql_override: str | None = None,
           display_currency: str | None = None) -> dict:
    """Return everything needed to show or print the chart, recomputed now. Keys:
    title, question, sql, metric_name, metric_description, explanation, prompt_version,
    workflow_version, saved_hash, current_hash, data_changed, and either refused (str)
    or {sentence, chart, currency}. `sql_override` (dashboard filters) runs in place of
    chart.sql, but the reported "sql" stays chart.sql -- a filter never looks like a
    change to the saved chart's own definition."""
    run_sql = sql_override or chart.sql
    saved_cv, current_cv = chart.content_version, dataset.content_version
    base = {
        "title": chart.title, "question": chart.question, "sql": chart.sql,
        "explanation": chart.explanation or "",
        "prompt_version": chart.prompt_version, "workflow_version": chart.workflow_version,
        "saved_hash": short_hash(saved_cv), "current_hash": short_hash(current_cv),
        "data_changed": saved_cv != current_cv,
        "metric_name": chart.matched_metric,
        "metric_description": None,
    }
    if chart.matched_metric:
        m = next((x for x in metrics if x.name == chart.matched_metric), None)
        base["metric_description"] = m.description if m else None

    ok, _ = is_valid(run_sql)
    if not ok:
        return {**base, "refused": GUARD_REFUSED, "badge": None}
    col_meta = _col_meta(cols)
    res = worker.run_sql(dataset.duckdb_path, run_sql)
    if "ok" not in res:
        return {**base, "refused": EXEC_REFUSED, "badge": None}
    result = res["ok"]
    rows = result.get("rows") or []
    # INTERACT-1: the badge is derived from THIS SAME already-executed result -- never a
    # second query -- so it costs nothing extra over the existing chart render.
    badge = change.badge(run_sql, result, col_meta)
    if not rows or all(all(v is None for v in r) for r in rows):
        return {**base, "sentence": "No rows matched that question.",
                "chart": {"type": "none"}, "currency": None, "badge": badge}
    # FILTER-FIX: a "pie" chart (currently only the AutoDash share tile) has no generic
    # row-shape inference in answer_mod.build -- a 2-column {name, value} result looks
    # identical to a plain bar chart otherwise. The saved chart_spec's "type" is the one
    # thing here trusted from storage (a presentation label, not data): every value is
    # still freshly computed from THIS SAME re-executed result, never a stored row.
    try:
        stored_type = json.loads(chart.chart_spec or "{}").get("type")
    except Exception:
        stored_type = None
    if stored_type == "pie" and len(result.get("columns") or []) == 2:
        data = [{"name": str(r[0]), "value": r[1]} for r in rows if r[1] is not None]
        top = data[0] if data else None
        sentence = f"{top['name']} is {top['value']}% of the total." if top else "No rows matched that question."
        return {**base, "sentence": sentence, "chart": {"type": "pie", "data": data},
                "currency": None, "badge": badge}
    # FILTER-FIX-2: a date-series tile's result has 3 columns (period, value, maxd) --
    # answer_mod.build's generic "series" inference picks the LAST column as the chart
    # value, which is maxd (an internal bookkeeping column), not value. change.detect()
    # already round-trips the EXACT SQL shape timeseries.build_sql produces, so reuse it
    # to read the real period/value columns the same way the AutoDash review screen does
    # (timeseries.prepare, dropping an incomplete trailing period) -- no extra query, since
    # `rows` here is the one result already fetched above. Detect against the chart's own
    # saved SQL (its *shape*, unaffected by a dashboard filter), not `run_sql`: a filter
    # rewrites the base table reference into a subquery, which no longer matches the
    # exact-shape regex even though the 3-column (period, value, maxd) result is the same.
    ts_info = change.detect(chart.sql)
    if ts_info is not None:
        try:
            prepared = timeseries.prepare(rows, ts_info["period"])
        except Exception:
            prepared = None
        if prepared is not None and prepared["values"]:
            data = [{"name": p, "value": v} for p, v in zip(prepared["periods"], prepared["values"])]
            meta = col_meta.get(ts_info["num_col"]) or {}
            currency = meta.get("currency") if ts_info["fn"] == "SUM" and meta.get("unit") == "money" else None
            if currency and display_currency:
                values, currency = fx.convert_series(prepared["values"], currency, display_currency)
                data = [{"name": p, "value": v} for p, v in zip(prepared["periods"], values)]
            value_label = answer_mod._humanize(ts_info["num_col"])
            first, last = data[0], data[-1]
            sentence = (
                f"{value_label} by period: {first['name']} {answer_mod._fmt_number(first['value'], currency)} "
                f"to {last['name']} {answer_mod._fmt_number(last['value'], currency)}."
            )
            return {**base, "sentence": sentence,
                    "chart": {"type": "line", "x": "period", "y": "value", "data": data},
                    "currency": currency, "badge": badge}
    saved = [{"name": m.name, "sql": m.sql, "currency": m.currency} for m in metrics]
    ans = answer_mod.build(run_sql, chart.explanation or "", result, col_meta,
                           saved, chart.matched_metric, display_currency=display_currency)
    return {**base, "sentence": ans["sentence"], "chart": ans["chart"],
            "currency": ans["currency"], "badge": badge}


def spec_json(chart_spec: dict) -> str:
    return json.dumps(chart_spec or {"type": "none"}, default=str)
