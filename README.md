# InsightIQ

Plain-English data Q&A for small-business owners. Upload a CSV, confirm how each column
should be read (types, units, currency, date format), then ask questions in ordinary
language and get an answer with the exact SQL behind it. Owners can save named metrics,
run simple predictions (regression / classification), save answers as charts, pin them to a
per-project dashboard, and export a PDF — all on their own data.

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

## Not built (and not claimed)

- Clustering; multi-series forecasting; holidays/regressors. The forecast interval is
  approximate (± 1.28 × holdout-residual std), not a calibrated prediction interval.
- AI-written numbers or narrative: the Explain panel is deterministic (computed from the
  result rows), and the app answers the question asked rather than volunteering findings.
- User accounts and hosting (this is a local/self-run app).
