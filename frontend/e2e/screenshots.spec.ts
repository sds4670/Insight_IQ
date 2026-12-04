/* UI-1 dev-only screenshot capture (skipped unless SHOTS=1). Stubs /api/* with
 * Online-Retail-shaped data typed against the real API shapes, including stress data:
 * long dataset/column names, a long SQL string, a 20-row table, an error card, an empty
 * state. Run:  SHOTS=1 SHOTS_DIR=before npx playwright test screenshots.spec.ts
 */
import { expect, test, type Page } from "@playwright/test";
import type {
  AnswerResponse, AnomalyResult, Dataset, ForecastResult, PredictionResult,
} from "../src/types";

const DIR = process.env.SHOTS_DIR || "before";
const out = (name: string, w: number) => `../docs/screenshots/${DIR}/${name}_${w}.png`;
const VIEWS = [{ w: 1280, h: 800 }, { w: 390, h: 844 }];

const LONG_NAME = "online_retail_transactions_2010_2011_export_FINAL_v3.csv";
const LONG_COL = "dropoff_centroid_location_longitude_latitude_wkt";
const LONG_SQL = "SELECT Country, SUM(TRY_CAST(Quantity AS DOUBLE) * TRY_CAST(UnitPrice AS DOUBLE)) "
  + "AS net_revenue FROM data WHERE Country IS NOT NULL GROUP BY Country ORDER BY net_revenue DESC";

const COLUMNS = [
  { id: 1, name: "InvoiceNo", sql_type: "VARCHAR", raw_type: "VARCHAR", missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null, suggested_unit: "none", suggested_currency: null, is_date_like: false, detected_date_format: null, date_format: null, confirmed: true },
  { id: 2, name: LONG_COL, sql_type: "DOUBLE", raw_type: "VARCHAR", missing_count: 12, failed_count: 0, description: "", unit: "none", currency: null, suggested_unit: "none", suggested_currency: null, is_date_like: false, detected_date_format: null, date_format: null, confirmed: true },
  { id: 3, name: "UnitPrice", sql_type: "DOUBLE", raw_type: "VARCHAR", missing_count: 0, failed_count: 0, description: "", unit: "money", currency: "GBP", suggested_unit: "money", suggested_currency: "GBP", is_date_like: false, detected_date_format: null, date_format: null, confirmed: true },
  { id: 4, name: "InvoiceDate", sql_type: "TIMESTAMP", raw_type: "VARCHAR", missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null, suggested_unit: "none", suggested_currency: null, is_date_like: true, detected_date_format: "iso_datetime", date_format: "iso_datetime", confirmed: true },
];
const DATASET: Dataset = {
  id: 1, project_id: 1, name: LONG_NAME, row_count: 541909, confirmed: true, column_count: 4,
  created_at: "2026-12-01T00:00:00Z", columns: COLUMNS as unknown as Dataset["columns"],
};
const BARS = Array.from({ length: 20 }, (_, i) => ({ name: `Country ${i + 1}`, value: Math.round(1e6 / (i + 1)) }));
const ANSWER: AnswerResponse = {
  sentence: "Revenue by country: United Kingdom (£8,187,806.36) leads.", currency: "GBP",
  chart: { type: "bar", x: "Country", y: "net_revenue", data: BARS }, sql: LONG_SQL,
  explanation: "Sums quantity × unit price per country.", clarification: null, choices: null,
  explain: ["38 groups in total.", "Highest: United Kingdom at £8,187,806.36.",
    "Lowest: Saudi Arabia at £131.17.", "United Kingdom is 84.0% of the total £9,747,747.93.",
    "On average each group has £256,519.68."],
  next_questions: ["Net revenue by InvoiceNo", "Net revenue for United Kingdom by month",
    "Which Country has the lowest net revenue?"],
  cached: false, matched_metric: null, versions: { prompt: "sql-grounding-v5", workflow: "bounded-repair-v3" },
};
const PRED: PredictionResult = {
  task: "regression", target: "future_spend", features: ["first_order_value", "first_order_items"],
  verdict: "Weakly", verdict_reasons: ["Beats the baseline modestly."], improvement_pct: 19.4,
  typical_miss: { value: 2049.84, unit: "money", currency: "GBP", pct_of_median: 660.0 },
  selected_model: "ExtraTrees", baseline: "DummyRegressor",
  metrics: { test_err: 2049.84, baseline_test_err: 2543.1 },
  drivers: [{ feature: "first_order_value", label: "First order value", importance: 1200.5 }],
  cautions: ["The target is very skewed."],
  samples: [{ first_order_value: 310, first_order_items: 2, actual: 4310, predicted: 3900 }],
  split: { train: 2603, val: 868, test: 868 },
};
const FORECAST: ForecastResult = {
  periods: ["2019-01-01", "2019-02-01"], values: [100, 112],
  future_periods: ["2019-03-01", "2019-04-01", "2019-05-01", "2019-06-01", "2019-07-01", "2019-08-01"],
  future: [120, 125, 130, 128, 135, 140], future_low: [110, 115, 120, 118, 125, 130],
  future_high: [130, 135, 140, 138, 145, 150], baseline_mae: 18.2, ridge_mae: 7.1, improvement: 0.61,
  verdict: "Yes", interval: 9.1, holdout: 6, dropped_partial: true,
  sentence: "The model beats a simple seasonal guess by 61%, so the forecast is likely useful. Forecasts assume the past pattern continues.",
  notes: ["The last period was incomplete and was excluded.",
    "The next 6 periods are a refit on all 30 periods; the verdict and error come from a holdout test on the last 6 periods.",
    "The shaded range is an approximate 80% interval (±9.1)."],
};
const ANOMALY: AnomalyResult = {
  periods: ["2010-12-01", "2011-01-01", "2011-02-01", "2011-03-01", "2011-04-01", "2011-05-01",
    "2011-06-01", "2011-07-01", "2011-08-01", "2011-09-01", "2011-10-01", "2011-11-01"],
  values: [748957, 560000, 498000, 683000, 493000, 723000, 691000, 686000, 720000, 1058000, 1155000, 1509496],
  flagged_periods: ["2011-11-01"],
  table: [{ period: "2011-11-01", value: 1509496, expected: 889000, pct_deviation: 69.8 }],
  dropped_partial: true, sentence: "1 period(s) look unusual compared with nearby periods.", notes: [],
};

