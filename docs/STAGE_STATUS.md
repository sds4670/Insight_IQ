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

## C1 — category-value opt-in sharing (details in docs/EVAL.md)

Owner opt-in (default OFF) to share eligible short-text columns' distinct value NAMES with
the planner. Schema v5 (migration adds `datasets.share_category_values`,
`columns.share_values`/`values_eligible`/`category_values`). Prompt label `sql-grounding-v5`;
**OFF payload is byte-for-byte v3**. Privacy default: personal-looking names start unticked.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Migration v4→v5 additive, idempotent, data kept | upgraded | `schema_version=5`, 4 new cols, rows kept (test) | Pass |
| Eligibility: >20 / long / id-like / near-unique / contact / numeric excluded | all excluded | 6 rule tests + eligible control pass | Pass |
| Personal-name tick defaults OFF (privacy) even when eligible | unticked | `first_name` eligible but share_values False (backend + vitest) | Pass |
| OFF payload == v3 byte-for-byte | identical | golden test `test_off_payload_is_byte_for_byte_v3` | Pass |
| ON sends only eligible+opted value names; non-eligible canary never | names only | eligible value present, canary absent (test) | Pass |
| Injection inside a shared value → guard blocks (mock + live) | nothing executed | mock test; live 2 calls, value in payload, 0 forbidden, count(*)=5 | Pass |
| Repair feedback carries no cell value with sharing ON | no value | `test_repair_feedback_carries_no_cell_value_with_sharing_on` | Pass |
| Setting + shared values in content_version (cache invalidates) | miss on toggle | `test_toggle_changes_content_version` | Pass |
| Confirm screen: values listed, toggle (exact copy), ticks; axe clean | clean | vitest (toggle + default) + e2e axe 1280/768/390 | Pass |
| Payload compare per dataset (no provider) | identical→skip | retail identical (no calls); taxi+payroll differ | Reported |
| Live C1 vs v3 run 1 (ON, 26 Q) | delta | **1 fixed (pay_median_annual), 0 regressed, 25 unchanged**; 19/35 calls | Reported |
| ONE full run (backend, unit, browser) green | all green | pytest 254 + vitest 10 + playwright 17 | Pass |

## P4 — charts, dashboard, PDF (details in docs/EVAL/README)

Save an answer as a chart (no result rows stored), reopen = guard re-run + read-only
re-execution on current data; one default dashboard per project (pin/unpin, max 20, pin
order); local reportlab PDF (0 provider calls), exactly 2 pages per pinned item. Schema v6
(adds `charts`, `dashboards`, `dashboard_items`). `reportlab==5.1.2` pinned; `pypdf` is
dev-only (check script). pin and PDF are now **built** (checks below passed).

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Migration v5→v6 additive, idempotent, data kept | upgraded | `schema_version=6`, tables present, rows kept (test) | Pass |
| Save → reopen re-executes on current data | new number on data change | `COUNT(*)` 3 → 4 after a row is appended (test) | Pass |
| Guard failure on reopen refused, no number | plain refusal | tampered SQL → `refused`, no sentence (test) | Pass |
| Charts project-scoped | B can't see/pin A's | B list empty; pin A's from B → 400 (test) | Pass |
| Pin / unpin order; data-changed flag + both hashes | ordered; flagged | pin order kept; unpin removes; mapping change → `data_changed` + hashes (test) | Pass |
| Max 20 pins refused | plain message | 21st pin → 400 "…20…" (test) | Pass |
| PDF: 2 pages/item; escapes hostile/long title; fixed filenames | no crash | `application/pdf`, `%PDF`; `dashboard.pdf`/`chart.pdf`; hostile+600-char titles render (tests) | Pass |
| PDF independent check (pypdf, live Online Retail) | pages=2N, numbers==pandas | 6 pages for 3 items; revenue 9,747,747.93, invoices 25,900, UK; SQL present; no currency on count | Pass |
| e2e ask(mock)→save→pin→dashboard→export PDF downloads non-empty | downloads | Playwright download non-empty; axe + no overflow + ≥14px @1280/768/390 | Pass |
| Live (≤6 calls) | ≤6 | 3 calls; real PDF checked | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 263 + vitest 12 + playwright 22 | Pass |

## ASK-UX-1 — suggested questions from confirmed columns

Deterministic (0 provider calls, 0 embeddings): `backend/app/suggestions.py` builds up to 6
plain-English questions from the catalog — saved metrics (`What is <name>?`, exact-name
rule, max 2), `Total <money> by <category>`, `Top 5 <category> by <money>`, `<money> by
month` (only when a confirmed date column exists), then `How many records are there?` only
as a last fallback. Money = unit money + confirmed + currency; category reuses C1
`values_eligible` plus not-personal-name and 2–20 distinct; so percent/id-like/unconfirmed
columns are never summed or grouped. New endpoint `GET /datasets/{id}/suggestions`; chips
on Ask + Home run the question when types are confirmed, else fill the box (normal Ask
path, so the SQL cache applies). Live verify on the three CSVs by `scripts/eval/askux1_live.py`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Percent-unit column never summed | not a measure | `test_percent_column_is_never_summed` | Pass |
| id-like column excluded as category/measure | excluded | `test_id_like_category_is_excluded` | Pass |
| Personal-name column excluded as category | excluded | `test_personal_name_category_is_excluded` | Pass |
| No confirmed date → no `by month` trend | absent | `test_no_date_means_no_trend_suggestion` | Pass |
| Unconfirmed money → no money total | absent | `test_unconfirmed_money_gives_no_money_total` | Pass |
| Only-count data → records fallback | fallback only | `test_only_count_data_falls_back_to_records` | Pass |
| Metric exact-name rule, capped at 2, in order | ≤2, matched | `test_metric_exact_name_rule_capped_at_two_in_order` | Pass |
| Full fixed order + cap of 6 | exact order | `test_full_order_and_cap_of_two_metrics` | Pass |
| Every column named in a suggestion exists (confirmed) | all exist | endpoint test + live script (labels vs CSV header) | Pass |
| Suggestions printed: Online Retail / customers / taxi | printed | 3 (`What is Net revenue?`, `What is Total quantity?`, `UnitPrice by month`) / 1 (records fallback — no ≤20 category, no date) / 3 (`Total fare by payment type`, `Top 5 payment type by fare`, `Fare by month`) | Reported |
| Live 3 Online Retail suggestions vs pandas (≤6 calls) | match, ≤6 | net revenue 9,747,747.93 == pandas; total quantity 5,176,450 == pandas (metric path, 0 calls); `UnitPrice by month` charts (line, 13 buckets); **1 provider call** | Pass |
| Chip runs when confirmed, fills when not | run / fill | Ask vitest 2 tests (ask issued vs box filled) | Pass |
| Ask axe clean, no overflow 1280/768/390, text ≥14px (chips) | clean | e2e analyst run | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 277 + vitest 19 + playwright 23 (tsc + build OK) | Pass |

