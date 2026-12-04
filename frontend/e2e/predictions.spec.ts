import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const RESULT = {
  task: "regression", target: "total_spend", features: ["orders", "country"],
  verdict: "Weakly", verdict_reasons: [], improvement_pct: 23.48,
  typical_miss: { value: 1547.79, unit: "money", currency: "GBP", pct_of_median: 229.49 },
  selected_model: "RandomForest", baseline: "DummyRegressor",
  metrics: { test_err: 1547.79, baseline_test_err: 2022.81 },
  drivers: [{ feature: "orders", label: "Orders", importance: 2473.6 },
            { feature: "country", label: "Country", importance: 88.8 }],
  cautions: ["The target is very skewed, so a single typical miss can be misleading."],
  samples: [{ orders: 7, country: "Iceland", actual: 4310, predicted: 3900 }],
  split: { train: 2603, val: 868, test: 868 },
};

const FORECAST = {
  periods: ["2020-01-01", "2020-02-01"], values: [10, 12],
  future_periods: ["2020-03-01", "2020-04-01", "2020-05-01", "2020-06-01", "2020-07-01", "2020-08-01"],
  future: [13, 14, 15, 16, 17, 18], future_low: [11, 12, 13, 14, 15, 16],
  future_high: [15, 16, 17, 18, 19, 20], baseline_mae: 5, ridge_mae: 2, improvement: 0.6,
  verdict: "Yes", interval: 2, holdout: 6, dropped_partial: false,
  sentence: "The model beats a simple seasonal guess by 60%, so the forecast is likely useful. Forecasts assume the past pattern continues.",
  notes: ["The next 6 periods are a refit on all 30 periods; the verdict and error come from a holdout test on the last 6 periods.",
    "The shaded range is an approximate 80% interval (±2)."],
};

async function stub(page: Page) {
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "D", is_default: true }] }));
  await page.route("**/api/datasets/1/forecast", (r) => r.fulfill({ json: FORECAST }));
  await page.route("**/api/datasets/1/predict", (r) => r.fulfill({ json: { experiment_id: 5, status: "running" } }));
  await page.route("**/api/datasets/1/experiments", (r) =>
    r.fulfill({ json: [{ id: 5, dataset_id: 1, task: "regression", target: "total_spend",
      features: [], status: "done", verdict: "Weakly", error: null, created_at: "" }] }));
  await page.route("**/api/experiments/5", (r) =>
    r.fulfill({ json: { id: 5, dataset_id: 1, task: "regression", target: "total_spend",
      features: ["orders", "country"], status: "done", verdict: "Weakly", error: null, created_at: "", result: RESULT } }));
  await page.route("**/api/datasets/1", (r) =>
    r.fulfill({ json: { id: 1, name: "customers.csv", row_count: 4339, confirmed: true,
      columns: [{ id: 1, name: "month", sql_type: "TIMESTAMP" },
                { id: 2, name: "revenue", sql_type: "DOUBLE" },
                { id: 3, name: "orders", sql_type: "BIGINT" },
                { id: 4, name: "total_spend", sql_type: "DOUBLE" }] } }));
  await page.route("**/api/datasets*", (r) =>
    r.fulfill({ json: [{ id: 1, name: "customers.csv", row_count: 4339, confirmed: true, columns: [] }] }));
}

const viewports = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];

for (const vp of viewports) {
  test(`Predictions at ${vp.name}: no horizontal overflow`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/predictions");
    await page.getByRole("button", { name: /run prediction/i }).click();
    await expect(page.getByText(/Weakly predictive/i)).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("Predictions page is axe clean and all text is >= 14px", async ({ page }) => {
  await stub(page);
  await page.goto("/predictions");
  await page.getByRole("button", { name: /run prediction/i }).click();
  await expect(page.getByText(/Weakly predictive/i)).toBeVisible();

  const info = await page.evaluate(() => {
    let min = 999;
    let culprit = "";
    document.querySelectorAll("section *").forEach((el) => {
      if (el.children.length === 0 && (el.textContent ?? "").trim()) {
        const fs = parseFloat(getComputedStyle(el as Element).fontSize);
        if (fs > 0 && fs < min) { min = fs; culprit = (el as HTMLElement).outerHTML.slice(0, 120); }
      }
    });
    return { min, culprit };
  });
  expect(info.min, JSON.stringify(info)).toBeGreaterThanOrEqual(14);

  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});

for (const vp of viewports) {
  test(`Forecast task card at ${vp.name}: no overflow, text >= 14px`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/predictions");
    await page.getByLabel("Task").selectOption("forecast");
    await page.getByRole("button", { name: /^run$/i }).click();
    await expect(page.getByText(/forecast is likely useful/i)).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `overflow at ${vp.width}`).toBeLessThanOrEqual(0);

    const tooSmall = await page.evaluate(() => {
      const bad: string[] = [];
      for (const el of Array.from(document.querySelectorAll("section *"))) {
        const own = Array.from(el.childNodes).some(
          (n) => n.nodeType === 3 && (n.textContent ?? "").trim().length > 0);
        if (!own) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        const fs = parseFloat(getComputedStyle(el as Element).fontSize);
        if (fs < 14) bad.push(`${el.tagName}:${fs}`);
      }
      return bad;
    });
    expect(tooSmall, `sub-14px at ${vp.width}`).toEqual([]);
  });
}

test("Forecast task card is axe clean", async ({ page }) => {
  await stub(page);
  await page.goto("/predictions");
  await page.getByLabel("Task").selectOption("forecast");
  await page.getByRole("button", { name: /^run$/i }).click();
  await expect(page.getByText(/forecast is likely useful/i)).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});
