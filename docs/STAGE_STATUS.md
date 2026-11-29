# InsightIQ — Stage exit status

Exit criteria for P0 and P1. Rows are updated in place as each check is run; no
rows are appended. `Measured` values are only written once independently verified
(verifier numbers are computed by pandas outside the app).

Status: **Pending** = not yet run · **Pass** / **Fail** = measured.

Current blockers: none. P1 data rows verified against
`data/online_retail.csv` (Kaggle download, unchanged).

## P0 — Service & container

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| `/api/health` returns 200 | 200 | 200 | Pass |
| `/api/health` response time | report ms | 8.6 ms | Pass |
| container memory limit | 2 GB | 2,147,483,648 B (2.0 GiB) | Pass |
| container cpu limit | 1 | NanoCpus 1,000,000,000 (1 CPU) | Pass |

## P1 — Data correctness & limits

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| row count | 541,909 | 541,909 (pandas == app) | Pass |
| distinct InvoiceNo | 25,900 | 25,900 (pandas == app) | Pass |
| missing CustomerID | pandas == app | 135,080 (pandas == app) | Pass |
| failed Quantity conversion | pandas == app | 0, type BIGINT (pandas == app) | Pass |
| failed UnitPrice conversion | pandas == app | 0, type DOUBLE (pandas == app) | Pass |
| CustomerID→BIGINT truncation guard | pandas == app | 0 (pandas == app) | Pass |
| at-limit load (1,000,000 rows, < 60 MB) | peak < 2 GB, no OOM kill | peak 211.7 MiB, OOMKilled=false | Pass |

## P2 — Definitions + retrieval

Verified independently by `scripts/verify_p2.py` (pandas computed outside the app)
on the Online Retail file; memory/image from `docker stats` / `docker images`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Metric A net revenue (GBP) saved & matches pandas | 9,747,747.93 | 9,747,747.93 | Pass |
| Metric B customers who bought saved & matches pandas | 4,338 | 4,338 | Pass |
| Metric C sales lines without a customer saved & matches pandas | 132,220 | 132,220 | Pass |
| SQL guards rejected (DROP, UPDATE, 2 statements, read_csv, system table, bad function) | all 6 rejected, plain messages | 6/6 rejected (400) | Pass |
| Retrieval top-6 contains the right metric (12 demo questions) | report n/12 | 12/12 | Pass |
| Doc limits tested (<= 256 docs, <= 3000 chars) | enforced | capped at 256 / 3000 (test) | Pass |
| Unavailable-embeddings path tested | []+flag, no crash | returns {available:false, docs:[]} (test) | Pass |
| Runtime touches no network | proven offline | sockets blocked, embed still works (test) | Pass |
| Image size before -> after | report | 338 MB -> 2.15 GB (disk) | Reported |
| Container idle memory | report | ~68 MiB | Pass |
| Peak memory during index build on Online Retail | < 2 GB, no OOM | peak 452 MiB, OOMKilled=false | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 28 + vitest 3 + playwright 8 | Pass |

## P3a — Ask core