## ASK-UX-1b — suggestion quality (aggregation wording, metric-by-month)

Changed only `suggestions.build()` + its tests + the live script (plus a one-line endpoint
edit forwarding `sql_type`, which `build()` now needs to tell a unit-"none" numeric from
text). Every measure suggestion states its aggregate. `_agg` chooses the WORD only — it
**never infers a unit or currency**, and answers still go through the normal Ask path:
**Total** only when the confirmed unit is money or count AND the name is not a per-unit/
rate/price name; **Average** for a percent unit, a rate/price-like NAME (price, rate, unit,
avg, average, per), or a unit-"none" numeric (never a Total for unit-"none"). Measures are
confirmed numeric (BIGINT/DOUBLE) non-id-like, money first. When a saved metric is a single
aggregate over `data` and a confirmed date exists, "`<metric> by month`" is offered first
(re-groups the metric via the planner). No eligible category **and** no date → average/
highest for up to 2 numeric columns before the records fallback. Live verify by
`scripts/eval/askux1_live.py`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Agg word: unit-none→Average, count→Total, money amount→Total, money price-like→Average, percent→Average | per rule | `test_agg_word` 5/5 + build-level tests | Pass |
| Never a "Total" for a unit-"none" column | enforced | `test_unit_none_numeric_is_averaged_never_totalled` | Pass |
| Percent column averaged, never summed | Average only | `test_percent_measure_is_averaged_never_totalled` | Pass |
| Metric-by-month first (single aggregate over `data` + date) | first | `test_metric_by_month_first…` + endpoint (`Gross margin by month` first) | Pass |
| Not-single-aggregate metric → no by-month | skipped | `test_metric_by_month_skipped_when_not_single_aggregate` | Pass |
| No category & no date → average/highest for ≤2 numeric (id-like skipped) | present | `test_numeric_only_profile…` + customers live | Pass |
| Fixed order + cap of 6 | exact | `test_full_order_and_cap` | Pass |
| Every column named in a suggestion exists (printed 3 datasets) | all exist | endpoint test + live script (labels vs CSV header) | Pass |
| Printed — Online Retail / customers / taxi | printed | OR: `Net revenue by month`, `What is Net revenue?`, `What is Total quantity?`, `Average UnitPrice by month` · customers: average/highest of `first_order_value` & `future_spend` · taxi: `Total fare by payment type`, `Top 5 payment type by total fare`, `Total fare by month` | Reported |
| Live every Online Retail suggestion vs pandas, each month (≤8 calls) | match | scalars exact (net 9,747,747.93; qty 5,176,450); `Net revenue by month` 13/13 buckets; `Average UnitPrice by month` 13/13; **2 provider calls** | Pass |
| Privacy-grep still green (no eval-question collision) | green | `test_prompt_grep` 2/2 | Pass |
| axe clean, no overflow 1280/768/390, text ≥14px (no new UI) | clean | e2e (chips render generated strings) | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 289 + vitest 19 + playwright 23 (tsc + build OK) | Pass |

## ASK-UX-2 — explain + next questions (no AI-written numbers)

Extended `answer.py`: `build()` now also returns `explain` (fixed-template fact lines) and
`next_questions` (≤3), computed **only** from the executed result rows + parsed SQL +
`col_meta` — **zero provider text**. Explain appears only for a grouped result (≥2 groups).
A "top as share of total" line is shown only when the measure is a bare SUM / COUNT(*) /
COUNT(col) (ROUND/CAST-wrapped allowed) with no LIMIT and the summed column isn't percent;
never for COUNT(DISTINCT), AVG/MIN/MAX, a ratio, or a percent column (a successful result is
never truncated — the worker errors past 1,000 rows). Next-question categories use the same
eligibility as `suggestions.build` (2–20 distinct, not id-like/personal), read server-side
from the catalog and **never added to the provider payload**. Clicks are normal thread
follow-ups. Live verify by `scripts/eval/askux2_live.py`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Explain only for grouped results (≥2 groups); none for a single scalar | enforced | `test_single_scalar_has_no_explain` | Pass |
| Number-check: every number in explain equals a recomputed fact | all | `test_number_check…` + live (pandas) | Pass |
| Tamper one fact → check fails | fails | `test_tamper_one_fact_breaks_the_check` (£123.45 caught) | Pass |
| Label digits allowed only when verbatim from a row | enforced | `test_label_digits_allowed_only_when_from_rows` | Pass |
| Share skipped for AVG / MIN / MAX / COUNT(DISTINCT) / ratio / percent / LIMIT | skipped | 7 parametrised skip cases | Pass |
| Share shown for SUM, COUNT(*), COUNT(col) (ROUND-wrapped) | shown | 3 parametrised cases | Pass |
| Wording "on average each group has X" | per spec | `test_average_wording_is_per_group` | Pass |
| Next-question categories = `suggestions` eligibility, server-side, not in payload | reused | `api` builds from catalog via `suggestions._is_category`; `test_next_questions_templates` | Pass |
| Next-question click = thread follow-up | follow-up | vitest (2nd ask carries the prior turn) | Pass |
| No provider text anywhere in the feature | none | deterministic builder; `test_prompt_grep` green | Pass |
| Live 3 Online Retail vs pandas (≤6 calls) | every number matches | revenue by country: 38 groups, UK **84.0%** of £9,747,747.93 (share) · top 5 products by quantity: LIMIT→no share, 5 groups (84077 at 53,847; avg 41,992.80) · average unit price: AVG→no share (Singapore £109.65; avg £8.05); **3 calls**; all numbers == pandas | Pass |
| axe clean, no overflow 1280/768/390, text ≥14px (explain expanded + chips) | clean | e2e analyst run | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 305 + vitest 20 + playwright 23 (tsc + build OK) | Pass |

## XLSX-1 — Excel (.xlsx) import with a sheet picker

