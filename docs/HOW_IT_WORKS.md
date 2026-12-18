# How it works

## Auto-dashboard (AUTO-DASH-1)

"Build dashboard" looks at a dataset's **confirmed** columns only and proposes up to 8
tiles, entirely deterministically — no AI call is involved in choosing or computing them.
Each tile's question text and SQL come from a fixed template (never from the language
model): a KPI total for each confirmed money/count column; a monthly series for the best
measure against the first confirmed date column (dropping an incomplete last period and
saying so); a Top-5-by-category and a share-of-total tile for the best eligible category
column (the same exclusions as category-value sharing — not an ID-like name, not a
personal-name-looking column, no email/phone-looking value — just a higher distinct-value
ceiling, 50 instead of 20). "Share of total" only appears when the measure is additive
(a plain sum or count); an average or a per-unit price is never summed into a share. Every
tile's SQL runs through the same guard and read-only worker as Ask; a tile that fails, is
empty, or is all-NULL is simply not offered.

On "Create dashboard", the server never trusts anything the client sends back except the
(length-capped) edited title — the SQL, chart and currency are always re-derived fresh from
the current catalog, the same way the review screen's preview was built, so a tampered or
stale request is harmlessly ignored rather than executed. Measured on Online Retail
(541,909 rows): proposing took **2.3 s**; the `Quantity` KPI tile (5,176,450) and the
Top-5-by-country tile's leader (United Kingdom) both matched an independent pandas
computation exactly; the monthly tile correctly excluded the incomplete December 2011 and
noted it; the created 4-tile dashboard exported an 8-page PDF (2 pages/tile, as the existing
PDF design already does).

## Clickable tiles and "What changed" (INTERACT-1)

A date-series tile (the AutoDash monthly tile, or any pinned chart whose SQL is exactly
that builder's output) gets a change badge comparing its last two **complete** periods
(needs 3+ complete periods; the usual incomplete-last-period exclusion applies). The badge
is detected by matching the tile's own SQL shape, and computed from the result the tile
already fetched to draw its chart — never a second query. Clicking the badge opens
"What changed": the two period totals and the difference, plus up to 3 eligible category
columns (the same eligibility as the Top-5 tile) each broken into their top-5 contributors
by absolute change, with a share of the total change shown only for an additive (sum/count)
measure. Every number is re-derived server-side from the tile's own validated SQL parts
through the shared guard and read-only worker — 0 provider calls. Each contributor has an
"Ask about {value}" button that opens Ask with the dataset selected and the tile's own
question+SQL seeded as the prior follow-up turn (the existing thread mechanism, not a new
one); a free-text box on the panel does the same with the typed question.

Measured on Online Retail (541,909 rows): the monthly Quantity tile's badge (Nov 2011 vs
Oct 2011, Dec excluded as incomplete) read 740,286 vs 570,532, up 29.8%, matching an
independent pandas computation exactly; the top-5 country contributors (United Kingdom
+186,669, Netherlands -8,568, Germany -4,714, Sweden -4,189, France +3,349) also matched
pandas exactly; "What changed" took **2.73 s**. A pinned chart with any other SQL shape
(e.g. a KPI or Top-5 tile) simply has no badge.
