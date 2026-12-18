"""DQ-2/DQ-3: a small, dependency-free, portable cross-process marker so a dataset edit can
tell when the Ask worker or an ML job is currently using the same DuckDB file.

Why this exists: DuckDB's own cross-process file lock is NOT reliable here -- on this
platform, once a long-lived process (the API server) has opened a given .duckdb path once,
it can reopen that path again later even while a second process holds it open, with no
error (verified empirically; this is a DuckDB/OS quirk, not a bug in this module). Since the
API process always opens every dataset's file during ingest/confirm long before any edit
happens, relying on DuckDB's own connect-time error would almost never fire in practice.

So: `mark_busy()` is used by the Ask worker (app.worker) and the ML subprocess runner
(app.ml) -- best-effort, never raises, never changes their own behaviour -- to drop a sidecar
`<path>.lock` file, containing `{"ts": <time.time() at write>}`, for the duration of their
subprocess call. `acquire()`/`release()` are used by app.dataedit's preview/apply/reset to
check and hold that same marker exclusively for the duration of an edit.

Staleness is decided from the CONTENT's `ts` field (not filesystem mtime, which is harder to
fake in a test and not meaningfully different) -- no PID check, so this works the same on
Linux (the Docker image) as on Windows. A lock whose `ts` is older than MAX_AGE_SECONDS is
treated as an abandoned lock from a crashed holder and is cleared.
"""
from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path

MAX_AGE_SECONDS = 5 * 60


class Locked(Exception):
    pass


def _lock_path(duckdb_path: str) -> Path:
    return Path(duckdb_path + ".lock")


def _read_ts(lp: Path) -> float | None:
    try:
        return json.loads(lp.read_text(encoding="utf-8")).get("ts")
    except Exception:
        return None


def _write(lp: Path, fd: int) -> None:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time()}))


def acquire(duckdb_path: str) -> None:
    lp = _lock_path(duckdb_path)
    if lp.exists():
        ts = _read_ts(lp)
        age = (time.time() - ts) if ts is not None else MAX_AGE_SECONDS + 1
        if age < MAX_AGE_SECONDS:
            raise Locked()
        lp.unlink(missing_ok=True)   # stale: the previous holder crashed without releasing
    try:
        fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Locked()
    _write(lp, fd)


def release(duckdb_path: str) -> None:
    _lock_path(duckdb_path).unlink(missing_ok=True)


@contextlib.contextmanager
def mark_busy(duckdb_path: str):
    """Best-effort: used by the Ask worker / ML runner. Never raises and never refuses to
    run even if the marker is already held (an edit's exclusive use of acquire() is what
    actually enforces mutual exclusion; this side only advertises "busy" to it)."""
    lp = _lock_path(duckdb_path)
    try:
        fd = os.open(str(lp), os.O_CREAT | os.O_WRONLY | os.O_TRUNC)
        _write(lp, fd)
    except OSError:
        pass
    try:
        yield
    finally:
        try:
            lp.unlink(missing_ok=True)
        except OSError:
            pass