async function base(page: Page, opts: { datasets?: boolean; askError?: boolean } = {}) {
  const dsList = opts.datasets === false ? [] : [{ id: 1, name: LONG_NAME, row_count: 541909, confirmed: true, column_count: 4, created_at: "2026-12-01T00:00:00Z" }];
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: dsList }));
  await page.route("**/api/datasets/1/suggestions", (r) => r.fulfill({ json: { suggestions: ["Total UnitPrice by Country", "How many records does this dataset have?"] } }));
  await page.route("**/api/datasets/1/preview**", (r) => r.fulfill({ json: { columns: ["InvoiceNo", LONG_COL, "UnitPrice", "InvoiceDate"], rows: Array.from({ length: 20 }, (_, i) => [`5363${i}`, 1234.5 + i, 2.55, "2010-12-01 08:26:00"]) } }));
  await page.route("**/api/datasets/1/metrics", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/experiments", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/forecast", (r) => r.fulfill({ json: FORECAST }));
  await page.route("**/api/datasets/1/anomaly", (r) => r.fulfill({ json: ANOMALY }));
  await page.route("**/api/datasets/1/predict", (r) => r.fulfill({ json: { experiment_id: 5, status: "running" } }));
  await page.route("**/api/experiments/5", (r) => r.fulfill({ json: { id: 5, dataset_id: 1, task: "regression", target: "future_spend", features: PRED.features, status: "done", verdict: "Weakly", error: null, created_at: "", result: PRED } }));
  await page.route("**/api/projects/1/dashboard", (r) => r.fulfill({ json: { project_id: 1, items: [{ chart_id: 5, title: LONG_NAME, question: "revenue by country", position: 0 }] } }));
  await page.route("**/api/charts?*", (r) => r.fulfill({ json: [{ id: 5, dataset_id: 1, project_id: 1, title: LONG_NAME, question: "revenue by country", created_at: "" }] }));
  await page.route("**/api/ask", (r) => opts.askError
    ? r.fulfill({ status: 500, json: { detail: "The query could not run." } })
    : r.fulfill({ json: ANSWER }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: DATASET }));
  await page.route("**/api/datasets/*", (r) => r.fulfill({ json: DATASET }));
}

async function shot(page: Page, name: string, w: number) {
  await page.screenshot({ path: out(name, w), fullPage: true });
}

for (const vp of VIEWS) {
  test(`screenshots @${vp.w}`, async ({ page }) => {
    test.skip(!process.env.SHOTS, "set SHOTS=1 to capture");
    await page.setViewportSize({ width: vp.w, height: vp.h });

    await base(page, { datasets: false });
    await page.goto("/"); await page.waitForTimeout(300); await shot(page, "home_empty", vp.w);

    await base(page);
    await page.goto("/"); await page.waitForTimeout(300); await shot(page, "home_loaded", vp.w);

    await page.goto("/datasets");
    await page.getByText(LONG_NAME).first().click().catch(() => {});
    await page.waitForTimeout(300); await shot(page, "datasets", vp.w);

    await page.goto("/ask");
    await page.getByLabel("Dataset", { exact: true }).selectOption("1").catch(() => {});
    await page.getByLabel(/your question/i).fill("revenue by country");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await expect(page.getByText(/Revenue by country/)).toBeVisible();
    await page.getByRole("button", { name: /more actions/i }).click();
    await page.getByRole("button", { name: /show details/i }).click();
    await page.waitForTimeout(200); await shot(page, "ask_answer", vp.w);

    await base(page, { askError: true });
    await page.goto("/ask");
    await page.getByLabel(/your question/i).fill("revenue by country");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await page.waitForTimeout(400); await shot(page, "ask_error", vp.w);

    await base(page);
    await page.goto("/predictions");
    await page.getByRole("button", { name: /run prediction/i }).click();
    await expect(page.getByText(/Weakly predictive/i)).toBeVisible();
    await shot(page, "predictions_result", vp.w);

    await page.getByLabel("Task").selectOption("forecast");
    await page.getByRole("button", { name: /^run$/i }).click();
    await expect(page.getByText(/forecast is likely useful/i)).toBeVisible();
    await shot(page, "forecast_card", vp.w);

    await page.getByLabel("Task").selectOption("anomaly");
    await page.getByRole("button", { name: /^run$/i }).click();
    await expect(page.getByText(/unusual compared with nearby periods/i)).toBeVisible();
    await shot(page, "anomaly_card", vp.w);

    await page.goto("/dashboard");
    await page.waitForTimeout(300); await shot(page, "dashboard", vp.w);
  });
}