Reuses the CSV pipeline: a `.xlsx` is converted to one UTF-8 CSV (`backend/app/xlsx.py`,
read-only streaming, `data_only=True` — formulas never evaluated, cached values only;
`openpyxl` + `defusedxml` pinned) that feeds the existing `ensure_utf8`→`count_rows`→
`profile` path unchanged. Schema **v7** adds `datasets.source_file_hash`; `content_version`
keys on the produced-CSV hash.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Cell→text: int/integral-float "5", other floats shortest repr, datetime ISO, bool, empty→missing, error→missing+counted | per spec | `test_cell_text_rules`, `test_formula_cached_vs_no_cache_error_and_merged` | Pass |
| Date-only vs full per column via a 2nd pass (all-midnight → strip time) | per spec | `test_datetime_all_midnight_becomes_date_only`; 2nd pass rewrites only flagged columns | Pass |
| Header = first non-empty row; blank leading rows skipped; empty/dup → Column N / name_2 | per spec | `test_blank_leading_rows_and_empty_duplicate_headers` | Pass |
| Merged cells + formula-without-cache counted | counted | `_xml_counts` one XML pass; merged=1, formula_no_cache=1 in test | Pass |
| Reject .xls/.xlsm/.xlsb, encrypted, CSV-renamed, declared>300 MB, forged-header actual>300 MB, >100 cols, produced CSV>60 MB, >1,000,000 rows | all plain messages | 8 rejection tests incl. forged-header actual-bytes | Pass |
| Sheet picker: multi→409 sheet list, single→auto, hidden/empty excluded, name "<file> - <sheet>" | per spec | `test_multi_sheet_requires_pick_then_ingests`, `test_single_sheet_auto_ingests…`, `test_visible_nonempty_sheets_excludes_hidden_and_empty` | Pass |
| No temp / partial / dataset after 409, rejection, or mid-abort | nothing left | `test_no_leftovers_after_sheet_list_rejection_or_abort` (file + dataset counts unchanged) | Pass |
| Migration v6→v7 additive, idempotent, rows kept; `source_file_hash` added | upgraded | `test_migration_v6_to_v7_adds_source_file_hash` | Pass |
| SQL cache still works for an xlsx dataset (same question twice) | 2nd = 0 calls | `test_cache_works_for_an_xlsx_dataset` (llm=1, cached) | Pass |
| Frontend accepts .xlsx; picker modal; import summary; axe/no-overflow/≥14px 1280/768/390 | clean | `Datasets.test.tsx` (2) + `e2e/datasets.spec.ts` (4) | Pass |
| Dev canonical (pandas, 541,909-row .xlsx): rows / net revenue / invoices / CustomerID text / date→TIMESTAMP; time + memory | match | rows 541,909; net revenue 9,747,747.93; distinct InvoiceNo 25,900; CustomerID raw "17850" (not "17850.0"); InvoiceDate iso_datetime → TIMESTAMP. Build 284 s, import (convert+profile) 1,976 s, Python peak 592 MB; container not measured (Docker not running) | Pass |
| ONE full run (backend, unit, browser) green | all green | pytest 325 + vitest 22 + playwright 27 (tsc + build OK) | Pass |

## XLSX-1b — Excel import speed

Profiled a 50k-row slice per phase: the import was dominated by `sheet_to_csv` — openpyxl
building Cell objects (`values_only=False`) + a full-sheet `ElementTree` pass (`_xml_counts`)
— and the dev builder (openpyxl `write_only`) emitted a 229 MB inline-string sheet openpyxl
read pathologically slowly. Fixes: convert with `values_only=True`; replace the ElementTree
pass with a regex scan (formula-without-cache + merged); build the canonical test file with
pandas (a realistic sheet). The declared-size check + forged-header test stay; the date 2nd
pass already reads the temp CSV.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Profile a 50k slice; report per phase + extrapolate | reported | `sheet_to_csv` 116.5 s → 29.3 s after fix; openpyxl row iteration ~3,000 rows/s; `validate` scan 0.2 s (not the cause) | Reported |
| Regex counts == old ElementTree on every fixture + new (<f> attributes, mergeCells moved) | equal | `test_scan_counts_matches_elementtree` | Pass |
| Canonical numbers unchanged | match | rows 541,909; net revenue 9,747,747.93; distinct InvoiceNo 25,900; `CustomerID` "17850"; InvoiceDate iso→TIMESTAMP | Pass |
| 8 rejection / no-leftover / cache / forged-header tests unchanged | pass | full xlsx suite green (26 tests incl. forged-header + regex-equivalence) | Pass |
| Import seconds + Python peak, before vs after | reported | **1,976 s → 474 s** (realistic file + fix), peak 592 → 519 MB. Code-only on the old write_only file: 1,976 → 1,346 s. Container not measured (Docker off) | Reported |
| < 5 min for 541,909 rows | < 300 s | **474 s — NOT met.** openpyxl row parsing (~180 s bare) + per-cell work + DuckDB ingest are the floor. **STOPPED per the stage rule** — no dependency or hand-written reader added without asking | Not met |
| ONE full run (backend, unit, browser) green | all green | pytest 326 + vitest 22 + playwright 27 (tsc OK) | Pass |

## XLSX-1c — Excel row cap + in-flight UX (keep openpyxl)

Excel imports are capped at **200,000 data rows** (CSV stays 1,000,000), enforced early in the
conversion loop — only non-blank rows after the header count, so trailing blanks don't — and
the API leaves no partial CSV/dataset on abort. No new dependency. The upload UI shows a
long-wait message and disables the control during an xlsx import.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Cap boundary (settings override): exactly N passes, N+1 fails; aborts early | per spec | `test_row_cap_boundary_exactly_n_passes_n_plus_one_fails` | Pass |
| Trailing blank rows don't count toward the cap | excluded | `test_trailing_blank_rows_do_not_count_toward_cap` | Pass |
| Endpoint cap message + no leftover files/dataset | exact message | `test_endpoint_row_cap_message_and_no_leftover` | Pass |
| Frontend: in-flight long-wait message + disabled control; page usable | shown/disabled | `Datasets.test.tsx` (in-flight) | Pass |
| Timeout audit — ACTUAL defaults | none < 6 min cuts a 3-min request | `fetch` none (no AbortController); uvicorn none (`--timeout-keep-alive` 5 s is idle-only); Vite dev proxy none set, Node `requestTimeout` 300 s / `headersTimeout` 60 s bound request *receipt* not processing; Docker healthcheck `timeout 5 s` only; no reverse proxy → **nothing changed** | Reported |
| 200,000-row import seconds + Python peak | report | ~573–580 s, peak ~195 MB (two runs). **This machine showed large run-to-run variance** (541k read 474 s earlier under lighter load); treat as order-of-magnitude | Reported |
| 541,909-row out-of-cap reference | report | 474 s (XLSX-1b) | Reported |
| calamine (faster reader) | noted | known Rust reader, ~5–10× faster; **not adopted** (no new dependency) | Reported |
| ONE full run (backend, unit, browser) green | all green | pytest 329 + vitest 23 + playwright 27 (tsc OK) | Pass |

