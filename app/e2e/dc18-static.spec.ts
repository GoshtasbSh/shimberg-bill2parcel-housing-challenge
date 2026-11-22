// DC-18 static-build check (DESIGN-CHANGES-A2 DC-18, A2-M12 item 7, A2-M13): every public route of the production build (static, results and
// compare groups) has no method picker, no interval or statistic selector and no run button, on desktop and phone, in light and dark.
// Session V30 (B5) made it. The rule itself is app/src/kit/staticControls.ts, unit-tested with planted controls; the route list comes from the registries.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { forbiddenControls } from "../src/kit/staticControls";
import { APP_DIR, fillPath, staticPaths } from "./static-routes";

const bill = JSON.parse(readFileSync(join(APP_DIR, "src", "fixtures", "synthetic", "public", "bill.json"), "utf8")) as { latest_run_of_bill: string };
const group = (name: string) => join(APP_DIR, "src", "routes", "public", `${name}.tsx`);
const paths = [...new Set([...staticPaths(), ...staticPaths(group("results")).slice(1), ...staticPaths(group("compare")).slice(1)])];

test("the DC-18 route list covers the results and compare groups", () => {
  expect(paths).toContain("/fl/:bill/:run");
  expect(paths).toContain("/fl/:bill/:run/compare");
});

for (const path of paths) {
  for (const scheme of ["light", "dark"] as const) {
    test(`${path} (${scheme}): no method, interval or statistic selector and no run control (DC-18)`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto(fillPath(path, bill.latest_run_of_bill));
      await page.waitForLoadState("networkidle");
      await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
      const found = await page.evaluate(`(${forbiddenControls.toString()})(document)`);
      expect(found, `forbidden controls on ${path}`).toEqual([]);
    });
  }
}
