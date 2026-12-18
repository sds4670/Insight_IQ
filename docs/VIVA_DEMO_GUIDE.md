# InsightIQ — Viva / Final Presentation Demo Guide

Run this against the **local dev servers** (`uvicorn` on :8000 with your `.env` LLM
key, `npm run dev` on :5173), not the Render free-tier deploy — Render's instance
sleeps when idle and has no LLM key configured, which breaks the "Ask" section below.

Every number quoted here was measured live against this exact app, either just now or
in this project's own dated build log (`docs/DEMO.md`, measured 2026-12-05) — nothing
is invented. If a figure on your screen differs slightly (AI wording especially), say
so out loud rather than forcing it to match — see "If something looks different" at
the end.

---

## The three datasets to have ready

| # | File | Rows | Use it for | Already in the catalog as |
|---|------|------|------------|---------------------------|
| 1 | `data/online_retail.csv` | 541,909 | Upload flow, Ask, Data check, Edit, Dashboard, PDF export, Anomaly | Project **Default**, dataset `online_retail.csv` (confirmed) |
| 2 | `data/business_sales.csv` | 109,600 | Auto-dashboard from scratch, Forecast | Project **Business Sales Demo**, dataset `business_sales.csv` (confirmed) |
| 3 | `data/customers.csv`-style (already uploaded as `online-retail-customers.csv`) | 4,338 | Predictions (fast, reliable — do **not** use the 109k-row dataset for a live prediction, it can exceed the 120s training cap) | Project **Sales Demo**, dataset `online-retail-customers.csv` (confirmed) |

If your catalog doesn't have these (e.g. you reset the local database), re-upload the
same files fresh from `data/` and confirm their column types before the demo — do
this once, well before you present, not live.

---

## Part A — Upload & Confirm (2 min)

**Business framing:** "A business owner doesn't have a database schema — they have a
spreadsheet. The first step is just telling the app, in plain terms, what each column
means."

1. Datasets → Import CSV → pick a *fresh* copy of `data/online_retail.csv` (or reuse
   the already-confirmed one and skip to Part B to save time).
2. Confirm types: `InvoiceDate` → date (ISO), `UnitPrice` → money / GBP, `Quantity` →
   count, everything else default.
3. **Say:** "If anything fails here — a bad column, a huge file — it names the exact
   problem in plain English, never a stack trace."

**Expected:** dataset shows 541,909 rows, 8 columns, confirmed.

---

## Part B — Ask (3 min) — the core feature

**Business framing:** "Now ask it a real business question, no SQL."

Type each of these into Ask, one at a time:

1. **"What was total revenue?"**
   **Expected:** *Total revenue is £9,747,747.93.*
2. **"Which country had the highest revenue?"**
   **Expected:** *Country by revenue: United Kingdom (£8,187,806.36).*
3. **"How many invoices were there?"**
   **Expected:** *Invoice count is 25,900.*
4. Ask question **1 again, word for word**.
   **Expected:** identical sentence, and clicking "Show SQL" now says **"Saved answer:
   no AI call"** — click it and point this out.
   **Say:** "Same question, same answer, zero AI calls this time — about 0.3 seconds
   instead of ~2. This is what makes the app usable even on a free/limited AI quota."
5. Click **Show SQL** on any answer.
   **Say:** "Nothing here is a black box — this exact query is what ran, always one
   click away."

---

## Part C — Data Quality Check (2 min)

**Business framing:** "Before you trust a number, you want to know the data itself is
clean."

1. Open `online_retail.csv` → **Check data**.
2. **Expected (measured):** **5,268 duplicate rows** (10,147 rows involved), **135,080
   missing CustomerID**, plus whitespace/outlier findings — in under 5 seconds.
3. **Say:** "Every one of these counts was checked independently against pandas before
   this feature was called done — not just 'the app says so'."

### Edit data (1 min, optional — skip if short on time)

1. Edit data → **Delete exact duplicate rows** → Preview → Confirm.
   **Expected:** row count **541,909 → 536,641** (5,268 removed).
2. **Reset to original** → confirm.
   **Expected:** row count back to **541,909**.
3. **Say:** "Every edit previews before it commits, and 'Reset to original' always
   gets you back — nothing here is a one-way door."

---

## Part D — Auto-Dashboard (3 min)

Switch to the **Business Sales Demo** project, dataset `business_sales.csv`.

**Business framing:** "This is a different, richer retail dataset — region, segment,
category, sales rep. Watch it build a starter dashboard with zero setup."

