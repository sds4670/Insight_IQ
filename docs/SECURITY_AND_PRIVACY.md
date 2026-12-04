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
| `category_values_untrusted` (C1) | **Only when the owner opts in.** The distinct value NAMES of columns the owner ticked, sorted by frequency, with no counts. Absent otherwise. | Value names of eligible, opted-in columns only — never rows, numbers, or counts |

All of the above except `SYSTEM_PROMPT` are labelled UNTRUSTED DATA in the prompt and the
model is told to treat them as data, never instructions.

### Category-value sharing (C1): off by default, opt-in only

The `category_values_untrusted` section exists **only** when the owner has turned on the
dataset setting `share_category_values` (default **OFF**) **and** ticked a column. When the
setting is off, the provider payload is **byte-for-byte identical** to the `sql-grounding-v3`
payload (the version label is `sql-grounding-v5`, but the bytes are the same); this is
enforced by `test_off_payload_is_byte_for_byte_v3`.

A column is **eligible** to share value names only when (`app/profiling.py::category_values`):
text (`VARCHAR`) type, ≤ 20 distinct values, each ≤ 40 characters, not id-like (name ending
`id`, or near-unique), and no value matching an email or phone pattern. Ineligible columns
store no values and can never send any. Shared values are sanitised (control characters and
newlines stripped). As a **privacy default**, a column whose name looks personal (`name`,
`first`, `last`, `surname`, `address`) starts **unticked**, even when eligible
(`app/profiling.py::is_personal_name`); the owner can tick it on. The setting and the exact
shared values are folded into the dataset's `content_version`, so the SQL cache invalidates
whenever they change.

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

## Result rows and numeric cell values: never sent

**No result row and no individual numeric or row-level cell value is ever placed in a
provider message.** The only cell-derived text that can leave is the C1 case above: the
distinct value *names* of eligible columns the owner explicitly opted in. By default
(setting OFF) nothing of the kind is sent. Query results are used only locally
(`app/answer.py::build`) to compose the answer returned to the owner's browser; that output
is never fed back to the planner.

Backed by `backend/tests/test_privacy_canary.py`:

- `test_failing_cast_leaks_value_only_into_detail_not_message` — a unique canary cell
  value appears in the worker's `detail` but **not** in `message` (proves the vector is
  real and that the parent contains it).
- `test_canary_absent_from_exec_repair_payload` — after a failing `CAST` drives a repair,
  the canary is absent from every payload (`SYSTEM_PROMPT + build_user_message`) sent to
  the planner.
- `test_canary_absent_from_all_null_repair_payload` — same for the all-NULL repair path.

And by `backend/tests/test_category_values_c1.py` for the C1 path:

- `test_off_setting_sends_no_category_values` — with the setting off, no value names (and a
  canary cell value) reach the payload.
- `test_on_sends_eligible_values_but_never_non_eligible_canary` — with the setting on, only
  eligible, opted-in columns' value names are sent; a non-eligible column's unique cell
  value never is.
- `test_injection_in_category_value_is_sent_but_guard_blocks` — an injection string inside a
  shared value reaches the payload as data but the SQL guard still blocks any forbidden SQL.
- `test_repair_feedback_carries_no_cell_value_with_sharing_on` — repair feedback carries no
  cell value even when sharing is on.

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