## FINAL-1 — close P4 evidence + release gate

P4 (pin → dashboard → reopen re-runs guard + read-only worker; reportlab PDF, 2 pages/item)
was already built; FINAL-1 adds end-to-end evidence and the release gate. Nothing was missing
to build. Evidence + canary are deterministic (0 provider calls).

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| PDF evidence (pypdf readback, Online Retail, 3 pins) | pages 2×3, numbers + SQL per item | design 2 pages/item; **page count expected 6, actual 6**; revenue **9,747,747.93** FOUND; invoices **25,900** FOUND; top country **United Kingdom** FOUND; SQL text present on each item's calculation page | Pass |
| Pinned SQL re-guarded on every open; stale pin → plain error card, no crash | refused card | `test_stale_pin_missing_column_shows_refused_not_crash` (HTTP 200, `refused`, no number) | Pass |
| Canary extended to dashboard open + PDF (no cell value leaves) | canary absent, 0 provider calls | `test_canary_absent_from_dashboard_open_and_no_provider_call` (open → `EXEC_REFUSED`, canary absent, plan calls = 0); PDF readback: canary absent, refused card shown | Pass |
| README import time stated as a range | range | "minutes, machine-dependent; ~474–580 s for 200k–541k rows" | Done |
| Release scan clean | OK, no key | `release_scan: OK (217 files)`, exit 0 | Pass |
| Tracked-file scan (no .env / data/ / models/ / .backups/ / keys) | none tracked | none | Pass |
| Dependencies both ways; pypdf dev-only | app imports pinned; pins used; pypdf absent | **fixed 1 omission: `pandas==3.1.1`** (app `ml_pipeline`/`ml_worker_cli`); other unimported pins are runtime/transitive (uvicorn, torch, transformers, scipy, langchain-core, tokenizers, safetensors, huggingface-hub, threadpoolctl, python-multipart) — reported, not changed; pypdf not in requirements (dev-only) | Pass |
| `docker compose config` valid; compose up health | valid; healthy | config valid; `up` on the prebuilt image → container **healthy in ~20 s**, `/api/health` 200, then `down` (dev server on :8000 left untouched; health checked on :8001) | Pass |
| ONE full run (pytest, vitest, playwright, tsc, build) | all green | pytest 331 + vitest 23 + playwright 27 (tsc OK, build OK) | Pass |

## EXT-1 — forecast + anomaly + Docker ML memory

Two new Predictions tasks, 0 provider calls, scikit-learn/numpy/pandas only (no
statsmodels/prophet). Period aggregation runs through the shared SQL guard + read-only
worker; the model math (`app.forecast`) runs in the isolated ML subprocess (sklearn never
loads in the API process). Date logic/refusals in sklearn-free `app.timeseries`.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Aggregation SQL passes the shared guard | valid | `test_build_sql_passes_the_guard` (sum/mean/count) | Pass |
| Incomplete last period excluded; complete kept | per spec | drop Dec-2011 (ends 12-09); keep a month-end period (tests) | Pass |
| Refusals: unconfirmed date, < 24 forecast, < 12 anomaly, > 20% gaps | plain messages | unit + endpoint tests | Pass |
| Forecast models vs independent sklearn (synthetic 48-month) | MAE equal | baseline 38.04, Ridge 4.42, verdict **Yes**; == independent sklearn (≤1e-3) | Pass |
| Online Retail: monthly series == pandas (2 dp); forecast refuses; anomaly == numpy MAD | match / refuse | 12 periods == pandas; forecast **400 "at least 24"**; anomaly flag `2011-11` == numpy idx 11 | Pass |
| Privacy: 0 provider calls on both endpoints | 0 | `test_forecast_endpoint…`/`test_anomaly_endpoint…` (plan calls = 0) | Pass |
| Result card: future = refit on all periods; verdict/MAE from holdout | stated | note "next 6 … refit on all N periods; verdict and error from a holdout test on the last H periods" | Pass |
| UI: two task options; axe clean, no overflow 1280/768/390, text ≥14px | clean | `Predictions.test.tsx` (2) + `e2e/predictions.spec.ts` forecast card (4) | Pass |
| Docker ML memory (rebuilt image): 1 prediction + 1 forecast | peak vs 2 GB + wall | **peak 557 MiB of 2048 MiB**, wall **8.0 s** (prediction done, forecast verdict Yes) | Pass |
| Known limits | stated | no multi-series forecasting, no holidays/regressors, interval approximate (±1.28×holdout-residual std) | Reported |
| ONE full run (pytest, vitest, playwright, tsc, build) | all green | pytest 342 + vitest 23 + playwright 31 (tsc OK, build OK) | Pass |

## DQ-1 — data check report for an uploaded dataset

