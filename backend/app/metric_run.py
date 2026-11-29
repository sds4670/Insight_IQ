"""Run a metric's SQL for verification, via the separate read-only worker process.

P3a replaces the earlier in-process DuckDB call with worker.run_sql: a metric can
never write to, lock, overrun, or hang the dataset. The SQL is validated first.
"""

from . import worker
from .sql_validator import validate


class MetricRunError(RuntimeError):
    """Raised with a plain-English message when a metric cannot run."""


def run_metric(duckdb_path: str, sql: str) -> dict:
    """Validate then execute `sql` in the worker. Returns {columns, rows}."""
    validate(sql)
    res = worker.run_sql(duckdb_path, sql)
    if "ok" in res:
        return res["ok"]
    raise MetricRunError(res.get("message", "The query could not run."))
