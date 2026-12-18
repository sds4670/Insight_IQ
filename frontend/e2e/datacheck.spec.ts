/* DQ-1 (session test budget: 1 e2e spec, 1280 + 390 only, axe, no screenshots). */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const DS = { id: 1, name: "sales.csv", row_count: 10, confirmed: true, column_count: 1,
  created_at: "2026-12-01T00:00:00Z", columns: [{ id: 1, name: "amount", sql_type: "DOUBLE" }],
  check_result: null };
const RESULT = {
  row_count: 10, column_count: 1, duplicate_rows: 1, date_ranges: [], truncated: false,
  seconds: 0.4, cached: false,
  findings: [{ severity: "high", kind: "duplicate", column: null, count: 2,
    message: "2 rows are exact duplicates of another row." },
    { severity: "medium", kind: "whitespace", column: "amount", count: 1,
      message: "1 values in amount have extra leading or trailing spaces." }],
};

async function stub(page: Page) {
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: [{ id: 1, name: DS.name, row_count: DS.row_count, confirmed: true, column_count: 1, created_at: DS.created_at }] }));
  await page.route("**/api/datasets/1/preview**", (r) => r.fulfill({ json: { columns: ["amount"], rows: [[" 1 "]] } }));
  await page.route("**/api/datasets/1/check/examples**", (r) => r.fulfill({ json: { rows: [{ row_number: 4, value: " 1 " }] } }));
  await page.route("**/api/datasets/1/check", (r) => r.fulfill({ json: RESULT }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: DS }));
}

for (const vp of [{ w: 1280, h: 800 }, { w: 390, h: 844 }]) {
  test(`data check panel @${vp.w}: runs, groups findings, examples, axe clean`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.w, height: vp.h });
    await page.goto("/datasets");
    await page.getByRole("button", { name: DS.name }).click();
    await page.getByRole("tab", { name: /^data check$/i }).click();
    await expect(page.getByText(/Run a check to see/i)).toBeVisible();

    await page.getByRole("button", { name: /^check data$/i }).click();
    await expect(page.getByText(/2 rows are exact duplicates/i)).toBeVisible();
    await expect(page.getByText("High")).toBeVisible();
    await expect(page.getByText("Medium")).toBeVisible();

    await page.getByRole("button", { name: /show examples/i }).click();
    await expect(page.getByRole("cell", { name: "4" })).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);

    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations).toEqual([]);
  });
}
