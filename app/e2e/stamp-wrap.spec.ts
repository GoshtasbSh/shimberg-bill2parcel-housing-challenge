// ARCH-21 Stamp check (V30 WP2): on every public results and compare route of the production build, at phone width (390 px) and desktop,
// each Stamp stays inside the viewport and its text wraps instead of overflowing its box. The Stamp's text contrast (>= 4.5:1, light and
// dark) is the token check in app/src/kit/contrast-pairs.json. Session V30 (WP2) made it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { APP_DIR, fillPath, staticPaths } from "./static-routes";

const bill = JSON.parse(readFileSync(join(APP_DIR, "src", "fixtures", "synthetic", "public", "bill.json"), "utf8")) as { latest_run_of_bill: string };
const group = (name: string) => join(APP_DIR, "src", "routes", "public", `${name}.tsx`);
const paths = [...new Set([...staticPaths(group("results")), ...staticPaths(group("compare"))])];

for (const path of paths) {
  test(`${path}: every Stamp fits the viewport and wraps its text (ARCH-21)`, async ({ page }) => {
    await page.goto(fillPath(path, bill.latest_run_of_bill));
    await page.waitForLoadState("networkidle");
    const bad = await page.evaluate(() =>
      Array.from(document.querySelectorAll<HTMLElement>(".stamp"))
        .filter((el) => el.getClientRects().length > 0)
        .flatMap((el) => {
          const r = el.getBoundingClientRect();
          const out: string[] = [];
          if (r.right > window.innerWidth + 0.5 || r.left < -0.5) out.push(`outside the viewport: ${el.textContent}`);
          if (el.scrollWidth > el.clientWidth + 1) out.push(`text overflows its box: ${el.textContent}`);
          return out;
        }),
    );
    expect(bad).toEqual([]);
  });
}
