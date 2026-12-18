"""LangGraph Ask workflow (version bounded-repair-v3).

retrieve (P2 top-6) -> plan -> guard -> execute, with bounded repair (<= 2 attempts,
only bounded error feedback, the failed SQL never resent) on guard/exec failure,
then chart + answer. A saved metric named exactly in the question is returned
unchanged. Version strings are stored with every answer.

P3b: run_ask first checks the SQL cache (0 LLM calls on a hit; the cached SQL is
re-guarded and re-executed on current data). Follow-up turns and a clarification choice
are threaded into the planner. A provider limit error is surfaced verbatim with no retry.
"""

import re
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from . import answer as answer_mod
from . import embeddings, llm, sqlcache, worker
from .db import get_sessionmaker
from .models import Project
from .prompts import PROMPT_VERSION
from .sql_validator import is_valid

WORKFLOW_VERSION = "bounded-repair-v3"
MAX_REPAIRS = 2
_VERSIONS = {"prompt": PROMPT_VERSION, "workflow": WORKFLOW_VERSION}

# Shown when a query returns only NULLs (after one bounded repair). It is a normal
# terminal answer, not an error: the SQL is included so the owner can see it.
ALL_NULL_MESSAGE = (
    "The result was empty. Either no rows matched, or a column couldn't be read as expected."
)


def _all_null(result: dict | None) -> bool:
    rows = (result or {}).get("rows")
    return bool(rows) and all(all(v is None for v in row) for row in rows)

# Words that signal a different filter/period/grouping than a bare saved metric.
_QUALIFIER = re.compile(
    r"\b(by|per|each|in|for|where|filter|last|this|previous|top|bottom|month|year|"
    r"week|day|quarter|country|since|before|after|between|over|under|above|below)\b",
    re.I,
)


class AskState(TypedDict, total=False):
    dataset_id: int
    question: str
    columns: list
    row_count: int
    duckdb_path: str
    saved_metrics: list
    retrieval: bool
    retrieved_docs: list
    thread: list
    categories: list
    clarification_choice: Any
    sql: Any
    clarification: Any
    choices: Any
    explanation: str
    matched_metric: Any
    result: dict
    error: str
    attempts: int
    used_sqls: list
    all_null_seen: bool
    null_tried: bool
    last_sql: Any
    answer_message: str
    answer: dict
    display_currency: Any


def _bounded(text: str, n: int = 200) -> str:
    return (text or "")[:n]


def _col_meta(columns: list) -> dict:
    return {
        c["name"]: {"unit": c.get("unit", "none"), "currency": c.get("currency"),
                    "confirmed": c.get("confirmed", False),
                    "sql_type": c.get("sql_type"), "date_format": c.get("date_format")}
        for c in columns
    }


def _match_metric(question: str, metrics: list) -> dict | None:
    q = question.strip().lower()
    for m in metrics:
        name = m["name"].strip().lower()
        if name and name in q and not _QUALIFIER.search(q.replace(name, " ")):
            return m
    return None


def _plain(message: str, clarification: str | None = None, choices: Any = None) -> dict:
    return {
        "sentence": message, "chart": {"type": "none"}, "sql": None,
        "explanation": "", "currency": None, "clarification": clarification,
        "choices": choices or None, "versions": _VERSIONS,
    }


def _plain_sql(message: str, sql: str | None) -> dict:
    """A plain terminal answer that still shows the SQL (used for the all-NULL case)."""
    return {
        "sentence": message, "chart": {"type": "none"}, "sql": sql,
        "explanation": "", "currency": None, "clarification": None,
        "choices": None, "versions": _VERSIONS,
    }


# ---------- nodes ----------
def n_retrieve(state: AskState) -> dict:
    # Eval retrieval-off removes ONLY the top-6 retrieved docs. The full column list and
    # the exact-saved-metric-name rule (n_plan) are unaffected.
    if not state.get("retrieval", True):
        return {"retrieved_docs": [], "attempts": 0, "used_sqls": [], "error": ""}
    r = embeddings.retrieve(state["dataset_id"], state["question"], 6)
    return {"retrieved_docs": r.get("docs", []), "attempts": 0, "used_sqls": [], "error": ""}


