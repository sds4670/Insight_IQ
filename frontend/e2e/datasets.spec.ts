import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHEETS = { detail: { needs_sheet: true, sheets: [
  { name: "Alpha", rows: 2, cols: 1 }, { name: "Beta", rows: 3, cols: 2 }] } };

async function stub(page: Page) {
  await page.route("**/api/projects", (r) =>
    r.fulfill({ json: [{ id: 1, name: "Default", is_default: true }] }));
  await page.route("**/api/datasets?*", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/datasets/upload", (r) => r.fulfill({ status: 409, json: SHEETS }));
}

async function openPicker(page: Page) {
  await page.goto("/datasets");
  await expect(page.getByRole("heading", { name: /^datasets$/i })).toBeVisible();
  await page.setInputFiles('input[type="file"]',
    { name: "book.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await expect(page.getByRole("dialog", { name: /choose a sheet/i })).toBeVisible();
}

const viewports = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];

for (const vp of viewports) {
  test(`sheet picker at ${vp.name} (${vp.width}): no overflow, text >= 14px`, async ({ page }) => {
    await stub(page);
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await openPicker(page);
    await expect(page.getByRole("button", { name: /Alpha/ })).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `overflow at ${vp.width}`).toBeLessThanOrEqual(0);

    const tooSmall = await page.evaluate(() => {
      const bad: string[] = [];
      for (const el of Array.from(document.querySelectorAll('[role="dialog"] *'))) {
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
    expect(tooSmall, `sub-14px text at ${vp.width}`).toEqual([]);
  });
}

test("sheet picker is axe clean", async ({ page }) => {
  await stub(page);
  await openPicker(page);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});
