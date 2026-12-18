"""DQ-2: dataset edit operations.

Physically mutate the `raw` table (the original upload is never touched -- `raw` is already
a working copy created at ingest), then rebuild the typed `data` view -- the same in-process,
direct DuckDB connection ingest/confirm already use (NOT the sandboxed read-only Ask worker).
DuckDB enforces single-writer file locks across processes; opening a second connection while
another process holds one raises, which this module turns into a plain "in use" message.

Every operation is a fixed, server-authored SQL template -- there is no raw SQL from the
user, so this module's own queries do not go through app.sql_validator (that guard exists
for read-only queries that could reach `data`, e.g. from the planner). The one exception:
when a rename updates a saved metric's or pinned chart's SQL text, that rewritten SQL is
re-validated through the shared guard before being accepted, because it will later be run
as an ordinary (guarded) Ask/metric query.

One write runs inside one DuckDB transaction (`con.begin()` / `commit()` / `rollback()`): on
any failure the table is left exactly as it was. User-typed values (find/replace text, a
fill value) are always bound as DuckDB parameters, never concatenated into SQL text.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

from . import profiling
from . import datalock
from .sql_validator import is_valid

OPS = ("rename", "drop", "trim", "delete_duplicates", "delete_missing", "replace", "fill")
LOCK_MESSAGE = "Dataset is in use. Please try again in a moment."
_EDIT_SUFFIX_RE = re.compile(r":edit\d+$")


class EditError(Exception):
    """Plain, owner-facing message."""


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _connect_ro(path: str) -> duckdb.DuckDBPyConnection:
    try:
        return duckdb.connect(path, read_only=True)
    except duckdb.Error:
        raise EditError(LOCK_MESSAGE)


def _connect_rw(path: str) -> duckdb.DuckDBPyConnection:
    try:
        return duckdb.connect(path)
    except duckdb.Error:
        raise EditError(LOCK_MESSAGE)


def _present_pred(col: str) -> str:
    c = _q(col)
    return f"{c} IS NOT NULL AND TRIM({c}) <> ''"


# ---------- column-reference detection + rewrite (used by rename/drop) ----------
def _references_column(sql: str, col: str) -> bool:
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return False
    return any(c.name == col for c in tree.find_all(exp.Column))


def _rewrite_column(sql: str, old: str, new: str) -> tuple[str, bool]:
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return sql, False
    changed = False
    for c in tree.find_all(exp.Column):
        if c.name == old:
            c.set("this", exp.to_identifier(new))
            changed = True
    return (tree.sql(dialect="duckdb") if changed else sql), changed


def plan_rename_references(old: str, new: str, metrics: list[dict], charts: list[dict]):
    """Returns (updated_metrics, updated_charts, blockers). updated_* = [{'id','sql'}] for
    rows whose SQL referenced `old` and was rewritten; blockers = [{'id','kind','label'}]
    for any rewrite that would no longer pass the guard -- nothing is applied in that case."""
    upd_m, upd_c, blockers = [], [], []
    for m in metrics:
        new_sql, changed = _rewrite_column(m["sql"], old, new)
        if not changed:
            continue
        ok, _msg = is_valid(new_sql)
        if ok:
            upd_m.append({"id": m["id"], "sql": new_sql})
        else:
            blockers.append({"id": m["id"], "kind": "metric", "label": m.get("name", f"metric {m['id']}")})
    for c in charts:
        new_sql, changed = _rewrite_column(c["sql"], old, new)
        if not changed:
            continue
        ok, _msg = is_valid(new_sql)
        if ok:
            upd_c.append({"id": c["id"], "sql": new_sql})
        else:
            blockers.append({"id": c["id"], "kind": "chart", "label": c.get("title", f"chart {c['id']}")})
    return upd_m, upd_c, blockers


def find_drop_references(col: str, metrics: list[dict], charts: list[dict]):
    """IDs of metrics/charts whose SQL references `col` -- marked stale at drop time."""
    m_ids = [m["id"] for m in metrics if _references_column(m["sql"], col)]
    c_ids = [c["id"] for c in charts if _references_column(c["sql"], col)]
    return m_ids, c_ids


# ---------- content_version bump ----------
def bump_content_version(base_cv: str | None, new_edit_version: int) -> str:
    base = _EDIT_SUFFIX_RE.sub("", base_cv or "")
    return f"{base}:edit{new_edit_version}"


# ---------- transaction runner ----------
def _run_tx(duckdb_path: str, fn):
    try:
        datalock.acquire(duckdb_path)
    except datalock.Locked:
        raise EditError(LOCK_MESSAGE)
    try:
        con = _connect_rw(duckdb_path)
        try:
            con.begin()
            result = fn(con)
            con.commit()
            return result
        except EditError:
            raise
        except Exception as e:
            try:
                con.rollback()
            except Exception:
                pass
            raise EditError(f"The edit could not be applied: {e}") from e
        finally:
            con.close()
    finally:
        datalock.release(duckdb_path)


def row_count(duckdb_path: str) -> int:
    con = _connect_ro(duckdb_path)
    try:
        return con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
    finally:
        con.close()


# ---------- preview (read-only; no write) ----------
def preview(duckdb_path: str, op: str, *, column: str | None = None, new_name: str | None = None,
            find: str | None = None, case_sensitive: bool = True, fill_value: str | None = None,
            all_columns: list[str] | None = None) -> dict:
    try:
        datalock.acquire(duckdb_path)
    except datalock.Locked:
        raise EditError(LOCK_MESSAGE)
    try:
        con = _connect_ro(duckdb_path)
    except EditError:
        datalock.release(duckdb_path)
        raise
    try:
        n = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        if op == "drop" and len(con.execute("DESCRIBE raw").fetchall()) <= 1:
            raise EditError("This dataset has only one column left, so it cannot be dropped.")
        if op in ("rename", "drop"):
            return {"rows_affected": n, "columns_affected": 1}
        if op == "trim":
            c = _q(column)
            cnt = con.execute(
                f"SELECT COUNT(*) FROM raw WHERE {c} IS NOT NULL AND TRIM({c}) <> {c}").fetchone()[0]
            return {"rows_affected": cnt, "columns_affected": 1}
        if op == "delete_duplicates":
            cols = ", ".join(_q(c) for c in (all_columns or []))
            dup = con.execute(
                f"WITH g AS (SELECT COUNT(*) AS n FROM raw GROUP BY {cols}) "
                f"SELECT COALESCE(SUM(CASE WHEN n>1 THEN n-1 ELSE 0 END), 0) FROM g"
            ).fetchone()[0]
            return {"rows_affected": int(dup), "columns_affected": 0}
        if op == "delete_missing":
            cnt = con.execute(f"SELECT COUNT(*) FROM raw WHERE NOT ({_present_pred(column)})").fetchone()[0]
            return {"rows_affected": cnt, "columns_affected": 0}
        if op == "replace":
            c = _q(column)
            pred = f"{c} = ?" if case_sensitive else f"LOWER({c}) = LOWER(?)"
            cnt = con.execute(f"SELECT COUNT(*) FROM raw WHERE {pred}", [find]).fetchone()[0]
            return {"rows_affected": cnt, "columns_affected": 1}
        if op == "fill":
            cnt = con.execute(f"SELECT COUNT(*) FROM raw WHERE NOT ({_present_pred(column)})").fetchone()[0]
            return {"rows_affected": cnt, "columns_affected": 1}
        raise EditError(f"Unknown operation: {op}")
    finally:
        con.close()
        datalock.release(duckdb_path)


# ---------- apply (one transaction each) ----------
def apply_rename(duckdb_path: str, old: str, new: str, confirmed_columns: list[dict]) -> int:
    def work(con):
        con.execute(f"ALTER TABLE raw RENAME COLUMN {_q(old)} TO {_q(new)}")
        cols = [{**c, "name": new if c["name"] == old else c["name"]} for c in confirmed_columns]
        profiling.rebuild_typed_view(duckdb_path, cols, con=con)
        return con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
    return _run_tx(duckdb_path, work)


def apply_drop(duckdb_path: str, col: str, remaining_columns: list[dict]) -> int:
    def work(con):
        con.execute(f"ALTER TABLE raw DROP COLUMN {_q(col)}")
        profiling.rebuild_typed_view(duckdb_path, remaining_columns, con=con)
        return con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
    return _run_tx(duckdb_path, work)


def apply_trim(duckdb_path: str, col: str) -> int:
    c = _q(col)

    def work(con):
        before = con.execute(
            f"SELECT COUNT(*) FROM raw WHERE {c} IS NOT NULL AND TRIM({c}) <> {c}").fetchone()[0]
        con.execute(f"UPDATE raw SET {c} = TRIM({c}) WHERE {c} IS NOT NULL AND TRIM({c}) <> {c}")
        return before
    return _run_tx(duckdb_path, work)


def apply_delete_duplicates(duckdb_path: str, all_columns: list[str]) -> tuple[int, int]:
    cols = ", ".join(_q(c) for c in all_columns)

    def work(con):
        before = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        con.execute(
            "CREATE OR REPLACE TABLE raw AS "
            "SELECT * EXCLUDE (__rn, __rid) FROM ("
            f"  SELECT *, ROW_NUMBER() OVER (PARTITION BY {cols} ORDER BY rowid) AS __rn, "
            "          rowid AS __rid FROM raw"
            ") WHERE __rn = 1 ORDER BY __rid"
        )
        after = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        return before, after
    return _run_tx(duckdb_path, work)


def apply_delete_missing(duckdb_path: str, col: str) -> tuple[int, int]:
    pred = _present_pred(col)

    def work(con):
        before = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        con.execute(f"DELETE FROM raw WHERE NOT ({pred})")
        after = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        return before - after, after
    return _run_tx(duckdb_path, work)


def apply_replace(duckdb_path: str, col: str, find: str, replace_to: str, case_sensitive: bool) -> int:
    c = _q(col)
    pred = f"{c} = ?" if case_sensitive else f"LOWER({c}) = LOWER(?)"

    def work(con):
        before = con.execute(f"SELECT COUNT(*) FROM raw WHERE {pred}", [find]).fetchone()[0]
        con.execute(f"UPDATE raw SET {c} = ? WHERE {pred}", [replace_to, find])
        return before
    return _run_tx(duckdb_path, work)


def apply_fill(duckdb_path: str, col: str, fill_value: str) -> int:
    pred = _present_pred(col)
    c = _q(col)

    def work(con):
        before = con.execute(f"SELECT COUNT(*) FROM raw WHERE NOT ({pred})").fetchone()[0]
        con.execute(f"UPDATE raw SET {c} = ? WHERE NOT ({pred})", [fill_value])
        return before
    return _run_tx(duckdb_path, work)


# ---------- pristine snapshot + reset ----------
def snapshot_file_if_first_edit(duckdb_path: str, pristine_path: str | None) -> str:
    """Call before the first edit only (pristine_path is falsy). CHECKPOINTs and closes the
    connection first, then copies to a temp name and renames onto the final path, so a crash
    never leaves a half-written pristine copy. The caller (api.py) owns the JSON metadata
    snapshot (row_count, content_version, catalog column fields) -- this module only ever
    touches the DuckDB file."""
    if pristine_path and Path(pristine_path).exists():
        return pristine_path
    con = _connect_rw(duckdb_path)
    try:
        con.execute("CHECKPOINT")
    finally:
        con.close()
    final = duckdb_path + ".pristine"
    tmp = final + ".tmp"
    shutil.copy2(duckdb_path, tmp)
    os.replace(tmp, final)
    return final


def reset_to_pristine(duckdb_path: str, pristine_path: str | None) -> dict:
    if not pristine_path or not Path(pristine_path).exists():
        raise EditError("No original copy is available to reset to.")
    try:
        datalock.acquire(duckdb_path)
    except datalock.Locked:
        raise EditError(LOCK_MESSAGE)
    try:
        con = _connect_rw(duckdb_path)
        try:
            con.execute("CHECKPOINT")
        finally:
            con.close()
        tmp = duckdb_path + ".reset.tmp"
        shutil.copy2(pristine_path, tmp)
        os.replace(tmp, duckdb_path)
        con2 = _connect_ro(duckdb_path)
        try:
            n = con2.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        finally:
            con2.close()
        return {"row_count": n}
    finally:
        datalock.release(duckdb_path)
