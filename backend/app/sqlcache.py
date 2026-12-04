"""P3b SQL cache helpers: question normalization, the composite key, and the fingerprints
that make the key change when the data, mappings, definitions, versions, clarification
choice or thread change. Only guard-passed, successfully-executed SQL is ever stored
(see workflow); clarifications and failures are not.

Question normalization: lowercase, trim, collapse internal whitespace, strip trailing
punctuation. Nothing fuzzy or semantic.
"""
import hashlib
import json
import re

from sqlalchemy import delete, select

from .models import SqlCache

_WS = re.compile(r"\s+")
_TRAILING = re.compile(r"[\s.?!,;:]+$")


def normalize_question(q: str) -> str:
    return _TRAILING.sub("", _WS.sub(" ", (q or "").strip().lower()))


def _sha(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(b"\x00")
        h.update((p or "").encode("utf-8"))
    return h.hexdigest()


def mappings_hash(columns: list[dict]) -> str:
    """Covers confirmed sql_type, unit, currency and confirmed date format per column."""
    rows = [
        {"name": c["name"], "sql_type": c.get("sql_type"), "unit": c.get("unit"),
         "currency": c.get("currency"), "date_format": c.get("date_format"),
         "confirmed": bool(c.get("confirmed"))}
        for c in columns
    ]
    rows.sort(key=lambda d: d["name"])
    return _sha("m", json.dumps(rows, sort_keys=True, default=str))


def make_content_version(file_hash: str, columns: list[dict]) -> str:
    """Data-file hash + mappings hash. Stored on the Dataset as '<file>:<mappings>'."""
    return f"{file_hash}:{mappings_hash(columns)}"


def file_hash_of(content_version: str | None) -> str:
    return (content_version or "").split(":", 1)[0]


def category_hash(share_category_values: bool, shared: dict[str, list[str]] | None) -> str:
    """C1: fingerprint of the category-sharing setting plus the exact value names that
    would be shared. Appended to content_version so toggling the setting, unticking a
    column, or a change in the shared values invalidates the SQL cache."""
    rows = {k: shared[k] for k in sorted(shared)} if shared else {}
    return _sha("cat", "1" if share_category_values else "0",
                json.dumps(rows, sort_keys=True, default=str))


def definitions_hash(metrics: list[dict], columns: list[dict]) -> str:
    m = json.dumps(
        sorted(({"name": x.get("name"), "sql": x.get("sql"), "currency": x.get("currency")}
                for x in metrics), key=lambda d: (d["name"] or "")),
        sort_keys=True, default=str,
    )
    desc = json.dumps({c["name"]: c.get("description", "") for c in columns}, sort_keys=True)
    return _sha("def", m, desc)


def thread_hash(thread: list[dict]) -> str:
    items = [{"question": x.get("question"), "sql": x.get("sql")} for x in (thread or [])[:3]]
    return _sha("th", json.dumps(items, default=str))


def cache_key(*, project_id, dataset_id, question, content_version, definitions_hash,
              prompt_version, workflow_version, clarification_choice, thread_hash) -> str:
    return _sha(
        "k2", str(project_id), str(dataset_id), normalize_question(question),
        content_version or "", definitions_hash or "", prompt_version, workflow_version,
        clarification_choice or "", thread_hash or "",
    )


def get(session, key: str) -> SqlCache | None:
    return session.execute(select(SqlCache).where(SqlCache.key == key)).scalars().first()


def put(session, key: str, dataset_id: int, sql: str, explanation: str) -> None:
    existing = get(session, key)
    if existing:
        existing.sql, existing.explanation = sql, explanation
    else:
        session.add(SqlCache(key=key, dataset_id=dataset_id, sql=sql, explanation=explanation))


def delete_key(session, key: str) -> None:
    session.execute(delete(SqlCache).where(SqlCache.key == key))
