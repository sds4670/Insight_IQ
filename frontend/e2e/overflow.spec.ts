/* UI-2 strict overflow guard: fails when content is CLIPPED (not only when the document
 * scrolls). Checks document scrollWidth <= viewport AND that no visible element inside the
 * key containers (main, any open dialog) has a right edge past the viewport, at 1280/768/390.
 */
import { expect, test, type Page } from "@playwright/test";

const ANSWER = {
  sentence: "Revenue by country: United Kingdom (£8,187,806.36).", currency: "GBP",
  chart: { type: "bar", x: "Country", y: "net_revenue", data: Array.from({ length: 12 }, (_, i) => ({ name: `Country ${i + 1}`, value: 1000 - i })) },
  sql: "SELECT Country, SUM(x) AS net_revenue FROM data GROUP BY Country ORDER BY net_revenue DESC",
  explanation: "sum", clarification: null, choices: null, explain: ["12 groups in total."],
  next_questions: ["Net revenue by InvoiceNo"], cached: false, matched_metric: null,
  versions: { prompt: "v5", workflow: "v3" },
};
const PRED = { task: "regression", target: "total_spend", features: ["orders"], verdict: "Weakly",
  verdict_reasons: [], improvement_pct: 23, typical_miss: { value: 1547.79, unit: "money", currency: "GBP", pct_of_median: 229 },
  selected_model: "RF", baseline: "Dummy", metrics: { test_err: 1547.79 }, drivers: [{ feature: "orders", label: "Orders", importance: 1 }],
  cautions: [], samples: [{ orders: 7, actual: 4310, predicted: 3900 }], split: { train: 1, val: 1, test: 1 } };
const DS = { id: 1, name: "online_retail_transactions_2010_2011_export_FINAL_v3.csv", row_count: 541909, confirmed: true, column_count: 2,
  created_at: "2026-12-01T00:00:00Z", columns: [{ id: 1, name: "InvoiceNo", sql_type: "VARCHAR" }, { id: 2, name: "UnitPrice", sql_type: "DOUBLE" }] };

async function stub(page: Page) {
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: [{ id: 1, name: DS.name, row_count: DS.row_count, confirmed: true, column_count: 2, created_at: DS.created_at }] }));
  await page.route("**/api/datasets/1/suggestions", (r) => r.fulfill({ json: { suggestions: ["Total UnitPrice by Country"] } }));
  await page.route("**/api/datasets/1/preview**", (r) => r.fulfill({ json: { columns: ["InvoiceNo", "UnitPrice"], rows: Array.from({ length: 10 }, (_, i) => [`5363${i}`, 2.55]) } }));
  await page.route("**/api/datasets/1/metrics", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/experiments", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/1/predict", (r) => r.fulfill({ json: { experiment_id: 5, status: "running" } }));
  await page.route("**/api/experiments/5", (r) => r.fulfill({ json: { id: 5, dataset_id: 1, task: "regression", target: "total_spend", features: ["orders"], status: "done", verdict: "Weakly", error: null, created_at: "", result: PRED } }));
  await page.route("**/api/projects/1/dashboard", (r) => r.fulfill({ json: { project_id: 1, items: [{ chart_id: 5, title: DS.name, question: "revenue by country", position: 0 }] } }));
  await page.route("**/api/charts?*", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/ask", (r) => r.fulfill({ json: ANSWER }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: DS }));
}

async function assertNoClip(page: Page, label: string) {
  const bad = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out: string[] = [];
    const docOver = document.documentElement.scrollWidth - vw;
    if (docOver > 1) out.push(`doc scrollWidth +${docOver}`);
    const roots = [document.querySelector("main"), document.querySelector('[role="dialog"]')].filter(Boolean) as Element[];
    for (const root of roots) {
      for (const el of Array.from(root.querySelectorAll("*"))) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        // content inside an intentional horizontal scroller is allowed to be wider
        let a = el.parentElement, scrollable = false;
        while (a && a !== document.body) {
          const ox = getComputedStyle(a).overflowX;
          if (ox === "auto" || ox === "scroll") { scrollable = true; break; }
          a = a.parentElement;
        }
        if (scrollable) continue;
        if (r.right - vw > 1) {
          out.push(`${el.tagName}.${String((el as HTMLElement).className).slice(0, 24)} right=${Math.round(r.right)}>${vw}`);
          break;
        }
      }
    }
    return out;
  });
  expect(bad, label).toEqual([]);
}

const views = [{ w: 1280, h: 800 }, { w: 768, h: 1024 }, { w: 390, h: 844 }];

for (const v of views) {
  test(`no clipped content @${v.w}`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: v.w, height: v.h });

    await page.goto("/"); await page.waitForTimeout(250); await assertNoClip(page, `home @${v.w}`);

    await page.goto("/datasets");
    await page.getByText(DS.name).first().click().catch(() => {});
    await page.waitForTimeout(250); await assertNoClip(page, `datasets @${v.w}`);

    await page.goto("/ask");
    await page.getByLabel(/your question/i).fill("revenue by country");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await expect(page.getByText(/Revenue by country/)).toBeVisible();
    await assertNoClip(page, `ask @${v.w}`);

    await page.goto("/predictions");
    await page.getByRole("button", { name: /run prediction/i }).click();
    await expect(page.getByText(/Weakly predictive/i)).toBeVisible();
    await assertNoClip(page, `predictions @${v.w}`);

    await page.goto("/dashboard"); await page.waitForTimeout(250); await assertNoClip(page, `dashboard @${v.w}`);
  });
}
