# Test dataset: Online Retail

**Source.** UCI Machine Learning Repository, "Online Retail" (dataset 352):
<https://archive.ics.uci.edu/static/public/352/online+retail.zip> (contains
`Online Retail.xlsx`). Downloaded 2026-11-28.

**File.** `data/online_retail.csv`
- Rows (excluding header): **541,909**
- Columns: `InvoiceNo, StockCode, Description, Quantity, InvoiceDate, UnitPrice, CustomerID, Country`
- SHA-256: `50e9f56b0ee4bd0662a397c68295f48945972135f57322cd5208f4f809eb67ac`

**Independent pandas checks (outside the app).**
- `SUM(Quantity*UnitPrice)` = 9,747,747.93
- distinct `InvoiceNo` = 25,900

**Conversion (one-off, owner-authorised).** `Online Retail.xlsx` was converted to
CSV once by the throwaway dev script `scripts/dev/convert_online_retail.py`
(uses `openpyxl`; **dev-only, not a backend dependency**; the app has no xlsx
support). Choices:
- Output UTF-8 with a header row; every column written as text.
- `InvoiceDate` → ISO `YYYY-MM-DD HH:MM:SS`.
- `CustomerID` → integer text, no trailing `.0`; empty string when missing.
- `InvoiceNo` and `StockCode` kept as strings (cancellations start with `C`).
- `Quantity` → integer text; `UnitPrice` → shortest round-tripping numeric text.

The raw download (`data/raw/`) is gitignored and not committed.

The three verifier scripts (`scripts/verify_online_retail.py`, `verify_p2.py`,
`verify_p3a.py`) warn to stderr if the CSV's SHA-256 differs from the value above.

## Derived dataset: customers.csv (P5a.1 — honest first-order-only)

Built by `scripts/dev/build_customers.py` (pandas, outside the app) from
`data/online_retail.csv`. **File:** `data/customers.csv`
- Rows (customers): **4,339**
- SHA-256: `61f4576db975c9fdcb14d5839ed196e22224a358a89803feb99789d3fdd0f8da`
- Columns: `CustomerID, first_order_value, first_order_items, first_order_country, first_order_month, is_repeat, future_spend`

**Build rules.** Keep only non-null `CustomerID` and non-cancelled lines (`InvoiceNo`
not starting `C`). The first invoice is the one with the earliest InvoiceDate. Per
customer: `first_order_value` = Σ(Quantity×UnitPrice) in that first invoice (2 dp, GBP);
`first_order_items` = distinct StockCode in the first invoice; `first_order_country` =
its Country; `first_order_month` = its YYYY-MM; `is_repeat` = 1 if total distinct
invoices ≥ 2 else 0; `future_spend` = total_spend − first_order_value (2 dp, GBP), i.e.
spend after the first order (0 for single-order customers).

**Leakage note (P5a.1).** Features describe ONLY the first order, so they are not a
deterministic function of the targets (which depend on later orders). This replaces the
earlier set where `tenure_days` / `orders` leaked `is_repeat` and `avg_basket` leaked
`total_spend`. Headline runs use the four `first_order_*` features for both targets.

**Caveat (driver interpretation).** `first_order_month` acts partly as an
observation-window effect — customers whose first order was late in the period had less
time to place a second order — so treat its driver rank with that caveat.

<!-- EVAL-SLICES:START -->

## Evaluation slices (P8-lite, frozen)

Fetched once by `scripts/eval/fetch.py` into `data/eval/` (gitignored); never refetched. A hash mismatch warns.

**taxi** — Chicago Taxi Trips, week 2023-01-01..2023-01-08 (City of Chicago Open Data).
- URL: `https://data.cityofchicago.org/resource/wrvz-psew.csv` params `{"$where": "trip_start_timestamp between '2023-01-01T00:00:00' and '2023-01-08T00:00:00'", "$limit": "100000"}`
- Fetched: 2026-11-29 · rows: **83,738**
- SHA-256: `36d5d7acc56efbdc9199274113d448ca7e526dec7c2099beeaf5ebe4eb9abefb`

**payroll** — NYC Citywide Payroll, FY2023 Brooklyn (NYC OpenData; name columns dropped).
- URL: `https://data.cityofnewyork.us/resource/k397-673e.csv` params `{"$select": "fiscal_year,payroll_number,agency_name,agency_start_date,work_location_borough,title_description,leave_status_as_of_june_30,base_salary,pay_basis,regular_hours,regular_gross_paid,ot_hours,total_ot_paid,total_other_pay", "$where": "fiscal_year=2023 AND work_location_borough='BROOKLYN'", "$limit": "60000"}`
- Fetched: 2026-11-29 · rows: **49,996**
- SHA-256: `4924e20dbad38c90121fba25a78b0ac1ee2bf193028f22c696ca8ca7cf0a4a9c`
<!-- EVAL-SLICES:END -->
