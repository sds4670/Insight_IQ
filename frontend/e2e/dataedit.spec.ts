/* DQ-2 (session test budget: 1 e2e spec, 1280 + 390 only, axe, no screenshots). */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const DS = { id: 1, name: "sales.csv", row_count: 10, confirmed: true, column_count: 1,
  created_at: "2026-12-01T00:00:00Z", columns: [{ id: 1, name: "amount", sql_type: "DOUBLE" }],
  check_result: null, has_edits: false };

async function stub(page: Page) {
  let hasEdits = false;
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: [{ id: 1, name: DS.name, row_count: DS.row_count, confirmed: true, column_count: 1, created_at: DS.created_at }] }));
  await page.route("**/api/datasets/1/preview**", (r) => r.fulfill({ json: { columns: ["amount"], rows: [[1.5]] } }));
  await page.route("**/api/datasets/1/edit/preview", (r) => r.fulfill({ json: { rows_affected: 3, columns_affected: 1 } }));
  await page.route("**/api/datasets/1/edit/apply", (r) => {
    hasEdits = true;
    return r.fulfill({ json: { rows_affected: 3, columns_affected: 1, dataset: { ...DS, has_edits: true } } });
  });
  await page.route("**/api/datasets/1/edit/reset", (r) => { hasEdits = false; return r.fulfill({ json: DS }); });
  await page.route("**/api/datasets/1/edit/log", (r) => r.fulfill({ json: hasEdits
    ? [{ id: 1, op: "trim", column: "amount", affected_count: 3, created_at: "2026-12-01T00:00:00Z" }]
    : [] }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: { ...DS, has_edits: hasEdits } }));
}

for (const vp of [{ w: 1280, h: 800 }, { w: 390, h: 844 }]) {
  test(`edit data panel @${vp.w}: preview, confirm, history, reset confirm, axe clean`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.w, height: vp.h });
    await page.goto("/datasets");
    await page.getByRole("button", { name: DS.name }).click();
    await page.getByRole("tab", { name: /^edit data$/i }).click();
    await expect(page.getByRole("heading", { name: /^edit data$/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /reset to original/i })).toHaveCount(0);

    await page.getByRole("group", { name: "Operation" }).getByRole("button", { name: /trim/i }).click();
    await page.getByRole("button", { name: /^preview this edit$/i }).click();
    await expect(page.getByText(/will affect 3 rows/i)).toBeVisible();

    await page.getByRole("button", { name: /^confirm$/i }).click();
    await expect(page.getByText(/edit history/i)).toBeVisible();
    await expect(page.getByText(/affected/i).first()).toBeVisible();

    const resetBtn = page.getByRole("button", { name: /reset to original/i });
    await expect(resetBtn).toBeVisible();
    await resetBtn.click();
    await expect(page.getByText(/reset to the original upload\?/i)).toBeVisible();
    await page.getByRole("button", { name: /yes, reset/i }).click();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);

    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations).toEqual([]);
  });
}
