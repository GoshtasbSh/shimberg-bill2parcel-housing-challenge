// 390 px and 320 px reflow and keyboard order for every public static route (RUNBOOK-v3 F2 WP3 check, WCAG 1.4.10 and 2.4.3):
// no page-level horizontal scroll, and Tab reaches every visible focusable element in document order with no positive tabindex.
// Session F2 made it (WP3). It iterates the static route registry (e2e/static-routes.ts), so pages WP1/WP2 add are covered with no edit.
// Session V28 (BN-1, ARCH-18): each route now moves focus to its h1, so Tab starts after the h1 and wraps once past the page end;
// the order check reads the Tab sequence from its first wrap, and the h1 focus itself is checked.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { APP_DIR, fillPath, staticPaths } from "./static-routes";

const bill = JSON.parse(readFileSync(join(APP_DIR, "src", "fixtures", "synthetic", "public", "bill.json"), "utf8")) as { latest_run_of_bill: string };
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  // Data pages settle when no PageState pending (or Suspense fallback) is left.
  await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
}

for (const path of staticPaths()) {
  for (const width of [390, 320]) {
    test(`${path} at ${width} px: no page-level horizontal scroll, sane Tab order`, async ({ page }, info) => {
      test.skip(info.project.name !== "phone-390x844", "viewport set here; one project is enough");
      await page.setViewportSize({ width, height: 844 });
      await page.goto(fillPath(path, bill.latest_run_of_bill));
      await settle(page);

      const scroll = await page.evaluate(() => {
        const el = document.scrollingElement as HTMLElement;
        return { scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
      });
      expect(scroll.scrollWidth, `scrollWidth ${scroll.scrollWidth} > clientWidth ${scroll.clientWidth}`).toBeLessThanOrEqual(scroll.clientWidth);

      const positive = await page.locator("[tabindex]").evaluateAll((els) => els.filter((e) => Number(e.getAttribute("tabindex")) > 0).map((e) => e.outerHTML.slice(0, 80)));
      expect(positive, "no positive tabindex (it breaks document order)").toEqual([]);

      const { wanted, afterH1 } = await page.evaluate((sel) => {
        const list = [...document.querySelectorAll<HTMLElement>(sel)].filter((el) => !el.closest("[inert]") && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden");
        list.forEach((el, i) => el.setAttribute("data-kb-order", String(i)));
        const h1 = document.querySelector("h1");
        const next = h1 ? list.findIndex((el) => (h1.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0 && !h1.contains(el)) : 0;
        return { wanted: list.length, afterH1: next === -1 ? 0 : next };
      }, FOCUSABLE);
      expect(await page.evaluate(() => document.activeElement?.tagName ?? null), "ARCH-18: focus is on the route h1").toBe("H1");
      const seen: number[] = [];
      for (let i = 0; i < wanted + 2; i += 1) {
        await page.keyboard.press("Tab");
        const at = await page.evaluate(() => document.activeElement?.getAttribute("data-kb-order") ?? null);
        if (at !== null && !seen.includes(Number(at))) seen.push(Number(at));
      }
      expect(seen.length, "every visible focusable element is reached with Tab").toBe(wanted);
      expect(seen[0], "the first Tab from the h1 reaches the first focusable element after it in document order").toBe(afterH1);
      // One wrap: the sequence that starts after the h1 rotates to start at the first element in document order.
      const start = seen.indexOf(Math.min(...seen));
      const order = [...seen.slice(start), ...seen.slice(0, start)];
      expect(order, "Tab follows document order").toEqual([...seen].sort((a, b) => a - b));
    });
  }
}
