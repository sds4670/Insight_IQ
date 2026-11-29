# InsightIQ

Plain-English data Q&A for small-business owners. Upload a CSV, confirm how each column
should be read (types, units, currency, date format), then ask questions in ordinary
language and get an answer with the exact SQL behind it. Owners can save named metrics and
run simple predictions (regression / classification) on their own data.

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

- **Filter literals are guessed.** Category/column *values* are never sent to the provider
  (see the privacy doc), so a filter on a specific value (e.g. a country or product name)
  relies on the model guessing the literal; it can be wrong.
- **Mixed-unit columns** (e.g. a salary column mixing annual / daily / hourly rates) are
  caught only when the owner writes a description for the column, and even then not reliably.
- **ISO timestamps with a timezone offset or `Z`** (e.g. `...+05:00`, `...Z`) are not
  supported — such a column stays text and is not treated as a date.
- **A date column must parse 100%** of its non-missing values to be typed as a date;
  otherwise it stays text.
- **ML container peak memory was not measured under Docker** (Docker was not running); only a
  local, torch-free worker peak (~303 MB) was measured, against a 2 GB container cap.

## Not built (and not claimed)

- P4: pin an answer to a dashboard, PDF export.
- Forecasting, anomaly detection, clustering.
- Automatic "insight" answers (the app answers the question asked; it does not volunteer
  findings).
- User accounts and hosting (this is a local/self-run app).
