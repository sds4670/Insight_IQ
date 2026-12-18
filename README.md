# InsightIQ

Plain-English data Q&A for small-business owners. Upload a CSV, confirm how each column
should be read (types, units, currency, date format), then ask questions in ordinary
language and get an answer with the exact SQL behind it. Owners can save named metrics,
run simple predictions (regression / classification), save answers as charts, pin them to a
per-project dashboard, and export a PDF — all on their own data.

See [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) for how it works.

The LLM is **optional** and its key is **server-side only**. Saved answers and every
non-LLM feature work without a provider configured. What leaves the machine, and what never
does, is documented in [docs/SECURITY_AND_PRIVACY.md](docs/SECURITY_AND_PRIVACY.md) — in
short, **no cell values or result rows are ever sent to the provider**.

## Architecture

React 19 + TypeScript + Vite + Tailwind + Recharts · FastAPI (Python 3.12) + Pydantic +
SQLAlchemy · SQLite catalog + one read-only DuckDB file per dataset · Docker Compose
(container limited to 2 GB / 1 CPU) · pytest, Vitest, Playwright, axe. Query execution runs
in a separate, read-only subprocess with a memory limit, timeout, and result caps.

## How to run

Prerequisites: Python 3.12, Node 20+. Retrieval uses a **local** embedding model
(`all-MiniLM-L6-v2`); place it under `models/` (git-ignored) for the retrieval feature. The
app runs without it, and without any LLM.

