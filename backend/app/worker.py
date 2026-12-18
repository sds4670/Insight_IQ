"""Run one SQL query in a SEPARATE, read-only subprocess with hard limits.

The parent launches `python -m app.worker_cli`, which opens the dataset's DuckDB
read-only, sets a memory limit, runs the query, and applies result caps
(1,000 rows / 100 columns / 1 MiB). The parent enforces a wall-clock timeout and
kills the child on expiry. Nothing the child does can write to or lock the dataset.
This replaces P2's in-process test-run.
"""

import json
import subprocess
import sys
from pathlib import Path

from .settings import settings

# Directory that contains the `app` package, so `-m app.worker_cli` always resolves.
_PKG_PARENT = str(Path(__file__).resolve().parents[1])

DEFAULT_TIMEOUT_S = 10
DEFAULT_MEM_LIMIT = settings.worker_mem_limit

_CAP_MESSAGES = {
    "too_many_rows": "This result has over 1,000 rows. Please ask a narrower question.",
    "too_many_columns": "This result has over 100 columns. Please ask a narrower question.",
    "result_too_large": "This result is larger than 1 MiB. Please ask a narrower question.",
    "timeout": "The query took too long and was stopped. Please ask a narrower question.",
    "exec": "The query could not run.",
    "no_result": "The query could not run.",
}


def run_sql(
    duckdb_path: str,
    sql: str,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    mem_limit: str = DEFAULT_MEM_LIMIT,
) -> dict:
    """Execute `sql` in a child process. Returns {ok|error|detail|message}."""
    from . import datalock
    req = json.dumps({"path": duckdb_path, "sql": sql, "mem": mem_limit})
    try:
        with datalock.mark_busy(duckdb_path):   # DQ-2: lets a concurrent edit detect us
            proc = subprocess.run(
                [sys.executable, "-m", "app.worker_cli"],
                input=req, text=True, capture_output=True, timeout=timeout_s, cwd=_PKG_PARENT,
            )
    except subprocess.TimeoutExpired:
        return {"error": "timeout", "message": _CAP_MESSAGES["timeout"]}

    out = (proc.stdout or "").strip()
    if not out:
        return {"error": "no_result", "message": _CAP_MESSAGES["no_result"]}
    try:
        res = json.loads(out)
    except Exception:
        return {"error": "no_result", "message": _CAP_MESSAGES["no_result"]}
    if "error" in res:
        res.setdefault("message", _CAP_MESSAGES.get(res["error"], _CAP_MESSAGES["exec"]))
    return res
