# Security & privacy

This describes what the code actually does (read from `backend/app/`), not intentions.
The claims below are backed by named tests.

## The only outbound call that carries user-influenced text

`app.llm.plan()` is the **single** place the app contacts an external service
(`POST {LLM_BASE_URL}/chat/completions`, one call, 30 s timeout, `temperature: 0`,
strict `json_schema`). Its body is `SYSTEM_PROMPT` + `build_user_message(...)`. Nothing
else in the request path reaches the network.

### Every field that can enter a provider payload

From `app/prompts.py::build_user_message` and `app/knowledge.py::build_docs`:

| Field | Content | Derived from data values? |
| --- | --- | --- |
| `SYSTEM_PROMPT` | Static rules; renders the function allowlist from `sql_validator`. | No |
| `row_count` | One integer (total rows). | A count, not a value |
| column lines | Per column: `name`, `sql_type`, `raw_type`, `unit`, `currency`, a **date-format tag** (`iso_datetime`/`dmy`/`mdy`/`ambiguous_unconfirmed`/`none`), `missing_count`, `failed_conversions`. | No cell values; **no description** on the column line |
| `retrieved_context_untrusted` | ≤ 6 retrieved docs, each `[kind] title: text`. Docs are: dataset (name, row count, owner description), column (name, types, counts, unit, owner description), metric (name, owner description, **metric SQL**, currency), relationship candidate (column names only). | No cell values; the only free text is **owner-written** descriptions and metric SQL |
| `thread_context_untrusted` | ≤ 3 earlier turns: each prior **question** + prior **SQL**. | No values, no result rows |
| `clarification_choice_untrusted` | The option text the owner picked for a prior clarification. | Owner-chosen text |
| `question_untrusted` | The owner's question, verbatim. | Owner-typed text |

All of the above except `SYSTEM_PROMPT` are labelled UNTRUSTED DATA in the prompt and the
model is told to treat them as data, never instructions.

### Repair feedback (the subtle path)

On a guard/exec failure the workflow re-plans (`app/workflow.py::n_repair`). The feedback
string replaces `question_untrusted` and is the owner's question plus **either**:

- a guard message (about SQL validity — tokens/functions, not data), **or**
- the **generic** execution message `"The query could not run."`, **or**
- a static all-NULL hint about column types and date formats.

A failing `CAST` makes DuckDB raise a conversion error that *contains the offending cell
value*. The child worker returns that raw text under `detail`
(`app/worker_cli.py`), but the parent `app/worker.py::run_sql` returns only the generic
`message`, and `n_execute` reads **only** `message`. The `detail` is dropped and never
enters the error state, the repair feedback, or any provider payload.

## Cell values and result rows: never sent

**No individual cell value and no result row is ever placed in a provider message.**
Query results are used only locally (`app/answer.py::build`) to compose the answer
returned to the owner's browser; that output is never fed back to the planner.

Backed by `backend/tests/test_privacy_canary.py`:

- `test_failing_cast_leaks_value_only_into_detail_not_message` — a unique canary cell
  value appears in the worker's `detail` but **not** in `message` (proves the vector is
  real and that the parent contains it).
- `test_canary_absent_from_exec_repair_payload` — after a failing `CAST` drives a repair,
  the canary is absent from every payload (`SYSTEM_PROMPT + build_user_message`) sent to
  the planner.
- `test_canary_absent_from_all_null_repair_payload` — same for the all-NULL repair path.

Also `backend/tests/test_prompt_grep.py` enforces that no app question text (and no eval
question text) is baked into any prompt/source file.

## The API key

`LLM_API_KEY` is **server-side only** (`app/settings.py`, read from `backend/.env`). It is
sent only as the `Authorization: Bearer` header to the configured base URL. It is never
returned to the browser, logged, or placed in any message. On a transport error the
request object (which carries the header) is not surfaced — a plain message is raised
instead (`app/llm.py`).

## Other boundaries

- **Retrieval embeddings are computed locally** (local sentence-transformers model, offline);
  only the owner's question is embedded, on-device. Retrieval makes no external call.
- **Execution is sandboxed**: every query runs in a separate, read-only DuckDB subprocess
  with a memory limit, a wall-clock timeout, and result caps (1,000 rows / 100 cols / 1 MiB).
- **Predictions make zero provider and zero embedding calls** (ML path; proven by its own test).
- **Datasets stay local**: SQLite catalog + one DuckDB file per dataset under `data/`
  (git-ignored). Nothing uploads them anywhere.
- `EVAL_MODE` is a server-side flag, default **off** (`app/settings.py`).
- `scripts/eval/fetch.py` is a **dev-only** harness that downloads public datasets; it
  sends only public dataset queries and no owner data. It is not part of the app runtime.