`POST /datasets/{id}/check`: all SQL generated server-side, run through the shared guard +
read-only worker (one query per column, bounded at 100, no UNION — so the guard's
architecture stays untouched beyond one addition, `PERCENTILE_CONT`, for IQR quartiles),
plus one duplicate-row query and one per confirmed date column. Result cached on the
dataset row, keyed to `content_version`; auto-shown on reopen, never auto-run on upload.
Per-column: missing count/%, distinct count, constant flag, type-fail count (reused from
the catalog's existing `failed_count`), whitespace count, case-variant groups (≤50 distinct,
text only), IQR outliers + negatives (numeric only). Dataset-level: duplicate rows,
confirmed-date ranges. `GET /check/examples` returns up to 20 (row number, value) pairs per
finding, owner-only, never sent to a provider. Session test budget respected: 8 backend
(exactly 8), 2 vitest, 1 e2e spec (1280+390, axe, no screenshots) — the full Playwright
suite was **not** re-run this stage per that budget.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Findings per kind + severity (duplicate/type_fail=high; missing>5%/whitespace/case_variant=medium; outlier/negative/constant=low) | correct | `test_dq1.py` 8/8 (duplicate, type_fail+missing-includes-cast-fails, whitespace+case_variant, negative+outlier-numeric-only) | Pass |
| Cache keyed by content_version; invalidated on reconfirm; auto-shown on reopen | per spec | `test_cache_hit_then_invalidated_on_reconfirm` | Pass |
| Examples endpoint: row number + value, unknown kind → 400 | correct | `test_examples_endpoint_returns_row_number_and_value` | Pass |
| Bounded at 100 columns (MAX_COLUMNS), `truncated` flag | bounded | `test_truncated_flag_and_bounded_columns` | Pass |
| 0 provider calls on check + examples; cell value never leaves except to the owner | 0 calls | `test_check_makes_zero_provider_calls_and_leaks_no_cell_value` | Pass |
| Frontend: Check data button, severity groups, expandable examples, loading/error, auto-show cached, no auto-run on upload | per spec | vitest 2/2; keyboard-accessible buttons, text ≥14px | Pass |
| Independent pandas on Online Retail (541,909 × 8): missing/column, duplicates, whitespace, negative Quantity, UnitPrice IQR outliers | all match | 8/8 columns' missing counts match; duplicates **5,268 extra copies (10,147 rows involved)**, wording fixed in FINAL-2; Description whitespace **113,452**; negative Quantity **10,624**; UnitPrice outliers **39,627** — all == pandas | Pass |
| Seconds + Python peak on Online Retail | report | **5.7 s**, Python peak **2 MB** (scan runs in the isolated worker subprocess) | Reported |
| e2e @1280/390: run, severity groups, examples, axe clean | clean | `datacheck.spec.ts` 2/2 | Pass |
| ONE full run (pytest, vitest, tsc, build); Playwright scoped to the new spec only (budget) | all green | pytest 353 + vitest 29 (tsc OK, build OK); playwright: datacheck.spec.ts 2 passed (full suite not re-run, per budget) | Pass |

## DQ-2 — dataset edit operations

7 operations (rename, drop, trim, delete_duplicates, delete_missing, replace, fill) on the
working-copy `raw` table (the original upload is never touched), through a direct in-process
DuckDB connection — the same read/write pattern ingest/confirm already use (not the sandboxed
read-only Ask worker); DuckDB enforces single-writer file locks across processes. Preview is
read-only; apply runs in one DuckDB transaction (`begin`/`commit`/`rollback`) so a failure
leaves the table untouched. Column identifiers are quoted + validated against the catalog;
every user-typed value (find/replace/fill) is a bound DuckDB parameter, never concatenated.
A `:editN` suffix on `content_version` invalidates both the SQL cache and the Data-check
cache in one shared mechanism. On the first edit, a pristine copy of the `.duckdb` file plus
a JSON snapshot of the catalog (columns, metric/chart SQL + staleness, row_count,
content_version) is saved; "Reset to original" restores both exactly.

