"""P5a job orchestration: start a background ML run (separate subprocess), poll its
status, and read back a saved result card without retraining. The catalog row tracks
status; the full result card lives in result.json in the experiment dir.

DQ-3: a prediction trains on the CURRENT dataset data (after edits/resets, the same data
Ask sees), not a static copy of the original upload. Right before the subprocess runs,
`export_current_csv` reads the typed `data` view through a read-only connection and writes
it to a temp CSV; the temp file is always removed afterwards (success, failure, or timeout).
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import duckdb
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from . import datalock
from .models import MlExperiment
from .settings import settings

_PKG_PARENT = Path(__file__).resolve().parents[1]   # the `backend` dir
TIMEOUT_S = 120
TASKS = ("regression", "classification")

# Count of worker subprocesses actually launched (a test asserts reopen adds none).
TRAININGS = {"n": 0}


def data_root() -> Path:
    return Path(settings.catalog_path).parent


def exp_dir(exp_id: int) -> Path:
    return data_root() / "ml" / str(exp_id)


def export_current_csv(duckdb_path: str) -> str:
    """Export the live typed `data` view (post-edit, post-confirm -- the same data Ask
    queries) to a fresh temp CSV via a read-only connection. The caller deletes it."""
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        escaped = path.replace("'", "''")
        con.execute(f"COPY (SELECT * FROM data) TO '{escaped}' (HEADER, DELIMITER ',')")
    finally:
        con.close()
    return path


def result_card(exp_id: int) -> dict | None:
    rp = exp_dir(exp_id) / "result.json"
    if rp.exists():
        return json.loads(rp.read_text(encoding="utf-8"))
    return None


def _update(exp_id: int, status: str, verdict: str | None, error: str | None) -> None:
    engine = create_engine(f"sqlite:///{settings.catalog_path}")
    try:
        with sessionmaker(bind=engine)() as s:
            e = s.get(MlExperiment, exp_id)
            if e is not None:
                e.status, e.verdict, e.error = status, verdict, error
                s.commit()
    finally:
        engine.dispose()


def _plain_worker_error(raw: str) -> str:
    """The worker subprocess's one-line stdout is `{"ok": false, "error": "<Type>: <msg>"}`
    on failure -- never show that raw JSON (or a bare exception type) to the user. Extract
    the inner message and translate the one case we expect in normal use into a plain
    sentence; anything else falls back to a generic, still-plain message."""
    from . import ml_worker_cli as cli
    try:
        inner = json.loads(raw).get("error", raw)
    except Exception:
        inner = raw
    if "dataset too large for a single run" in inner:
        return (f"This dataset is too large to train on in one run (limit: "
                f"{cli.MAX_ROWS:,} rows / {cli.MAX_FEATURES} columns).")
    return "The run failed."


def _run(exp_id: int, job: dict, timeout: int) -> None:
    status, verdict, error = "done", None, None
    TRAININGS["n"] += 1
    duckdb_path = job.pop("duckdb_path", None)
    csv_path = None
    try:
        if duckdb_path:
            with datalock.mark_busy(duckdb_path):
                csv_path = export_current_csv(duckdb_path)
            job = {**job, "csv_path": csv_path}
        proc = subprocess.run(
            [sys.executable, "-m", "app.ml_worker_cli"],
            input=json.dumps(job), capture_output=True, text=True,
            timeout=timeout, cwd=str(_PKG_PARENT),
        )
        card = result_card(exp_id)
        if proc.returncode == 0 and card is not None:
            verdict = card.get("verdict")
        else:
            status = "failed"
            raw = (proc.stdout or proc.stderr or "").strip()
            error = _plain_worker_error(raw) if raw else "The run failed."
    except subprocess.TimeoutExpired:
        status, error = "failed", "The run timed out."
    except Exception:  # noqa: BLE001
        status, error = "failed", "The run failed."
    finally:
        if csv_path:
            try:
                os.remove(csv_path)
            except OSError:
                pass
    _update(exp_id, status, verdict, error)


def run_series_job(job: dict, timeout: int = TIMEOUT_S) -> dict:
    """EXT-1: run a forecast/anomaly job in the isolated ML subprocess (keeps sklearn out of
    the API process) and return its parsed result. Raises RuntimeError on failure/timeout."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "app.ml_worker_cli"],
            input=json.dumps(job), capture_output=True, text=True,
            timeout=timeout, cwd=str(_PKG_PARENT),
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("The analysis timed out.")
    out = {}
    if proc.stdout:
        try:
            out = json.loads(proc.stdout.strip().splitlines()[-1])
        except ValueError:
            out = {}
    if proc.returncode != 0 or not out.get("ok"):
        raise RuntimeError(out.get("error") or (proc.stderr or "analysis failed").strip()[:200])
    return out["result"]


def start(exp_id: int, job: dict, timeout: int = TIMEOUT_S, block: bool = False) -> None:
    """Launch the worker. Background thread by default; block=True waits (used by tests)."""
    if block:
        _run(exp_id, job, timeout)
    else:
        threading.Thread(target=_run, args=(exp_id, job, timeout), daemon=True).start()
