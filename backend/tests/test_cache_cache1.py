"""CACHE-1 audit gap-fillers: dedicated tests for the verify bullets not already
covered by test_cache_p3b.py / test_eval_mode_p8.py.

- a changed TYPE mapping (sql_type) invalidates the cache (p3b only tested a unit change);
- an evaluation run does NOT WRITE the cache (p8 proved no read; this proves no write);
- a stored SQL that now fails the guard is dropped and treated as a miss.

Expected values are checked independently of the app's answer logic: provider calls via a
counting stub, and cache-row presence via a direct query on the SqlCache table.
"""
from sqlalchemy import func, select

from app.db import get_sessionmaker
from app.models import SqlCache
from app.settings import settings
from test_cache_p3b import _ask, _counting_plan, _reconfirm
from test_metrics import NET_REVENUE, setup_dataset


def _cache_rows() -> int:
    with get_sessionmaker()() as s:
        return s.execute(select(func.count()).select_from(SqlCache)).scalar_one()


def test_changing_a_type_mapping_invalidates_cache(client, monkeypatch):
    did = setup_dataset(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting_plan(calls, sql=NET_REVENUE, explanation="x"))
    _ask(client, did, "total revenue")                       # miss -> cached
    # Change only the confirmed sql_type of one column (BIGINT -> VARCHAR).
    _reconfirm(client, did,
               lambda c: c.__setitem__("sql_type", "VARCHAR") if c["name"] == "Quantity" else None)
    _ask(client, did, "total revenue")                       # mappings hash changed -> miss
    assert calls["llm"] == 2


def test_evaluation_run_does_not_write_cache(client, monkeypatch):
    monkeypatch.setattr(settings, "eval_mode", True)
    did = setup_dataset(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting_plan(calls, sql=NET_REVENUE, explanation="x"))
    _ask(client, did, "total revenue", use_cache=False)      # evaluation run: bypasses cache
    assert _cache_rows() == 0                                 # nothing was written
    # Independent proof nothing was cached: a normal (non-eval) ask is still a miss.
    monkeypatch.setattr(settings, "eval_mode", False)
    _ask(client, did, "total revenue")
    assert calls["llm"] == 2                                  # a stored row would have made this a hit


def test_stored_sql_that_now_fails_guard_is_dropped_and_missed(client, monkeypatch):
    did = setup_dataset(client)
    calls = {}
    monkeypatch.setattr("app.llm.plan", _counting_plan(calls, sql=NET_REVENUE, explanation="x"))
    _ask(client, did, "total revenue")                       # miss -> cached (1 valid row)
    assert _cache_rows() == 1 and calls["llm"] == 1
    # Corrupt the stored SQL so it now fails the guard (done directly in the catalog).
    with get_sessionmaker()() as s:
        row = s.execute(select(SqlCache)).scalars().one()
        row.sql = "DROP TABLE data"
        s.commit()
    r = _ask(client, did, "total revenue")                   # stale SQL fails guard -> drop -> miss
    assert calls["llm"] == 2 and r["cached"] is False        # treated as a miss (provider called)
    assert r["sql"] == NET_REVENUE                            # re-planned fresh, valid SQL
    assert _cache_rows() == 1                                 # stale row dropped, replaced by the fresh one
