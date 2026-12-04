"""P5a job orchestration: start a background ML run (separate subprocess), poll its
status, and read back a saved result card without retraining. The catalog row tracks
status; the full result card lives in result.json in the experiment dir."""
import json
import subprocess
import sys
import threading
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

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


def uploaded_csv(duckdb_path: str) -> str:
    token = Path(duckdb_path).stem
    return str(data_root() / "uploads" / f"{token}.csv")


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


def _run(exp_id: int, job: dict, timeout: int) -> None:
    status, verdict, error = "done", None, None
    TRAININGS["n"] += 1
    try:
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
            error = (proc.stderr or proc.stdout or "training failed").strip()[:300]
    except subprocess.TimeoutExpired:
        status, error = "failed", "The run timed out."
    except Exception as e:  # noqa: BLE001
        status, error = "failed", f"{type(e).__name__}"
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
