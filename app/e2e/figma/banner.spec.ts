// FIXTURE banner under the pixel gate (RUNBOOK-v3 section 5.0, ARCH-18), figma mode: (a) with data-figma-gate the banner is gone and takes
// no height; (b) without it the banner shows (the V10 click test). Case (c), a normal build, is app/e2e/banner.spec.ts. Session F1 made it (WP3).
import { expect, test } from "@playwright/test";
import { markHtml } from "./lib/render.ts";

async function gallery(page: import("@playwright/test").Page, gate: boolean) {
  if (gate) await page.addInitScript(markHtml, { "data-figma-gate": "" });
  await page.goto("/gallery");
  await page.locator(".fixture-banner").first().waitFor({ state: "attached" });
}

test("(a) figma mode with data-figma-gate: banner hidden and takes no height", async ({ page }) => {
  await gallery(page, true);
  const banners = page.locator(".fixture-banner");
  for (let i = 0; i < (await banners.count()); i++) {
    await expect(banners.nth(i)).toBeHidden();
    expect(await banners.nth(i).boundingBox()).toBeNull();
    expect(await banners.nth(i).evaluate((el) => getComputedStyle(el).display)).toBe("none");
  }
});

test("(b) figma mode without data-figma-gate: banner visible", async ({ page }) => {
  await gallery(page, false);
  await expect(page.locator(".fixture-banner").first()).toBeVisible();
});
