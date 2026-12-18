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
    await expect(page.getByRole("heading", { name: /ask your data/i })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("Ask passes axe accessibility scan", async ({ page }) => {
  await page.goto("/ask");
  await expect(page.getByRole("heading", { name: /ask your data/i })).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});

const V = { prompt: "sql-grounding-v3", workflow: "bounded-repair-v3" };

const ANALYST_ANSWER = {
  sentence: "Revenue by month: Jan (£12,400.00), Feb (£15,900.00), Mar (£18,250.00).",
  chart: {
    type: "bar", x: "month", y: "revenue",
    data: [{ name: "Jan", value: 12400 }, { name: "Feb", value: 15900 }, { name: "Mar", value: 18250 }],
  },
  sql: "SELECT month, SUM(revenue) AS revenue FROM data GROUP BY month ORDER BY month",
  explanation: "Sums revenue for each month.",
  currency: "GBP", clarification: null, choices: null, versions: V, cached: false,
  explain: ["3 groups in total.", "Highest: Mar at £18,250.00.", "Lowest: Jan at £12,400.00.",
    "On average each group has £15,516.67."],
  next_questions: ["Revenue by Channel", "Which month has the lowest revenue?"],
};

test("analyst run: moved controls reachable, axe clean, no overflow, text >= 14px (390/768/1280)", async ({ page }) => {
  await page.route("**/api/projects", (r) =>
    r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets*", (r) =>
    r.fulfill({ json: [{ id: 1, name: "sales.csv", row_count: 100, confirmed: true, columns: [] }] }));
  await page.route("**/api/datasets/*/suggestions", (r) =>
    r.fulfill({ json: { suggestions: ["Total revenue by region", "How many records are there?"] } }));
  await page.route("**/api/ask", (r) => r.fulfill({ json: ANALYST_ANSWER }));

  for (const vp of viewports) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/ask");
    await page.getByLabel(/your question/i).fill("revenue by month");
    await page.getByRole("button", { name: /^ask$/i }).click();
    await expect(page.getByText(/Revenue by month/)).toBeVisible();

    // Save/Visualization are reachable from the ⋯ menu; SQL is its own collapsed control.
    await page.getByRole("button", { name: /more actions/i }).click();
    await expect(page.getByRole("button", { name: /save to charts/i })).toBeVisible();
    await expect(page.getByLabel(/visualization/i)).toBeVisible();
    await page.getByRole("button", { name: /more actions/i }).click();  // toggle the ⋯ menu closed
    await page.getByText(/^show sql$/i).click();                // expand so its text is scanned
    await page.getByText("Explain this answer").click();       // expand so its text is scanned
    await expect(page.getByText(/3 groups in total/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Revenue by Channel" })).toBeVisible();

    // No horizontal overflow.
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `overflow at ${vp.width}`).toBeLessThanOrEqual(0);

    // Every visible element with its own text renders at >= 14px (SVG ticks included).
    const tooSmall = await page.evaluate(() => {
      const bad: string[] = [];
      for (const el of Array.from(document.querySelectorAll("body *"))) {
        const ownText = Array.from(el.childNodes).some(
          (n) => n.nodeType === 3 && (n.textContent ?? "").trim().length > 0,
        );
        if (!ownText) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        const fs = parseFloat(getComputedStyle(el as Element).fontSize);
        if (fs < 14) bad.push(`${el.tagName}:${fs}:${(el.textContent ?? "").trim().slice(0, 24)}`);
      }
      return bad;
    });
    expect(tooSmall, `sub-14px text at ${vp.width}`).toEqual([]);

    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations, `axe at ${vp.width}`).toEqual([]);
  }
});

test("Ask clarification UI (buttons + free text) is axe clean and fits 390px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/projects", (r) =>
    r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets*", (r) =>
    r.fulfill({ json: [{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }] }));
  await page.route("**/api/datasets/*/suggestions", (r) =>
    r.fulfill({ json: { suggestions: [] } }));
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
