"""P4: reopen a saved chart by re-running the guard and re-executing its SQL on the
current data. No result rows are ever stored; every number shown comes from this
re-execution. Shared by the reopen endpoint and the PDF builder."""
import hashlib
import json

from . import answer as answer_mod, worker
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


def render(chart, dataset, cols, metrics) -> dict:
    """Return everything needed to show or print the chart, recomputed now. Keys:
    title, question, sql, metric_name, metric_description, explanation, prompt_version,
    workflow_version, saved_hash, current_hash, data_changed, and either refused (str)
    or {sentence, chart, currency}."""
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

    ok, _ = is_valid(chart.sql)
    if not ok:
        return {**base, "refused": GUARD_REFUSED}
    res = worker.run_sql(dataset.duckdb_path, chart.sql)
    if "ok" not in res:
        return {**base, "refused": EXEC_REFUSED}
    result = res["ok"]
    rows = result.get("rows") or []
    if not rows or all(all(v is None for v in r) for r in rows):
        return {**base, "sentence": "No rows matched that question.",
                "chart": {"type": "none"}, "currency": None}
    saved = [{"name": m.name, "sql": m.sql, "currency": m.currency} for m in metrics]
    ans = answer_mod.build(chart.sql, chart.explanation or "", result, _col_meta(cols),
                           saved, chart.matched_metric)
    return {**base, "sentence": ans["sentence"], "chart": ans["chart"],
            "currency": ans["currency"]}


def spec_json(chart_spec: dict) -> str:
    return json.dumps(chart_spec or {"type": "none"}, default=str)