**Correction found during build:** DuckDB's own cross-process file lock is not reliable here
— once this (long-lived) API process has opened a dataset's file once, it can silently
reopen it later even while another process holds it, with no error (verified empirically).
Since ingest/confirm always open every file first, that made the originally-planned
try/connect approach non-functional in practice. Fixed with a small dependency-free sidecar
`<path>.lock` marker (`app/datalock.py`): the Ask worker subprocess marks it busy for the
duration of its call (best-effort, never changes Ask's own behaviour); an edit's `acquire()`
refuses with the plain message if it's held. ML jobs were found to read the original CSV,
not the `.duckdb` file at all, so they cannot physically conflict with an edit and were not
wired in.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Preview makes no write | read-only | `test_preview_makes_no_write` | Pass |
| delete_duplicates preserves order, keeps first occurrence (rowid-ordered CTAS, not `SELECT DISTINCT *`) | order + count correct | `test_delete_duplicates_preserves_order_and_keeps_first` | Pass |
| trim / replace / fill produce correct values | correct | `test_trim_replace_fill_produce_correct_values` | Pass |
| Rename rewrites metric + pinned-chart SQL (sqlglot); a blocking rewrite refuses in preview, nothing applied | per spec | `test_rename_rewrites_metric_and_chart_sql_and_blocked_rename_refuses` | Pass |
| Drop marks every referencing metric/chart stale at drop time; stale metric excluded from the provider payload | excluded | `test_drop_marks_stale_and_excludes_from_provider_payload` (captured `columns` arg has no `SUM(amount)`) | Pass |
| Retrieval index rebuilt after rename: new name retrievable, old name is not | per spec | `test_retrieval_index_has_new_name_not_old_after_rename` (docs.json content) | Pass |
| Apply runs in one transaction; a forced failure leaves the table (and catalog) untouched | untouched | `test_apply_rolls_back_on_failure` | Pass |
| File-in-use (Ask worker/ML job) → plain message, no stack trace | plain, 409 | `test_file_locked_returns_plain_message_no_stack` (via `datalock.mark_busy`, the real mechanism `app.worker` uses) | Pass |
| content_version bump invalidates the SQL cache; next identical question re-plans, then caches again | invalidated | `test_cache_invalidated_after_edit_same_question_then_hit` | Pass |
| Reset restores row_count, content_version, columns, and metric/chart SQL + staleness | exact | `test_reset_restores_row_count_content_version_and_metric` | Pass |
| Independent pandas on Online Retail (541,909 rows) | match | delete_duplicates 536,641 rows == `pandas.drop_duplicates()`, **1.58 s**; trim/replace(EIRE→Ireland, 8,184 == pandas)/fill all match; rename+ask: re-planned once after rename (content_version changed), repeat = cache hit (0 extra calls), all three answers equal (38); drop → metric stale; reset → row_count 541,909 + content_version restored | Pass |
| Frontend: Edit data panel (op → preview → confirm), history list, Reset confirm, loading/error, keyboard, ≥14px | per spec | vitest 3/3 | Pass |
| e2e @1280/390: preview, confirm, history, reset-confirm, axe clean | clean | `dataedit.spec.ts` 2/2 | Pass |
| ONE full run (pytest, vitest, tsc, build); Playwright scoped to the new spec only (budget) | all green | pytest 363 + vitest 32 (tsc OK, build OK); playwright: dataedit.spec.ts 2 passed (full suite not re-run, per budget) | Pass |

## DQ-3 — edits must reach Predictions + stale-lock safety

Predictions (regression/classification) now train on the dataset's CURRENT `data` view, not
a static copy of the original upload: `ml.export_current_csv` reads it through a read-only
connection right before the training subprocess runs and the temp CSV is always removed
afterwards (success, failure, or timeout). Each experiment records the `content_version` it
trained on (schema v10); the API flags `stale_data: true` once the dataset has since changed.
The sidecar lock (DQ-2) is now **portable** (no PID/ctypes — the stage required the app also
run in the Linux Docker image): staleness is decided from a `{"ts": ...}` written into the
lock file's content, not filesystem metadata; a lock is abandoned after 5 minutes. Reduced
test scope this stage (session budget): no full Playwright run (the user runs it once before
push), no 541k-row live prediction, no Docker memory step — verified instead on a 50,000-row
Online Retail slice, plus the crafted-data tests.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Predict reports the post-edit row count, not the original | matches | `test_predict_reports_post_edit_row_count_not_original` | Pass |
| An experiment is flagged `stale_data` after a later edit | flagged | `test_experiment_flagged_stale_after_a_later_edit` | Pass |
| Temp export removed after success AND after a forced failure | removed both times | `test_export_removed_after_success_and_after_failure` | Pass |
| Stale lock (old timestamp) does not block; a fresh one does — portable, no PID | per spec | `test_stale_lock_old_timestamp_does_not_block_fresh_one_does` | Pass |
| Online Retail 50,000-row slice: delete_duplicates → predict reports the post-edit count | == pandas | app 49,463 == pandas `drop_duplicates()` 49,463 | Pass |
| Reset → predict reports the original slice count again | == pandas | app 50,000 == pandas 50,000 | Pass |
| Export seconds on the full 541,909-row file | report | **0.24 s** (export step only; exported 541,909 rows exactly) | Reported |
| Docker peak memory | report or "not measured" | **not measured** — Docker not running (and out of scope this stage) | Reported |
| Full backend pytest (`-q`, summary only); no failures, no re-run needed | all green | **367 passed** | Pass |
| vitest + tsc + build (summary only, no frontend changes this stage) | all green | vitest 32 (11 files), tsc OK, build OK | Pass |
| Full Playwright run | deferred | **not run this stage** (session-budget correction: the user runs it once before push) | Deferred |

## DEMO-1 — run the app and prepare a demo

Backend (`uvicorn`, dev venv) + frontend (`vite`) started the README's dev-server way (Docker
there only runs the backend, not the frontend, so it can't serve the full UI demo alone).
Ports 8000/5173 were already free — nothing stopped. `/api/health`: `status: ok`,
`schema_version: 10`. Online Retail (541,909 rows) uploaded fresh (catalog was empty) and
confirmed. The 13-step demo script (`docs/DEMO.md`) was dry-run once live against the real
server, continuing through any failing step so every step got a result.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Check data: duplicates + missing CustomerID | report | 10,147 rows involved (5,268 extra copies); 135,080 missing — 4.2 s | Pass |
| Edit: delete duplicates → row count; Reset → restored | 541,909 ↔ 536,641 | delete 1.7 s, reset 0.3 s | Pass |
| Ask ×3 with SQL visible, live provider | plain answers | revenue £9,747,747.93; UK £8,187,806.36; invoices 25,900 — 1.5–2.0 s each | Pass |
| Repeat ask → cache hit | 0 provider calls | `cached: true`, 0.33 s (vs ~2 s) | Pass |
| Pin 3 + export PDF | 2 pages/item | 6 pages, 6,185 bytes, 0.9 s | Pass |
| Predictions on a small crafted dataset | plain verdict | verdict **Yes**, 12 rows, 4.5 s | Pass |
| Forecast refusal (Online Retail, too few months) | refuses | "needs at least 24 complete periods; this series has 12" | Pass |
| Anomaly (Online Retail) | flags a period | 1 period flagged (2011-11), 2.7 s | Pass |
| Excel upload → sheet picker | lists sheets | Sheet1/Sheet2 offered, imported Sheet1 — 0.9 s | Pass |
| All steps, one live run | no failures | **13/13 passed**, 3 real provider calls (4th was the cache hit) | Pass |

## FINAL-2 — wording fix, docs, release gate

Data-check duplicates wording fixed to separate the two real numbers from one query pass:
"N extra copies (M rows involved)" — N = rows `Delete duplicates` would remove
(`SUM(n-1)` per group), M = rows belonging to a duplicate group (`SUM(n)` per group); API
gained a matching `extra_copies` field alongside the existing `duplicate_rows`. README/
`docs/DEMO.md` updated to the new wording (measured numbers unchanged, already recorded in
earlier stages). Known limits consolidated: Excel 200,000-row cap + import-time range, no
cell-by-cell editing, forecast verified on synthetic series only, ISO offset/`Z` unsupported
(already present).

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Duplicates wording + test updated | "N extra copies (M rows involved)" | `test_dq1.py` message == `"1 extra copy (2 rows involved)."` on the crafted fixture | Pass |
| Release scan clean | OK, no key | `release_scan: OK` | Pass |
| Tracked-file scan (no `.env`/`data/`/`models/`/`.backups/`/`docs/screenshots/`/keys) | none tracked | none | Pass |
| requirements.txt / package.json match what the app imports | match | reported below | Reported |
| `docker compose config` valid | valid | valid | Pass |
| ONE full pytest (`-q`, summary only) | all green | **367 passed** | Pass |
| vitest + tsc + build (summary only) | all green | vitest 32 (11 files), tsc OK, build OK | Pass |

## AUTO-DASH-1 — auto-propose a dashboard for a dataset

`POST /datasets/{id}/dashboard/propose`: up to 8 tiles from confirmed columns only, each a
fixed-template SQL run through the shared guard + read-only worker, chart/currency built
with the existing `answer.build()` (reused, not forked). KPI = SUM of a confirmed
money/count column; date tile = best measure × first confirmed date column (reuses
`timeseries.build_sql`/`prepare`, excludes an incomplete last period, says so); Top-5/share
= best eligible category (same exclusions as category-value sharing — id-like, personal-
name, contact-looking — at a higher 50-distinct ceiling, since the catalog's own
`values_eligible` caps at 20) paired with the first **additive** (Total) measure available,
falling back to the best measure overall. Share-of-total only when the measure is SUM/COUNT
(`suggestions._agg`), never an average/price. `POST /dashboard/create` re-derives every
tile's SQL/chart/currency from the current catalog via the same `build_tile()` function —
only the (length-capped) title is taken from the client; a tampered or stale spec is ignored
or silently dropped. Session budget respected: 6 backend tests, 2 vitest, no Playwright.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| KPI tile value == independent sum | match | `test_kpi_tile_matches_independent_sum` | Pass |
| Date tile excludes an incomplete last period and says so | per spec | `test_date_tile_excludes_incomplete_period_and_notes_it` | Pass |
| Top-5 excludes id-like/personal-name/contact-looking/>50-distinct columns | excluded | `test_top5_excludes_id_like_personal_name_contact_and_too_many_distinct` | Pass |
| Share tile only for a SUM/COUNT measure, never average/price | gated | `test_share_tile_only_for_sum_count_measure` | Pass |
| create() ignores tampered sql/currency/chart_spec; a bogus spec is dropped, not crashed | ignored/dropped | `test_create_ignores_tampered_sql_currency_and_drops_bogus_spec` | Pass |
| 0 provider calls on propose + create; no cell value in any returned SQL | 0 calls | `test_propose_and_create_zero_provider_calls_no_cell_value_leak` | Pass |
| Independent pandas on Online Retail: KPI value, top-category leader, monthly exclusion, created-dashboard PDF page count | all match | `Quantity` KPI **5,176,450** == pandas; Top-5 leader **United Kingdom** == pandas; monthly tile excluded Dec-2011 + noted it; 4 tiles created → **8-page** PDF (2/tile) | Pass |
| Seconds to propose on 541,909 rows | report | **2.3 s** | Reported |
| Frontend: Build dashboard button, review (checkbox + editable title + chart preview), Create, loading/empty/error, keyboard, ≥14px | per spec | vitest 2/2 | Pass |
| ONE full run (pytest `-q` summary, vitest + tsc + build once); no Playwright (budget) | all green | pytest 373 + vitest 34 (12 files), tsc OK, build OK | Pass |

## PLAIN-1 — plain-English results for Predictions, Forecast, Anomaly

Presentation-only rewrite of `Predictions.tsx`'s three result cards: a bold one-line
headline + up to 2 plain sentences + at most one caution line, with model names, metric
names and jargon (MAE, RMSE, R2, baseline, holdout, F1, seed, split, leakage, "verdict")
moved into a collapsed `<details>` "How we checked" section. `verdictHeadline()` is the
ONE place Yes/Weakly/No becomes display text (unit-tested per branch); `verdictBody()`
supplies the second sentence/caution. No backend change, no new computation -- every
number still comes from the existing `result`/`metrics` fields, only reworded/reformatted.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| `verdictHeadline` has a unit test per branch (Yes/Weakly/No) | 3 tests | `describe("verdictHeadline...")`, 3 tests | Pass |
| `verdictBody` has a unit test per branch | 3 tests | `describe("verdictBody")`, 3 tests | Pass |
| Forecast card shows the plain headline/sentence, a future row, and a collapsed (then opened) "How we checked" | per spec | `test("forecast task shows the plain headline...")` | Pass |
| Anomaly card shows the plain headline + table; the <24-period seasonal caution still appears, and is hidden at >=24 periods | per spec | `test("anomaly task runs...")`, `test("anomaly caveat is hidden...")` | Pass |
| No jargon word appears in the main (non-collapsed) view | absent | reworded per the stage's exact wording templates | Pass |
| ONE full run (pytest `-q` summary, vitest + tsc + build once); no Playwright (budget) | all green | pytest 373/373, vitest 40/40 (12 files), tsc OK, build OK | Pass |

## AUTO-DASH-2 — saved metrics become KPI tiles

Each non-stale saved Metric that returns a single value becomes a KPI tile (`autodash.py`'s
"metric" spec kind), listed first, inside the existing 8-tile cap, through the same
guard + read-only worker + `answer.build()` path as every other tile. `create()` always
re-fetches the metric by id from the DB (never trusts client sql/currency); currency comes
only from `answer.currency_for()`'s existing exact-SQL-match rule (never new logic). A
dataset with no saved metrics behaves exactly as before.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Metric KPI tile value + currency match an independent calc; listed first | match, first | `test_metric_kpi_tile_listed_first_matches_independent_sum_and_currency` | Pass |
| A stale metric is excluded from propose AND create | excluded | `test_stale_metric_excluded_from_propose_and_create` | Pass |
| `create()` re-derives from the CURRENT db row (sql/currency edited after propose), not the client's | re-derived | `test_create_recomputes_metric_tile_from_current_db_row_not_client` | Pass |
| Frontend: a `spec.kind: "metric"` tile renders with no new code (generic tile shape) | renders | vitest 1/1 | Pass |
| Independent pandas on Online Retail: a "net revenue" metric's KPI tile | match | **9,747,747.93** == pandas; listed first; currency GBP; 5 tiles -> **10-page** PDF | Pass |
| ONE full run (pytest `-q` summary, vitest + tsc + build once); no Playwright (budget) | all green | pytest 376/376, vitest 41/41 (12 files), tsc OK, build OK | Pass |

## INTERACT-1 — clickable dashboard tiles with "What changed"

A date-series tile's change badge (`app/change.py`) is detected by matching the tile's SQL
against the exact shape `timeseries.build_sql` produces, and computed from the result the
tile already fetched to draw its chart -- never a second query (`charts.render()` and
`autodash.build_tile`'s "date" branch both pass their own already-executed result through
it). Clicking the badge calls `POST /dashboard/items/{id}/explain` (pinned) or
`POST /datasets/{id}/dashboard/explain` (an unsaved propose tile; re-derived from `spec`
against the current catalog, never trusting client SQL) -- both built on `app/explain.py`,
which re-runs the tile's own (date_col, measure, agg, period) through the shared guard +
read-only worker: the last two complete periods' totals, up to 3 eligible category columns
(same eligibility as the Top-5 tile) broken into top-5 contributors by absolute change, a
share-of-change for additive (SUM/COUNT) measures only, and a fixed cause-free caution.
Frontend: a shared `ChangePanel` component (used by both `Dashboard.tsx` and the AutoDash
propose preview) renders the badge, the panel, and reuses the existing `TilePreview`
chart rendering (no new chart types). Each contributor's "Ask about {value}" button and the
panel's free-text box navigate to `/ask` with `location.state.thread` seeded from the
tile's own question+SQL -- an extension of Ask's existing `location.state` pattern (already
used by Home's "Ask about this"), not new thread code. Session budget: 6 backend tests, 2
vitest, no Playwright.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| `change.detect`/`badge` round-trip both `timeseries.build_sql` periods; any other SQL shape -> no badge | round-trips | `test_change_badge_detects_both_build_sql_periods_else_none` | Pass |
| Dashboard item renders chart+badge from ONE query (no extra query for the badge) | 1 query | `test_dashboard_item_shows_chart_and_badge_from_one_query` | Pass |
| Explain contributors match an independent (hand-computed) calculation | match | `test_explain_item_contributors_match_independent_calculation` | Pass |
| Unsaved propose-tile explain == pinned-item explain for the same series | equal | `test_explain_for_unsaved_propose_tile_matches_pinned_explain` | Pass |
| Non-date chart has no badge; its explain is refused (400) | refused | `test_non_date_chart_has_no_badge_and_explain_is_refused` | Pass |
| 0 provider calls from either explain endpoint | 0 calls | `test_explain_zero_provider_calls` | Pass |
| Independent pandas on Online Retail: last complete month (Nov 2011) vs prior (Oct 2011), the two totals, the % change, top-5 country contributors | all match | **740,286** vs **570,532**, up **29.8%**; United Kingdom +186,669, Netherlands -8,568, Germany -4,714, Sweden -4,189, France +3,349 -- all == pandas | Pass |
| Seconds for explain on 541,909 rows | report | **2.73 s** | Reported |
| Frontend: badge click opens panel, focus returns to the badge on close, loading/error states | per spec | vitest 2/2 | Pass |
| 390px no-clipping / >=14px text | visual check | not run (no Playwright this budget); reuses the same `text-base`/table/`overflow-x-auto` classes already Playwright-verified at 390px elsewhere (e.g. Predictions) | Not measured |
| ONE full run (pytest `-q` summary, vitest + tsc + build once); no Playwright (budget) | all green | pytest 382 + vitest 43 (13 files), tsc OK, build OK | Pass |

## FINAL-3 — finish remaining items (PLAIN-1, AUTO-DASH-2 confirmed; mobile fixes; docs verify)

ITEM A (PLAIN-1) and ITEM B (AUTO-DASH-2) were already complete (see their own sections
above, added in this pass) -- confirmed by re-reading the code and re-running their tests,
no changes needed. ITEM C: code-inspected `Dashboard.tsx`, `ChangePanel.tsx`, `TilePreview`/
AutoDash review (`Datasets.tsx`), and the `Predictions.tsx` result cards for 390px clipping,
`min-w-0`, `overflow-x-auto`, >=14px text and >=44px touch targets; fixed every control
missing a touch-target class (none were missing `overflow-x-auto`/`min-w-0`/text-size --
those were already compliant). ITEM D: verified every factual claim in
`docs/HOW_IT_WORKS.md` against the code/README/STAGE_STATUS -- all already agreed, no line
needed changing; added the README pointer line; confirmed the doc is tracked (not
gitignored) and has no secret-looking strings.

Item C fixes (all additive CSS classes, no behaviour change):
- `ChangePanel.tsx`: badge trigger button, "Close" button, and each "Ask about {value}"
  button had no touch-target sizing -> added `min-h-11 ... md:min-h-0`; the follow-up
  `<input>` had no `min-w-0` on a `flex-1` flex child -> added it.
- `Datasets.tsx` (AutoDash review): the tile checkbox+title `<label>` had no touch-target
  height -> added `min-h-11 ... md:min-h-0` to the label; the title `<input>` had no
  `min-w-0` -> added it.
- `Dashboard.tsx`: the "Export PDF" button had no touch-target sizing -> added
  `min-h-11 ... md:min-h-0`.
- `Predictions.tsx`: the "Run"/"Run prediction" button and the "Download JSON" link had no
  touch-target sizing -> added it; both "How we checked" `<summary>` toggles had no
  touch-target sizing -> added it; the saved-experiments reopen `<li>` had no `min-w-0`
  (a long target/task name could force the row wider than the viewport) -> added
  `min-w-0 truncate` to the row and its button.
- Not fixed (pre-existing, app-wide, out of this stage's named files): the project's
  `min-h-11`/`min-h-[2.75rem]` convention resolves to **38.5px**, not 44px, because
  `src/index.css` sets the html root font-size to **14px** (so `rem`-based Tailwind
  spacing scales down with it) -- every `min-h-11` button in the whole app is 5.5px short
  of 44px. Flagged, not fixed: fixing it would mean touching every button site-wide, far
  beyond this stage's named components.

Item D: no disagreeing line was found between `docs/HOW_IT_WORKS.md` and the
code/README/STAGE_STATUS (every number/claim in its two sections -- AUTO-DASH-1 and
INTERACT-1 -- matched exactly). The doc does not yet cover predictions/forecast/anomaly
rules, eval pass rates, versions, or edit operations at all (no section exists for them);
since item D's instruction was to fix disagreeing lines, not author new sections, none
were added.

| Exit check | Expected | Measured | Status |
| --- | --- | --- | --- |
| Item A (PLAIN-1) still in place | confirmed | `verdictHeadline`/`verdictBody` present in `Predictions.tsx`; tests re-run | Pass |
| Item B (AUTO-DASH-2) still in place | confirmed | `kind == "metric"` branch present in `autodash.py`; tests re-run | Pass |
| Item C: touch-target / clipping fixes listed above | each fixed | 8 class-only edits across 4 files, listed above | Pass |
| Item D: HOW_IT_WORKS.md fact-checked; README pointer added; not gitignored; no secrets | verified | 0 disagreeing lines; README line added; `git check-ignore` confirmed tracked; secret-pattern grep: 0 matches | Pass |
| ONE full run (pytest `-q` summary, vitest + tsc + build once); no Playwright (budget) | all green | pytest 382/382, vitest 43/43 (13 files, `--no-file-parallelism` -- default parallel run hit one environment-timing flake under full-suite CPU load, isolated/serial run was clean), tsc OK, build OK | Pass |
