// A judge's first click path on the production build (fresh e2e F1, lead 2026-11-22): from "/" every question card and "Open the answer"
// link has an href with the bill and run aliases, and each one opens its page (results map and table, compare, rules, note, reproduce),
// never the unknown-run page. Session V30 made it; the run is the synthetic FixtureSource run, never real data.
import { expect, test, type Page } from "@playwright/test";

const RUN = "cafecafecafecafecafecafecafecafecafecafecafecafecafecafecafecafe";

async function homeLinks(page: Page): Promise<string[]> {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator("main a[href^='/fl/']").first()).toBeVisible();
  return page.locator("main a[href^='/fl/'], header a[href^='/fl/'], nav a[href^='/fl/']").evaluateAll((as) =>
    [...new Set(as.map((a) => a.getAttribute("href") ?? ""))],
  );
}

test("desktop home links every answer card to its page, with the bill and run aliases", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop-1440x900", "the desktop frame draws every card link");
  const hrefs = await homeLinks(page);
  const paths = hrefs.map((h) => h.split("?")[0]);
  for (const h of hrefs) {
    expect(h, h).toMatch(/^\/fl\/[^/?:]+\/[^/?:]+(\/(compare|rules|note|reproduce|why))?\?/);
    expect(h, h).toContain(`run_hash=${RUN}`);
  }
  const want = ["", "/compare", "/rules", "/note", "/reproduce"];
  for (const tail of want) expect(paths.some((p) => /^\/fl\/[^/]+\/[^/]+$/.test(p.replace(tail, "")) && p.endsWith(tail)), tail).toBe(true);
  expect(hrefs.some((h) => h.includes("view=map"))).toBe(true);
  expect(hrefs.some((h) => h.includes("view=table"))).toBe(true);
});

test("each home link opens its page, never the unknown-run page", async ({ page }) => {
  const hrefs = await homeLinks(page);
  expect(hrefs.length).toBeGreaterThan(0);
  for (const href of hrefs) {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.locator(`a[href="${href}"]`).first().click();
    await expect(page).toHaveURL(href);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(/not in this workspace|unknown run|no run with this/i)).toHaveCount(0);
  }
});
