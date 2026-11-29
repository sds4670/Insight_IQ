import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const viewports = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];

for (const vp of viewports) {
  test(`Ask at ${vp.name} (${vp.width}): no horizontal overflow`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/ask");
    await expect(page.getByRole("heading", { name: /ask a question/i })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("Ask passes axe accessibility scan", async ({ page }) => {
  await page.goto("/ask");
  await expect(page.getByRole("heading", { name: /ask a question/i })).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});

const V = { prompt: "sql-grounding-v3", workflow: "bounded-repair-v3" };

test("Ask clarification UI (buttons + free text) is axe clean and fits 390px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/projects", (r) =>
    r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets*", (r) =>
    r.fulfill({ json: [{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }] }));
  let n = 0;
  await page.route("**/api/ask", (r) => {
    n += 1;
    r.fulfill({
      json: n === 1
        ? { sentence: "Which period?", chart: { type: "none" }, sql: null, explanation: "",
            currency: null, clarification: "Which period?", choices: ["2010", "2011"], versions: V }
        : { sentence: "Net revenue is £100.00", chart: { type: "stat", display: "£100.00" },
            sql: "SELECT 1 FROM data", explanation: "a sum", currency: "GBP",
            clarification: null, choices: null, versions: V },
    });
  });

  await page.goto("/ask");
  await page.getByLabel(/your question/i).fill("revenue");
  await page.getByRole("button", { name: /^ask$/i }).click();
  await expect(page.getByRole("button", { name: "2011" })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});
