import fs from "fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const CHART = { id: 5, dataset_id: 1, project_id: 1, title: "how many rows",
  question: "how many rows", created_at: "2026-11-29T00:00:00Z" };
const PDF_BYTES = Buffer.from("%PDF-1.4\n% minimal stub pdf\n%%EOF\n");

async function stub(page: Page, opts: { pinned?: boolean } = {}) {
  await page.route("**/api/ask", (r) => r.fulfill({ json: {
    sentence: "Row count is 3.", chart: { type: "stat", display: "3" },
    sql: "SELECT COUNT(*) AS n FROM data", explanation: "all rows", currency: null,
    clarification: null, choices: null, matched_metric: null,
    versions: { prompt: "sql-grounding-v5", workflow: "bounded-repair-v3" } } }));
  await page.route("**/api/charts", (r) => {
    if (r.request().method() === "POST") return r.fulfill({ json: CHART });
    return r.fulfill({ json: [] });
  });
  await page.route("**/api/charts?*", (r) => r.fulfill({ json: [CHART] }));
  await page.route("**/api/charts/5", (r) => r.fulfill({ json: {
    ...CHART, pinned: false, sql: "SELECT COUNT(*) AS n FROM data", sentence: "Row count is 3.",
    chart: { type: "stat" }, currency: null, explanation: "all rows", metric_name: null,
    metric_description: null, data_changed: false, saved_hash: "aaaa", current_hash: "aaaa",
    prompt_version: "sql-grounding-v5", workflow_version: "bounded-repair-v3" } }));
  await page.route("**/api/dashboard/pin", (r) => r.fulfill({ json: { pinned: true, chart_id: 5 } }));
  await page.route("**/api/dashboard/unpin", (r) => r.fulfill({ json: { pinned: false, chart_id: 5 } }));
  await page.route("**/api/projects/1/dashboard/pdf", (r) =>
    r.fulfill({ contentType: "application/pdf", body: PDF_BYTES }));
  await page.route("**/api/projects/*/dashboard", (r) => r.fulfill({ json: {
    project_id: 1, items: opts.pinned === false ? []
      : [{ chart_id: 5, title: "how many rows", question: "how many rows", position: 0 }] } }));
  await page.route("**/api/projects", (r) => r.fulfill({ json: [{ id: 1, name: "D", is_default: true }] }));
  await page.route("**/api/datasets/1", (r) => r.fulfill({ json: {
    id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] } }));
  await page.route("**/api/datasets*", (r) => r.fulfill({ json: [
    { id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }] }));
  await page.route("**/api/datasets/*/suggestions", (r) =>
    r.fulfill({ json: { suggestions: ["How many records are there?"] } }));
}

test("ask -> save -> pin -> dashboard -> export PDF downloads a non-empty file", async ({ page }) => {
  await stub(page);
  await page.goto("/ask");
  await page.getByLabel("Dataset", { exact: true }).selectOption("1");
  await page.getByLabel(/your question/i).fill("how many rows");
  await page.getByRole("button", { name: /^ask$/i }).click();
  await expect(page.getByText(/Row count is 3/)).toBeVisible();

  // "Save to charts" now lives in the answer card's ⋯ menu.
  await page.getByRole("button", { name: /more actions/i }).click();
  await page.getByRole("button", { name: /save to charts/i }).click();
  await expect(page.getByText(/Saved to Charts/i)).toBeVisible();

  await page.goto("/charts");
  await page.getByRole("button", { name: /pin to dashboard/i }).click();

  await page.goto("/dashboard");
  await expect(page.getByText("how many rows").first()).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /export pdf/i }).click(),
  ]);
  const path = await download.path();
  expect(fs.statSync(path).size).toBeGreaterThan(0);
});

const viewports = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];

for (const vp of viewports) {
  test(`Dashboard at ${vp.name} (${vp.width}): no horizontal overflow`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/dashboard");
    await expect(page.getByRole("heading", { name: /^dashboard$/i })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("Dashboard is axe clean and all text is >= 14px", async ({ page }) => {
  await stub(page);
  await page.goto("/dashboard");
  await expect(page.getByText("how many rows").first()).toBeVisible();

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
