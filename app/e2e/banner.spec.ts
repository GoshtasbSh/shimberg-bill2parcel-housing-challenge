// FIXTURE banner test (c) of RUNBOOK-v3 section 5.0: in a normal (non-figma) build the gallery's fixture banner stays visible even
// when data-figma-gate is set, because the hiding rule exists only in the Vite mode figma build. Session F1 made it (WP3).
import { expect, test } from "@playwright/test";

test("normal build: the fixture banner shows even with data-figma-gate set", async ({ page }) => {
  // Set before the first layout: Chromium runs init scripts before <html> exists, so re-apply when it appears.
  await page.addInitScript(() => {
    const apply = () => document.documentElement?.setAttribute("data-figma-gate", "");
    apply();
    new MutationObserver(apply).observe(document, { childList: true });
  });
  await page.goto("/gallery");
  await expect(page.locator("html")).toHaveAttribute("data-figma-gate", "");
  await expect(page.locator(".fixture-banner").first()).toBeVisible();
});
