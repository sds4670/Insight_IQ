# InsightIQ demo script

Measured live on **2026-12-05** against the real running app (backend `uvicorn` on :8000,
frontend `vite` on :5173, Groq `openai/gpt-oss-120b`). Dataset: Online Retail (541,909 rows),
already uploaded and confirmed (InvoiceDate→TIMESTAMP/iso_datetime, UnitPrice→money/GBP,
Quantity→count). Open **http://localhost:5173**.

## Script (measured expected answers)

**(a) Upload & confirm** — Datasets → Import CSV → pick types/units/date format → Confirm.
*(Reused the already-loaded Online Retail dataset for this run; same flow for a fresh file.)*
If it fails: a plain message names the bad file/column — never a stack trace.

**(b) Check data** — open Online Retail → "Check data". Expect **5,268 extra copies
(10,147 rows involved)**, **135,080 missing CustomerID**. Measured: 4.2 s.
If it fails: the button shows a plain error; retry once — "Dataset is in use" means another
job is running.

**(c) Edit data** — "Delete exact duplicate rows" → Preview → Confirm. Expect row count
**541,909 → 536,641** (5,268 removed). Then "Reset to original" → confirm → row count back
to **541,909**. Measured: 1.7 s delete, 0.3 s reset.
If it fails: the table is left untouched (one transaction) — re-open the dataset and retry.

**(d) Ask** (SQL visible via the ⋯ menu → Show details):
- "What was total revenue?" → **Total revenue is £9,747,747.93.**
- "Which country had the highest revenue?" → **Country by revenue: United Kingdom
  (£8,187,806.36).**
- "How many invoices were there?" → **Invoice count is 25,900.**
- Ask the first question again → same sentence, **"Saved answer: no AI call"** in details
  (0 provider calls; 0.3 s vs ~2 s the first time).
If it fails: "AI provider limit reached. Saved answers still work. Try again later." — saved
answers and everything else keep working with no key at all.

**(e) Pin & export** — ⋯ → "Save to charts" on each of the 3 answers → Charts → "Pin to
dashboard" → Dashboard → "Export PDF". Expect a 6-page PDF (summary + calculation per item).
Measured: 6,185 bytes, 0.9 s.
If it fails: check the dashboard has 3 pinned items first; PDF export makes 0 provider calls.

**(f) Predictions** — a small crafted dataset (orders, avg_basket, repeat; 12 rows) →
Predictions → classification on `repeat`. Expect verdict **Yes**, 12 rows. Measured: 4.5 s.
If it fails: too few rows / all-one-class shows a plain refusal, not a crash.

**(g) Forecast + Anomaly** on Online Retail (InvoiceDate/UnitPrice, monthly):
- Forecast → refuses: **"Forecasting needs at least 24 complete periods; this series has
  12."** (correct — Online Retail only spans ~12 months).
- Anomaly → **"1 period(s) look unusual compared with nearby periods"** (2011-11, the
  Black-Friday-adjacent spike). Measured: 2.7 s.

**(h) Excel upload** — upload a 2-sheet `.xlsx` → a picker lists **Sheet1, Sheet2** (rows ×
columns) → pick one → imports as "demo.xlsx - Sheet1". Measured: 0.9 s.
If it fails: `.xls`/`.xlsm` are rejected by name with a plain message before any parsing.

## 60-second pitch

"Small-business owners have data but not analysts. InsightIQ lets them upload a CSV,
confirm in plain terms what each column means — not a database schema — and then just ask
questions: 'what was total revenue', 'which country sold the most' — in English, with the
exact SQL always one click away, so nothing is a black box. It catches its own data
problems — duplicates, missing values — before they corrupt an answer, and lets the owner
fix them with a preview-then-confirm edit, never raw SQL, always reversible with one click.
Saved answers are cached, so asking the same thing twice costs nothing and still works if
the AI quota runs out. Pin the answers that matter to a dashboard, export a PDF for a
meeting. Want to know if a customer will come back? A basic prediction, with a plain
yes/weak/no verdict, not a black-box score. And if someone hands you an Excel workbook
instead of a CSV, it just works — pick the sheet and go. No analyst, no SQL, no AI bill
required for the core of it — the AI is a convenience, not a dependency."

## Session notes

- 13/13 script steps passed on a single live run; 3 provider calls total (the fourth ask
  was a cache hit, 0 calls), none retried.
- Demo residue in the catalog from this run: the 12-row prediction CSV and the 2-sheet
  `.xlsx`, alongside Online Retail — harmless, delete via the Datasets page if a clean
  slate is wanted before a live demo.