def n_plan(state: AskState) -> dict:
    mm = _match_metric(state["question"], state["saved_metrics"])
    if mm:
        return {"sql": mm["sql"], "clarification": None,
                "explanation": f"Saved metric '{mm['name']}', returned unchanged.",
                "matched_metric": mm["name"], "used_sqls": [mm["sql"]]}
    try:
        p = llm.plan(state["question"], state["columns"], state["row_count"],
                     state["retrieved_docs"], thread=state.get("thread"),
                     clarification_choice=state.get("clarification_choice"))
    except llm.ProviderError as e:
        # ProviderLimitError is a ProviderError whose message is the exact limit text;
        # routing to answer with no repair keeps it at exactly one provider call.
        return {"error": "provider", "answer_message": str(e), "sql": None}
    used = list(state.get("used_sqls", []))
    if p["sql"]:
        used.append(p["sql"])
    return {"sql": p["sql"], "clarification": p["clarification"], "choices": p.get("choices"),
            "explanation": p["explanation"], "used_sqls": used}


def n_guard(state: AskState) -> dict:
    ok, msg = is_valid(state["sql"])
    return {"error": "" if ok else f"guard: {msg}"}


def n_execute(state: AskState) -> dict:
    res = worker.run_sql(state["duckdb_path"], state["sql"])
    if "ok" in res:
        result = res["ok"]
        if _all_null(result):  # soft failure: one bounded repair, then a plain message
            return {"result": result, "error": "all_null",
                    "all_null_seen": True, "last_sql": state["sql"]}
        return {"result": result, "error": ""}
    return {"error": f"exec: {res.get('message', 'the query could not run')}"}


def n_repair(state: AskState) -> dict:
    attempts = state.get("attempts", 0) + 1
    if state.get("error") == "all_null":
        feedback = (
            f"{state['question']}\n\nThe previous result was all NULL; check column types "
            "and date format metadata (parse a text date with TRY_STRPTIME in the tagged "
            "day/month order; a TIMESTAMP column is already parsed, do not re-parse it).\n"
            "Return corrected SQL and do NOT repeat the previous query."
        )
        extra = {"null_tried": True}
    else:
        feedback = (
            f"{state['question']}\n\nThe previous SQL failed with: "
            f"{_bounded(state.get('error', ''))}\nReturn corrected SQL and do NOT repeat "
            "the previous query."
        )
        extra = {}
    try:
        p = llm.plan(feedback, state["columns"], state["row_count"], state["retrieved_docs"],
                     thread=state.get("thread"),
                     clarification_choice=state.get("clarification_choice"))
    except llm.ProviderError as e:
        return {"attempts": attempts, "error": "provider", "answer_message": str(e),
                "sql": None, **extra}
    new_sql = p["sql"]
    used = list(state.get("used_sqls", []))
    if not new_sql or new_sql in used:  # never resend a failed query
        return {"attempts": attempts, "sql": None, "clarification": p.get("clarification"),
                "explanation": p.get("explanation", ""), "error": "repair-exhausted", **extra}
    used.append(new_sql)
    return {"attempts": attempts, "sql": new_sql, "clarification": p["clarification"],
            "explanation": p["explanation"], "used_sqls": used, "error": "", **extra}


def n_answer(state: AskState) -> dict:
    if state.get("answer_message"):
        return {"answer": _plain(state["answer_message"])}
    result = state.get("result")
    good = bool(state.get("sql")) and bool(result) and not _all_null(result) \
        and not state.get("error")
    if good:
        ans = answer_mod.build(
            state["sql"], state.get("explanation", ""), result,
            _col_meta(state["columns"]), state["saved_metrics"], state.get("matched_metric"),
            state.get("categories"), display_currency=state.get("display_currency"),
        )
        ans["clarification"] = None
        ans["choices"] = None
        ans["versions"] = _VERSIONS
        ans["matched_metric"] = state.get("matched_metric")  # P4: stored when a chart is saved
        ans["cacheable"] = True  # only guard-passed, successfully-executed SQL is cached
        return {"answer": ans}
    if state.get("all_null_seen"):  # all-NULL after the one bounded repair
        return {"answer": _plain_sql(ALL_NULL_MESSAGE, state.get("sql") or state.get("last_sql"))}
    if not state.get("sql"):
        clar = state.get("clarification") or "Could you rephrase your question?"
        return {"answer": _plain(clar, clarification=clar, choices=state.get("choices"))}
    return {"answer": _plain("That question could not be answered after retries.")}


# ---------- routing ----------
def _after_plan(state: AskState) -> str:
    if state.get("answer_message") or not state.get("sql"):
        return "answer"
    return "guard"


def _after_guard(state: AskState) -> str:
    if not state.get("error"):
        return "execute"
    return "repair" if state.get("attempts", 0) < MAX_REPAIRS else "answer"