### Backend (API on :8000)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env            # then fill in LLM_* if you want the LLM (optional)
uvicorn app.main:app --port 8000
```

`.env` is git-ignored and must never be committed. Copy it from
[backend/.env.example](backend/.env.example), which lists the variable names
(`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`) with empty values.

### Frontend (dev server on :5173, proxies `/api` → :8000)

```bash
cd frontend
npm install
npm run dev
```

### Docker

```bash
docker compose up --build       # builds and runs the backend (API on :8000), capped 2 GB / 1 CPU
```

Compose mounts `./models` read-only for the embedding model and sets offline mode.

## Measured

Copied only from [docs/EVAL.md](docs/EVAL.md) and
[docs/STAGE_STATUS.md](docs/STAGE_STATUS.md). This is a record of measured pass counts on a
**fixed** question set, not an accuracy claim for arbitrary questions.

**Setup.** One model (`openai/gpt-oss-120b`), temperature 0, prompt `sql-grounding-v3` /
workflow `bounded-repair-v3`, run 2026-11-29 with `EVAL_MODE` on (cache bypassed). 26
questions across 3 datasets (online-retail 10, taxi 8, NYC payroll 8), each asked with
retrieval on and off. A cell is **pass** only when the executed result matched a value
computed independently in pandas/SQL (relative tolerance 1e-6; date labels compared at the
expected's granularity; a few a-priori alternative definitions accepted).

**Graded: 120 / 156 cells** (status was stable across repeated runs, so the remaining
cells were not needed).

| dataset / mode | cells | pass | ambiguous_pass | clarified | fail | empty_null |
| --- | --- | --- | --- | --- | --- | --- |
| retail / on | 30 | 24 | 0 | 0 | 6 | 0 |
| retail / off | 30 | 24 | 0 | 0 | 6 | 0 |
| taxi / on | 12 | 12 | 0 | 0 | 0 | 0 |
| taxi / off | 16 | 16 | 0 | 0 | 0 | 0 |
| payroll / on | 16 | 10 | 0 | 0 | 6 | 0 |
| payroll / off | 16 | 12 | 0 | 0 | 2 | 2 |

**Retrieval on vs off: no measurable difference.** Pass-count ranges were equal (retail) or
100% (taxi); payroll differed by a single question in one direction. The effect is
question-specific, not a uniform benefit.

**The `aov` and `top5_products` fails (retail) are definition differences, not wrong
computation:**

- `aov` (average order value): the model divides net revenue after excluding cancellations
  by invoices (534.40); the independent definition counts differently. The gap is only how
  cancellations are handled.
- `top5_products`: the model groups by product description rather than by stock code, so the
  top-5 ranking differs from the independent one.

A prompt change (`sql-grounding-v4`) was tried to address the grouping and averaging cases
and **reverted**: it fixed none of these and introduced one regression. Details and the kept
`eval/results/v4/` record are in [docs/EVAL.md](docs/EVAL.md).

## Known limits

- **Filter literals are guessed unless the owner opts in.** By default, category/column
  *values* are never sent to the provider, so a filter on a specific value (e.g. a country
  or product name) relies on the model guessing the literal and can be wrong. The owner can
  turn on **category-value sharing** (C1) per dataset, which sends the distinct value
  *names* (never rows or numbers) of eligible short-text columns they tick; this helps the
  model use exact literals. It is off by default and documented in the privacy doc.
- **Mixed-unit columns** (e.g. a salary column mixing annual / daily / hourly rates) are
  caught only when the owner writes a description for the column, and even then not reliably.
- **ISO timestamps with a timezone offset or `Z`** (e.g. `...+05:00`, `...Z`) are not
  supported — such a column stays text and is not treated as a date.
- **A date column must parse 100%** of its non-missing values to be typed as a date;
  otherwise it stays text.
- **ML container peak memory was not measured under Docker** (Docker was not running); only a
  local, torch-free worker peak (~303 MB) was measured, against a 2 GB container cap.
- **Excel import is capped at 200,000 data rows** (CSV stays 1,000,000); import time is
  minutes and machine-dependent, measured at **~474–580 s for 200,000–541,909 rows**.
- **No cell-by-cell editing.** Edit data offers whole-column/whole-dataset operations
  (rename, drop, trim, delete duplicates/missing, find & replace, fill) with preview then
  confirm — never a spreadsheet-style grid.
- **Forecast was verified on a synthetic series only** (a labelled 48-month trend+seasonality
  series), not against a live, real-world forecast; Online Retail itself is too short
  (~12 months) to forecast and correctly refuses.

## Built in P4 (measured)

- Save an answer as a chart (no result rows stored; reopen re-runs the guard and
  re-executes on current data), rename, delete; project-scoped.
- One default dashboard per project: pin / unpin (max 20), listed in pin order.
- PDF export (local reportlab, 0 provider calls): exactly two pages per pinned item
  (summary + calculation). Verified by an independent pypdf check on a live Online Retail
  export — revenue £9,747,747.93, invoices 25,900, top country United Kingdom, the SQL text
  present, and no currency symbol on the unprovable invoice count.

## Built in ASK-UX-2 (measured)

- A collapsed "Explain this answer" built **only** from the executed result rows (0 provider
  calls): number of groups, highest/lowest group, a per-group average, and a top-as-share-of-
  total line **only** when the measure is an additive SUM/COUNT with no LIMIT (never for
  AVG/MIN/MAX, COUNT(DISTINCT), a ratio, or a percent column). A pandas number-check on a live
  Online Retail run matched every number — e.g. United Kingdom is **84.0%** of £9,747,747.93
  revenue across 38 countries; top 5 products by quantity (LIMIT) show no share.
- Up to three template "Next questions" (break down by another eligible category, the top
  item by month when a date column is confirmed, which group is lowest); clicking one asks a
  normal thread follow-up. No provider text is used to build either.

## Built in XLSX-1 (measured)

- Import `.xlsx` (read-only streaming, cached values only — formulas are never evaluated;
  `openpyxl` + `defusedxml`). A workbook with more than one visible, non-empty sheet shows
  a sheet picker (hidden sheets are not offered); the dataset is named "<file> - <sheet>".
- Rejected with plain messages: `.xls` / `.xlsm` / `.xlsb`, password-protected/encrypted,
  a non-xlsx (e.g. a CSV renamed `.xlsx`), and a zip over 300 MB declared **or actual**
  decompressed (a forged header is caught by the actual-bytes scan). The chosen sheet still
  obeys the 60 MB / 1,000,000-row / 100-column limits.
- The chosen sheet becomes one UTF-8 CSV fed to the existing CSV ingest path. Verified on a
  541,909-row Online Retail workbook: rows 541,909, net revenue £9,747,747.93, distinct
  InvoiceNo 25,900, and `CustomerID` stored as "17850" (not "17850.0"); the date column
  detects as ISO and confirms to TIMESTAMP.
- Import speed: Excel import is **minutes, machine-dependent** — measured **~474–580 s for
  200,000–541,909 rows** (Python peak ~195–519 MB; this dev machine showed large run-to-run
  variance, so treat as a range, not a single figure). openpyxl's pure-Python parse plus the
  DuckDB ingest is the floor; after the XLSX-1b work (openpyxl `values_only` fast path, a
  regex scan replacing an ElementTree pass) it is down from ~33 min. Excel imports are capped
  at **200,000 data rows** (CSV stays 1,000,000). `calamine` (a Rust reader, ~5–10× faster)
  is a known option **not** adopted, to avoid a new dependency. Container memory not measured
  (Docker not running during the import measurement).

## Built in EXT-1 (measured)

- Two new Predictions tasks (0 provider calls, scikit-learn/numpy/pandas only, no
  statsmodels/prophet). The period aggregation runs through the shared SQL guard + read-only
  worker; the model math runs in the isolated ML subprocess.
- **Forecast a metric over time**: pick a confirmed date column + numeric column +
  aggregation + period (month, or week with ≥104 weeks). Refuses with a plain message if the
  date is unconfirmed, < 24 periods, or > 20% gaps; an incomplete last period is excluded.
  Seasonal-naive baseline vs Ridge(trend + period-of-year); verdict by MAE improvement
  (≥30% Yes / ≥10% Weakly / else No) on a holdout of the last 20% (min 6). The next-6 line is
  a refit on all periods; the interval is an approximate 80% band. Verified on a synthetic
  48-month series (baseline/Ridge MAE equal an independent sklearn recompute) and on Online
  Retail (12 complete months after excluding the incomplete Dec-2011; forecast correctly
  **refuses** at < 24 periods).
- **Find unusual periods** (anomaly): robust z (median/MAD > 3.5) + % deviation vs the
  trailing median of the previous 6 periods; needs ≥ 12 periods; wording "unusual compared
  with nearby periods". On Online Retail the flagged month matched an independent numpy MAD
  computation. The monthly aggregated series equals pandas to 2 decimals.
- Docker ML memory (image rebuilt): one prediction + one forecast ran in **8.0 s** wall at a
  peak container memory of **557 MiB of 2048 MiB** (2 GB limit).

## Built in DQ-1 (measured)

- "Check data" on a dataset: missing/distinct counts, type-fail counts (from the existing
  catalog), whitespace, same-text case variants, IQR outliers and negative values (numeric
  only), and dataset-level duplicate rows + confirmed-date ranges. All SQL is generated
  server-side and run through the same guard + read-only worker Ask uses (one addition to
  the shared function allowlist: `PERCENTILE_CONT`, for IQR quartiles) — 0 provider calls.
  Findings are plain-worded and ordered by severity; up to 20 example rows per finding are
  fetched on demand and shown only to the owner. The result is cached per dataset, keyed to
  its `content_version`, and shown automatically when the dataset is reopened (never
  auto-run on upload).
- Verified independently against pandas on Online Retail (541,909 rows × 8 columns): every
  column's missing count, duplicates (**5,268 extra copies, 10,147 rows involved**),
  `Description` whitespace (**113,452**), negative `Quantity` (**10,624**), and `UnitPrice`
  IQR outliers (**39,627**) all matched exactly. The check ran in **5.7 s** at a Python peak
  of **2 MB** (the scan itself runs in the isolated worker subprocess, not the API process).

## Not built (and not claimed)

- Clustering; multi-series forecasting; holidays/regressors. The forecast interval is
  approximate (± 1.28 × holdout-residual std), not a calibrated prediction interval.
- AI-written numbers or narrative: the Explain panel is deterministic (computed from the
  result rows), and the app answers the question asked rather than volunteering findings.
- User accounts and hosting (this is a local/self-run app).

## Built in DQ-2 (measured)

- Dataset edit operations on the working copy (the original upload is never modified):
  rename/drop a column, trim whitespace, delete exact-duplicate rows (order-preserving,
  first occurrence kept) or rows missing a value, find & replace, fill missing values. Each
  has a read-only preview, then an explicit confirm; apply runs in one DuckDB transaction
  (a failure leaves the table untouched). Renaming rewrites any saved metric's or pinned
  chart's SQL (and refuses up front if that would break one); dropping marks referencing
  metrics/charts stale and excludes them from the next Ask's provider payload. A `:editN`
  content-version suffix invalidates the SQL cache and the Data-check cache together. "Reset
  to original" restores the file and the catalog (columns, metric/chart SQL, staleness,
  row count, content version) from a one-time pristine snapshot.
- Verified independently against pandas on Online Retail (541,909 rows): deleting exact
  duplicates matched `pandas.drop_duplicates()` exactly (536,641 rows) in **1.58 s**; trim,
  find/replace (8,184 matches), and fill all matched pandas; renaming a column and asking
  the same question showed the expected pattern — re-plan once (content_version changed),
  then a cache hit with 0 further provider calls, with the same numeric answer before and
  after the rename; dropping a column used by a saved metric marked it stale; reset restored
  the original row count and content_version exactly.
- **Found during build:** DuckDB's cross-process file lock is not reliable on this platform
  once the API process has opened a dataset's file once (verified empirically) — ingest
  always does this, so the originally-planned detection would rarely fire. Fixed with a
  small dependency-free sidecar lock file that the Ask worker marks busy and an edit
  respects, returning a plain "Dataset is in use" message instead of a stack trace.

## Built in DQ-3 (measured)

- Predictions (regression/classification) now train on the dataset's **current** data
  (after edits/resets), not a frozen copy of the original upload: the live typed view is
  exported to a temp CSV right before training and always deleted afterwards, success or
  failure. Each experiment records the data version it trained on and is flagged once the
  dataset has since changed.
- The sidecar lock from DQ-2 is now portable (a content timestamp, not a PID/OS call), so it
  also works in the Linux Docker image; an abandoned lock expires after 5 minutes.
- Verified independently against pandas on a 50,000-row Online Retail slice: after
  `delete_duplicates`, a prediction reported **49,463** rows (== pandas `drop_duplicates()`);
  after `reset`, it reported the original **50,000** again. Exporting the full 541,909-row
  dataset for training took **0.24 s**. Docker memory was not measured this stage (out of
  scope; not running locally).

## Built in AUTO-DASH-1 (measured)

- "Build dashboard" auto-proposes up to 8 tiles from a dataset's **confirmed** columns only
  — KPI totals, a monthly series, a Top-5-by-category, and a share-of-total — with 0
  provider calls: every tile's SQL is a fixed template, run through the same guard and
  read-only worker as Ask, and its chart/currency reuse the existing answer-building code
  (no new chart types). A tile that fails, is empty, or is all-NULL is dropped, not shown.
  "Create dashboard" never trusts the client's SQL/chart/currency — only the edited title —
  and always re-derives everything from the current catalog before saving (see
  [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)).
- Verified independently against pandas on Online Retail (541,909 rows): the `Quantity` KPI
  tile (**5,176,450**) and the Top-5-by-country tile's leader (**United Kingdom**) both
  matched exactly; the monthly tile correctly excluded the incomplete December 2011 and
  said so; a created 4-tile dashboard exported an 8-page PDF. Proposing took **2.3 s**.

## Built in INTERACT-1 (measured)

- Date-series tiles (AutoDash's monthly tile, and any pinned chart built from it) get a
  clickable change badge comparing the last two complete periods, computed from the
  chart's own already-fetched result (no extra query). Clicking it opens "What changed":
  the two period totals, up to 3 eligible category columns' top-5 contributors by absolute
  change (with a share-of-change for additive sum/count measures), and a fixed,
  cause-free caution line — 0 provider calls, same guard/worker path as Ask. Each
  contributor has an "Ask about {value}" button that opens Ask with the tile's own
  question+SQL as the prior follow-up turn (see [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)).
- Verified independently against pandas on Online Retail (541,909 rows): the monthly
  Quantity badge (Nov 2011 vs Oct 2011, Dec excluded as incomplete) read **740,286** vs
  **570,532**, up **29.8%**, and the top-5 country contributors (United Kingdom +186,669,
  Netherlands -8,568, Germany -4,714, Sweden -4,189, France +3,349) all matched exactly.
  "What changed" took **2.73 s**.