1. Datasets → `business_sales.csv` → **Dashboard** tab → **Build dashboard**.
2. **Expected (verified just now):**
   - A KPI tile: *Total revenue is $61,550,250.82.*
   - A Top-5-by-country tile, leader **Saudi Arabia ($6,262,333.93)**.
   - A share-of-total tile: **Saudi Arabia is 10.2% of total revenue ($61,550,250.82)**.
   - A monthly trend tile.
3. **Say:** "Every one of these tiles is a fixed template over the columns it already
   understands — zero AI calls to choose or compute them. I independently recomputed
   the revenue total and the country ranking in plain Python before trusting this
   screen — both match exactly."
4. Tick a few tiles → **Create dashboard** → go to **Dashboard** → point out the
   change badge on the monthly tile if one shows, and **Export PDF**.

---

## Part E — Predictions (3 min)

Switch to the **Sales Demo** project, dataset `online-retail-customers.csv`
(4,338 rows — use this one, not the 109k-row dataset, so it finishes in ~20s).

**Business framing:** "Can we predict how much a customer will spend from how they
shop?"

1. Predictions → task **predict a number** → dataset `online-retail-customers.csv` →
   target **total_spend** → Run prediction.
2. **Expected (verified just now, ~20s):**
   - Headline: **"A little."**
   - *"Our guesses were off by about £731.86 on average. Just guessing the average
     would be off by about £1,868.25."* — a genuine **60.8% improvement** over the
     naive baseline.
   - Caution: *"Better than guessing, but not by much. Don't rely on it for big
     decisions."*
   - Top driver: **Units bought**.
3. **Say:** "Notice it doesn't oversell itself — a 60% improvement still gets capped
   at 'A little' rather than a confident-sounding score, because the typical miss is
   still large relative to a typical customer's spend. That honesty is deliberate."

### Forecast (optional, 2 min)

Back in **Business Sales Demo** → Predictions → **forecast a metric over time** →
date `order_date`, value `revenue`, sum, month.

**Expected (verified just now):** verdict **"Weakly"** (~22% better than the seasonal-
naive baseline), next 6 months forecast roughly **$1.6M–$1.75M**.

**Say:** "Thirty-six months of real history here, so unlike Online Retail (only ~12
months — it correctly refuses to forecast at all), this one has enough data to try."

---

## Viva script — the 60-second pitch (say this near the start or end)

> "Small-business owners have data but not analysts. InsightIQ lets them upload a
> CSV, confirm in plain terms what each column means — not a database schema — and
> then just ask questions in English, with the exact SQL always one click away, so
> nothing is a black box. It catches its own data problems before they corrupt an
> answer, lets the owner fix them with a preview-then-confirm edit that's always
> reversible, and auto-builds a starter dashboard from data it already understands.
> Predictions give a plain yes/weak/no verdict, never an over-confident score. Saved
> answers are cached, so repeating a question costs nothing and still works if the AI
> quota runs out — the AI is a convenience here, not a dependency."

### If an evaluator asks "why should I believe these numbers?"

> "Because none of them come from the app's own tests passing — every headline figure
> in this project's documentation, and everything in this demo, was independently
> recomputed in plain Python or pandas outside the app and checked against what it
> displayed. I did exactly that for the business-sales numbers before this
> presentation — the $61.55M revenue total and the Saudi Arabia ranking both matched
> my own independent calculation exactly."

### If something looks different on the day

- **AI wording varies slightly** (e.g. "Total revenue is £9,747,747.93" vs a
  reworded sentence): the *number* is what's guaranteed, not the exact phrasing —
  the SQL behind it is always inspectable via "Show SQL".
- **A prediction/forecast number drifts a little**: training has a small amount of
  randomness (the train/val/test split is seeded, but model internals can vary
  slightly across machines/library versions) — the *verdict* and *rough scale*
  should still match what's written here.
- **A Predictions run looks slow or fails with "too large"**: you're on the wrong
  dataset — use `online-retail-customers.csv` (4,338 rows), not `business_sales.csv`
  (109,600 rows with a high-cardinality categorical feature), for the live
  Predictions demo.
- **Render backend still shows a 503 / sleeping**: that's expected on the free
  tier — present from local, not from the Render URL (see `docs/DEPLOY_RENDER.md`).

---

## Full feature list (for Q&A — see `docs/presentation/` for the deep-dive deck)

Ask · Data-quality check · Edit data (with reset) · Business definitions (saved
metrics) · Auto-dashboard · "What changed" drill-down · Forecast & anomaly detection
· Regression/classification predictions · Multi-currency display · Excel import ·
PDF export. Architecture, security, and a full anticipated Q&A are in
`docs/presentation/InsightIQ_Architecture_and_Business_Case.pdf`.