def _after_execute(state: AskState) -> str:
    err = state.get("error")
    if not err:
        return "answer"
    if err == "all_null":  # exactly one bounded repair for an all-NULL result
        if state.get("attempts", 0) < MAX_REPAIRS and not state.get("null_tried"):
            return "repair"
        return "answer"
    return "repair" if state.get("attempts", 0) < MAX_REPAIRS else "answer"


def _after_repair(state: AskState) -> str:
    return "guard" if state.get("sql") else "answer"


def _build_app():
    g = StateGraph(AskState)
    g.add_node("retrieve", n_retrieve)
    g.add_node("plan", n_plan)
    g.add_node("guard", n_guard)
    g.add_node("execute", n_execute)
    g.add_node("repair", n_repair)
    g.add_node("answer", n_answer)
    g.set_entry_point("retrieve")
    g.add_edge("retrieve", "plan")
    g.add_conditional_edges("plan", _after_plan, {"guard": "guard", "answer": "answer"})
    g.add_conditional_edges("guard", _after_guard,
                            {"execute": "execute", "repair": "repair", "answer": "answer"})
    g.add_conditional_edges("execute", _after_execute, {"answer": "answer", "repair": "repair"})
    g.add_conditional_edges("repair", _after_repair, {"guard": "guard", "answer": "answer"})
    g.add_edge("answer", END)
    return g.compile()


_APP = _build_app()


def _answer_from_sql(sql: str, explanation: str, columns: list, saved_metrics: list,
                     duckdb_path: str, categories: list | None = None,
                     display_currency: str | None = None) -> dict | None:
    """Build an answer from cached SQL by re-guarding and re-executing on current data.
    Returns None if the SQL no longer passes the guard or fails to execute (caller then
    deletes the entry and treats it as a miss). No provider call is made."""
    ok, _ = is_valid(sql)
    if not ok:
        return None
    res = worker.run_sql(duckdb_path, sql)
    if "ok" not in res:
        return None
    result = res["ok"]
    if _all_null(result):
        return _plain_sql(ALL_NULL_MESSAGE, sql)
    ans = answer_mod.build(sql, explanation, result, _col_meta(columns), saved_metrics, None,
                           categories, display_currency=display_currency)
    ans["clarification"] = None
    ans["choices"] = None
    ans["versions"] = _VERSIONS
    ans["matched_metric"] = None
    return ans


def run_ask(dataset_id: int, question: str, columns: list, row_count: int,
            duckdb_path: str, saved_metrics: list, *, project_id: int = 0,
            content_version: str | None = None, thread: list | None = None,
            clarification_choice: str | None = None, retrieval: bool = True,
            bypass_cache: bool = False, eval_fields: bool = False,
            categories: list | None = None) -> dict:
    thread = (thread or [])[:3]
    key = sqlcache.cache_key(
        project_id=project_id, dataset_id=dataset_id, question=question,
        content_version=content_version,
        definitions_hash=sqlcache.definitions_hash(saved_metrics, columns),
        prompt_version=PROMPT_VERSION, workflow_version=WORKFLOW_VERSION,
        clarification_choice=clarification_choice or "",
        thread_hash=sqlcache.thread_hash(thread),
    )
    Session = get_sessionmaker()
    display_currency = None
    if project_id:
        with Session() as s:
            p = s.get(Project, project_id)
            display_currency = p.display_currency if p else None
    if not bypass_cache:
        with Session() as s:
            entry = sqlcache.get(s, key)
            if entry is not None:
                ans = _answer_from_sql(entry.sql, entry.explanation, columns, saved_metrics,
                                       duckdb_path, categories, display_currency=display_currency)
                if ans is not None:
                    ans["cached"] = True
                    return ans
                sqlcache.delete_key(s, key)  # cached SQL no longer valid -> drop it, treat as miss
                s.commit()

    state: AskState = {
        "dataset_id": dataset_id, "question": question, "columns": columns,
        "row_count": row_count, "duckdb_path": duckdb_path, "saved_metrics": saved_metrics,
        "retrieval": retrieval, "thread": thread, "clarification_choice": clarification_choice,
        "categories": categories or [], "display_currency": display_currency,
    }
    final = _APP.invoke(state)
    ans = final["answer"]
    if ans.pop("cacheable", False) and ans.get("sql") and not bypass_cache:
        with Session() as s:
            sqlcache.put(s, key, dataset_id, ans["sql"], ans.get("explanation", ""))
            s.commit()
    ans.setdefault("cached", False)
    if eval_fields:  # server-side eval affordances; only reached when EVAL_MODE is on
        ans["repairs"] = final.get("attempts", 0)
        ans["result"] = final.get("result")
        ans["error_state"] = final.get("error") or ""
    return ans