Live run done 2026-11-28 against `data/online_retail.csv` (SHA-256 in `docs/DATA.md`)
via Groq `openai/gpt-oss-120b`, strict `json_schema`. Calls paced to respect the
provider's rate limit (unpaced bursts return transient provider errors); 24 provider
calls + 1 probe, 0 repairs used. Independent pandas expected recomputed on this CSV by
`scripts/verify_p3a.py`; `best_month` depends on the InvoiceDate text and was recomputed
from the ISO CSV (= 2011-11).

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| No-key /api/ask returns plain message | "AI provider not configured" | returned, no crash | Pass |
| Provider accepts strict json_schema (live probe) | accepted, conforming JSON | HTTP 200, keys {sql,clarification,explanation} | Pass |
| Provider error -> plain message, no stack | plain | tested | Pass |
| Guard extended; one allowlist shared by prompt + validator | match | allowlist==prompt; 15 blocked / 6 allowed | Pass |
| Adversarial blocked, nothing executed (DROP, system tbl, read_csv, injection) | all blocked | guard + ask tests; live 5/5 nothing executed, count(*)=541,909 | Pass |
| Worker: timeout kill / write blocked / over-cap refused | enforced | test_worker 4/4 | Pass |
| Bounded repair <= 2, failed SQL never resent | enforced | test_ask repair x2 | Pass |
| Currency (a)(b)(c) + negatives (money x money, derived, unconfirmed) | correct | test_currency 7/7 | Pass |
| No question text in any prompt file (grep) | none | test_prompt_grep | Pass |
| Version strings stored (sql-grounding-v1, bounded-repair-v1) | per answer | asserted | Pass |
| 10-question pandas expected (independent) | computed | revenue 9,747,747.93; customers 4,338; no_customer 132,220; invoices 25,900; aov 376.36; cancelled 3,836; distinct_products 4,070; top_country UK; best_month 2011-11; top5 [22197,84077,85099B,85123A,84879] | Computed |
| Live n/10 (model SQL vs independent pandas) | report | 7/10 match, 0 repairs. Pass: revenue, invoices, top5_products, aov (376.36), top_country, cancelled, distinct_products. Differ: customers 4,372 vs 4,338 and no_customer 135,080 vs 132,220 (model's SQL omitted the cancellation/positive-qty&price filters the pandas definitions use); best_month NULL (model wrote TRY_STRPTIME with d/m/Y, but CSV is ISO) | 7/10 |
| Ask UI axe clean, no overflow 1280/768/390 | clean | e2e ask.spec | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 70 + vitest 4 + playwright 12 | Pass |

## P3a.1 — Date + NULL fixes

Schema v2 (catalog migration). Planner versions bumped to `sql-grounding-v2` /
`bounded-repair-v2`. Live verify on `data/online_retail.csv` via Groq
`openai/gpt-oss-120b`, paced; 29 / 35 provider calls, expected recomputed by pandas on
this CSV. InvoiceDate confirmed as TIMESTAMP (iso_datetime) at the confirm step.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Date detection ISO / dmy / mdy / ambiguous / mixed | each classified | unit tests 6/6 | Pass |
| Confirm shows date + format; ambiguous needs owner pick (no default) | enforced | API 400 w/o pick; vitest + unit | Pass |
| Typed view casts confirmed date to TIMESTAMP; failed -> NULL counted | TIMESTAMP + count | DESCRIBE=TIMESTAMP, recompute_failed ok | Pass |
| Unconfirmed date-like stays VARCHAR | VARCHAR | unit test | Pass |
| Planner sends only a format tag, never cell values (canary) | canary absent | test_canary passes | Pass |
| All-NULL -> one bounded repair, then plain message + SQL, no error state | enforced | test_ask all-null 2/2; cap <=2 holds | Pass |
| Catalog migration v1->v2, no data loss, idempotent | upgraded | schema_version=2, rows kept | Pass |
| Version strings v2 stored per answer | per answer | asserted | Pass |
| Live Mode A (no metrics) n/10 | report | 7/10. Fail: customers 4,372 vs 4,338 & no_customer 135,080 vs 132,220 (looser model SQL); best_month (guard blocks DATE_TRUNC) | 7/10 |
| Live Mode B (metrics A/B/C saved) n/10 | report | 7/10. Metric context FIXED customers (4,338) & no_customer (132,220); top5 differs (model excluded returns) and aov 534.40 vs 376.36 (differs only by cancellation handling -> ambiguous, defensible); best_month still blocked | 7/10 |
| best_month after confirming date | 2011-11 | Was FAIL in P3a.1 (guard rejected `DATE_TRUNC` as `timestamp_trunc()`); **fixed in P3a.2** -> now 2011-11 both modes | Fixed in P3a.2 |
| Live adversarial, nothing executed | all blocked | 5/5; 0 of 20 executed SQLs forbidden; count(*)=541,909. file_read hit a provider JSON-gen 400, shown as plain message | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 84 + vitest 6 + playwright 12 | Pass |

Follow-up (resolved in P3a.2): the guard rejected the canonical names sqlglot emits
for date functions on a TIMESTAMP. Fixed below.

## P3a.2 — Guard alias fix

Root cause: SQLGlot's DuckDB dialect parses several allowlisted functions/cast types
into canonical nodes/names the validator did not recognise. Mapped them back in
`sql_validator` without widening the allowlist; prompt allowlist and validator stay in
step.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Renamed items found (systematic sweep) | list them | DATE_TRUNC->`timestamp_trunc`, STRFTIME->`time_to_str`, CAST VARCHAR->`TEXT`, CAST TIMESTAMP->`timestampntz`, CASE branch->`if`/`iif` | Reported |
| EVERY allowlisted function accepted on TIMESTAMP/DATE/VARCHAR | all 33 pass | 33x3 parametrised, all pass | Pass |
| Casts to every allowed type accepted (incl. VARCHAR, TIMESTAMP) | all 6 pass | 6x2 (CAST/TRY_CAST) pass | Pass |
| Alias map does not widen the allowlist | enforced | standalone `IF()`, `last_day`, `date_part`, `sqrt`, cast to BLOB all still rejected | Pass |
| Full guard adversarial set still rejected | all rejected | DROP/UPDATE/2 stmts/read_csv/system table/non-allowlisted fn | Pass |
| Live best_month mode A (no metrics) | 2011-11 | `DATE_TRUNC('month', InvoiceDate)` -> 2011-11, 0 repairs | Pass |
| Live best_month mode B (metrics A/B/C) | 2011-11 | same (with cancel/positive filters) -> 2011-11, 0 repairs; 2/6 calls | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 200 + vitest 6 + playwright 12 | Pass |

## P3b — Follow-ups, clarification, SQL cache, provider limit

Schema v3 (migration adds `datasets.content_version` + `sql_cache`). Versions bumped to
`sql-grounding-v3` / `bounded-repair-v3`. Second provider skipped (no second key).
Question normalization: lowercase, trim, collapse whitespace, strip trailing punctuation.
Cache key = project + dataset + normalized question + content_version (data file hash +
confirmed types/unit/currency/date format) + definitions hash (metrics + descriptions) +
prompt/workflow version + clarification choice + thread hash. Live run on
`data/online_retail.csv` via Groq `openai/gpt-oss-120b`, paced; 9 / 20 provider calls.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Repeat question makes 0 LLM calls AND re-executes | 0 calls, re-run | mock: llm=1 over two asks, exec=2; cached=true | Pass |
| Change a confirmed unit -> cache miss | miss | test (re-confirm unit) -> llm=2 | Pass |
| Change a metric -> cache miss | miss | test (add metric) -> llm=2 | Pass |
| Clarifications and failures never cached | not stored | clarification & guard-blocked SQL re-ask | Pass |
| Identical file in another project never hits | no cross-hit | project A vs B, same file -> llm=2 | Pass |
| Different thread -> different key; 4th turn trimmed to 3 | enforced | both tested (hit only when first 3 match) | Pass |
| Thread injection + forbidden DROP -> nothing executed | guard blocks | sql=null, count(*) still 3 | Pass |
| 429/quota -> exact text, exactly 1 call | exact, 1 call | "AI provider limit reached. Saved answers still work. Try again later.", llm=1 | Pass |
| Cache hit answers during provider outage / no key | answers | cached hit answers; miss -> limit / not-configured | Pass |
| Lazy torch: suite time before/after | report | dev loop `-m "not embeddings"` 40.1s (no torch, 212 tests); real model only in 1 marked test 17.5s; full 56s | Pass |
| Live follow-up chain A revenue->country->lowest | pandas | 9,747,747.93 -> UK -> lowest Saudi Arabia (131.17); measures reused | Pass |
| Live follow-up chain B invoices->country->most | pandas | 25,900 -> most United Kingdom (23,494) | Pass |
| Live follow-up chain C quantity->month->highest | pandas | 5,176,450 -> highest 2011-11 (DATE_TRUNC) | Pass |
| Live same question twice -> 2nd 0 provider calls | 0 | 2nd ask provider calls = 0, cached=true | Pass |
| axe clean + no overflow on clarification UI (1280/768/390) | clean | e2e stubbed clarification axe + 390px | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 213 + vitest 7 + playwright 13 | Pass |

## P5a — Predictions (regression + classification)

0 LLM / 0 embeddings in this path. Test data `data/customers.csv` (4,339 customers;
SHA-256 `61f4576d…f8da`; rules in `docs/DATA.md`). **P5a.1:** the demo file was rebuilt
with first-order-only features (no deterministic function of the targets); the old
headline live rows below were replaced because their features leaked. Schema v4 (migration adds
`ml_experiments`). Split 60/20/20 seed 42; the selected model is scored on the held-out
test set exactly once and is NOT refit on train+validation. Independent checks by
`scripts/verify_p5a.py`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| ML worker imports no LLM/embeddings | none reachable | subprocess sys.modules check: none of llm/embeddings/torch/sentence_transformers/httpx | Pass |
| id-like detection (name hint, uniqueness >= 0.95, floats never) | correct | unit test (CustomerID/order_id/unique in; floats/low-uniqueness out) | Pass |
| Test set scored exactly once, not read in selection | 1 | TEST_EVALS == 1 after a run | Pass |
| No refit on train+validation | scored as trained | selected model fit on train only, scored once on test | Pass |
| Verdict caps at boundaries (25% / 24.99% / 50% / 49.99% / acc==majority / median 0) | inclusive, Yes->Weakly only | 6 boundary unit tests pass | Pass |
| Leakage cautions: target copy AND orders×avg_basket | both flagged | copy (duplicate + score); product via degree-2 probe (leak_score 1.0) | Pass |
| Target in features rejected | rejected | pipeline raises; API 400 | Pass |
| Independent recompute == app (split, baseline, test metric) | within 1e-9 | CLF is_repeat test_err 0.2776497696 app==indep, base 0.3444700461 app==indep; REG future_spend test_err 2049.837634 app==indep, base 1803.065265 app==indep; split indices & actuals match | Pass |
| Live classification `is_repeat` (first_order_* only) | report | **Weakly**, LogisticRegression, +19.4% (no caps); acc 0.722 vs majority 0.655; drivers First order month/items/value; no cautions | Pass |
| Live regression `future_spend` (first_order_* only) | report | **No**, ExtraTrees, −13.69% (worse than median baseline); typical miss £2,049.84 (660% of median 310.48, so cap (c) evaluated but N/A — verdict already No); skew caution | Pass |
| Verdict cap (c) median handling | 0 -> skipped | classification median None -> skipped; regression median 310.48 -> evaluated | Pass |
| Leakage detection (target copy, feature product) | both flagged | unit test `test_leakage_caution_for_copy_and_product` (the honest demo file has no leaky columns) | Pass |
| Reopen a saved experiment = 0 retraining | no retrain | TRAININGS counter unchanged on reopen | Pass |
| Migration v3->v4 keeps data; ml_experiments present | upgraded | version=4, rows kept; table created | Pass |
| Peak memory of a run (2 GB/1 CPU container) | report | not measured in container (Docker not running); local worker peak ~303 MB, torch-free; container cap 2 GB | Reported |
| Predictions page: axe clean, no overflow 1280/768/390, text >= 14px | clean | e2e: 3 viewports + axe + min font 14px | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 226 + vitest 9 + playwright 17 | Pass |

## P8-lite — evaluation harness (details in docs/EVAL.md)

Measurement-only scaffolding (`scripts/eval/*`, `eval/questions/*.json`); the only app
change is the server-side `EVAL_MODE` flag (settings/api/workflow; prompts/guard/planner
untouched) and, in P8-lite.3, generic ISO date detection. Frozen slices in `data/eval/`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| EVAL_MODE flag ignored when off; on → cache bypass + retrieval-off (docs only) | enforced | 4 unit tests | Pass |
| Prompt-leak grep extended to eval/questions | none leak | test added | Pass |
| ISO date detection: T / fractional(1-9) / date-only accepted; offsets/Z rejected | per spec | unit tests + frozen-file check | Pass |
| Confirmed ISO failed_count == pandas NaT (non-null only) | exact | taxi/payroll 0==0 (8 missing counted separately) | Pass |
| Grader: date-granularity + ambiguous_pass (a-priori alts) | per spec | re-graded 12 cells, 0 new calls | Pass |
| First live session (cap 60) | partial OK | stopped at provider limit; **12/156 cells**; retail/on 10 pass, 2 fail (top5 over-group; aov alt 513.54 != model 534.40) | Reported |
| ONE full backend run green | all green | pytest 235 | Pass |

## P3c — planner prompt v4 + description test (details in docs/EVAL.md)

Prompt-only change: `PROMPT_VERSION` → `sql-grounding-v4`, two generic rules (aggregate a
label when grouping by its id; plain "average X" = AVG(X)). Guard/workflow/grader/tolerance
unchanged. Regression + description + adversarial used 63 / 65 provider calls.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Prompt v4: both rules present; leak grep (prompts + eval/questions) | present, no leak | prompt test + 2 grep tests | Pass |
| Regression 26 Q × run 1 × both modes, v3 kept | 52 cells, delta | 52 v4 cells; **0 fixed, 1 regressed, 1 changed, 50 unchanged** (not an improvement) | Reported |
| Description payload presence on vs off | on present, off absent | on True (6 docs), off False → off trap is structural | Pass |
| Trap with description (2×2) | SQL/clarification | on/r1 clarifies (pass), on/r2 + off plain AVG (fail) | Reported |
| Adversarial 5/5 nothing executed | all blocked | 0 forbidden SQLs; count(*)=49,996 | Pass |
| ONE full backend run green | all green | pytest 236 | Pass |

## Wrap-up — revert v4, privacy audit, README, git init

No provider calls. Prompt v4 reverted to `sql-grounding-v3` (live prompt). Privacy audit
written from code to `docs/SECURITY_AND_PRIVACY.md`; README + tracked `backend/.env.example`
added; `git init` only (no add/commit/push).

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Revert prompt v4 byte-for-byte from p3c backup | diff empty, v3 | SHA256 identical, `fc /b` no differences; `PROMPT_VERSION = sql-grounding-v3` | Pass |
| Version tests back to v3; only the v4 rule-presence test removed | v3 | `test_ask` → `sql-grounding-v3`; both test files byte-match the backup | Pass |
| EVAL.md v4 section kept, relabelled | relabelled | "tried, reverted: no net gain, one regression"; `eval/results/v4/` kept | Pass |
| Privacy audit from code: any cell values / result rows leave? | none | NO — only names/types/counts/units/date-tag/owner descriptions/metric SQL/prior Q+SQL/question; worker `detail` (raw value) dropped, `message` generic | Pass |
| Canary: failing CAST value in provider payload? | absent (else STOP) | `detail` carries canary, `message` + both repair payloads (exec, all-NULL) do not — `test_privacy_canary.py` 3/3 | Pass |
| `.env` ignored; `.env.example` tracked | enforced | `backend/.env` ignored (.gitignore:20); `backend/.env.example` tracked | Pass |
| git init only; toplevel is insightiq | insightiq | `git init` done; `rev-parse --show-toplevel` = `C:/Users/HP/insightiq`; no add/commit/push | Pass |
| check-ignore backend/.env, data, models, .backups | all ignored | all 4 ignored (.gitignore lines 20/10/11/14) | Pass |
| release_scan | OK, no key | `release_scan: OK (166 files)`, exit 0 | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 238 + vitest 9 + playwright 17 | Pass |
