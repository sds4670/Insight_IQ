/* UI-2 keyboard + a11y: closed mobile drawer is Tab-unreachable; drawer opens via keyboard
 * and returns focus on Escape; a dataset opens with Enter; axe clean at 1280/768/390.
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const DS = { id: 1, name: "online_retail_transactions_2010_2011_export_FINAL_v3.csv",
  row_count: 541909, confirmed: true, column_count: 2, created_at: "2026-12-01T00:00:00Z",
  columns: [{ id: 1, name: "InvoiceNo", sql_type: "VARCHAR" }, { id: 2, name: "UnitPrice", sql_type: "DOUBLE" }] };
const ANSWER = { sentence: "Revenue by country: United Kingdom (£8,187,806.36).", currency: "GBP",
  chart: { type: "bar", x: "Country", y: "rev", data: [{ name: "UK", value: 10 }, { name: "FR", value: 5 }] },
  sql: "SELECT Country, SUM(x) AS rev FROM data GROUP BY Country", explanation: "s", clarification: null,
  choices: null, explain: ["2 groups in total."], next_questions: ["rev by InvoiceNo"], cached: false,
  matched_metric: null, versions: { prompt: "v5", workflow: "v3" } };
const PRED = { task: "regression", target: "total_spend", features: ["orders"], verdict: "Weakly",
  verdict_reasons: [], improvement_pct: 23, typical_miss: null, selected_model: "RF", baseline: "Dummy",
  metrics: { test_err: 1 }, drivers: [{ feature: "orders", label: "Orders", importance: 1 }], cautions: [],
  samples: [{ orders: 7, actual: 4310, predicted: 3900 }], split: { train: 1, val: 1, test: 1 } };

async function stub(page: Page) {
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: [{ id: 1, name: DS.name, row_count: DS.row_count, confirmed: true, column_count: 2, created_at: DS.created_at }] }));
  await page.route("**/api/datasets/1/suggestions", (r) => r.fulfill({ json: { suggestions: [] } }));
  await page.route("**/api/datasets/1/preview**", (r) => r.fulfill({ json: { columns: ["InvoiceNo", "UnitPrice"], rows: [["53630", 2.55]] } }));
  await page.route("**/api/datasets/1/metrics", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/experiments", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/predict", (r) => r.fulfill({ json: { experiment_id: 5, status: "running" } }));
  await page.route("**/api/experiments/5", (r) => r.fulfill({ json: { id: 5, dataset_id: 1, task: "regression", target: "total_spend", features: ["orders"], status: "done", verdict: "Weakly", error: null, created_at: "", result: PRED } }));
  await page.route("**/api/projects/1/dashboard", (r) => r.fulfill({ json: { project_id: 1, items: [{ chart_id: 5, title: DS.name, question: "q", position: 0 }] } }));
  await page.route("**/api/charts?*", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/ask", (r) => r.fulfill({ json: ANSWER }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: DS }));
}

test("at 390 with the drawer closed, Tab never focuses a sidebar link", async ({ page }) => {
  await stub(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press("Tab");
    const inSidebar = await page.evaluate(() => !!document.activeElement?.closest("#app-sidebar"));
    expect(inSidebar, `Tab #${i} landed in the sidebar`).toBe(false);
  }
});

test("drawer opens via keyboard and Escape returns focus to the hamburger", async ({ page }) => {
  await stub(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: /open menu/i }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: /main/i })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: /main/i })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /open menu/i })).toBeFocused();
});

test("a dataset opens with Enter on the name button", async ({ page }) => {
  await stub(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/datasets");
  await page.getByRole("button", { name: DS.name }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/541,909 records/)).toBeVisible();
});

const views = [{ w: 1280, h: 800 }, { w: 768, h: 1024 }, { w: 390, h: 844 }];
for (const v of views) {
  test(`axe clean across screens @${v.w}`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: v.w, height: v.h });
    const clean = async (label: string) => {
      const res = await new AxeBuilder({ page }).analyze();
      expect(res.violations, label).toEqual([]);
    };
    await page.goto("/"); await clean(`home @${v.w}`);
    await page.goto("/datasets"); await page.getByText(DS.name).first().click();
    await clean(`datasets @${v.w}`);
    await page.goto("/ask");
    await page.getByLabel(/your question/i).fill("revenue by country");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await expect(page.getByText(/Revenue by country/)).toBeVisible();
    await clean(`ask @${v.w}`);
    await page.goto("/predictions");
    await page.getByRole("button", { name: /run prediction/i }).click();
    await expect(page.getByText(/Weakly predictive/i)).toBeVisible();
    await clean(`predictions @${v.w}`);
    await page.goto("/dashboard"); await clean(`dashboard @${v.w}`);
  });
}
