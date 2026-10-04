// Visual baseline capture: with B2P_PROTOTYPE_URL set it opens the accepted prototype and screenshots seven regions as baseline PNGs.
// Session 09 started it in Task 0; Task 6 adds the compare mode against the gallery.
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { expect, test } from "@playwright/test";

const prototypeUrl = process.env.B2P_PROTOTYPE_URL;

// The seven regions, named like the gallery test ids, each with its prototype selector.
const regions: { name: string; selector: string }[] = [
  { name: "g-topbar", selector: ".topbar" },
  { name: "g-impact-card", selector: "#s-overview .impact" },
  { name: "g-legend", selector: "#s-overview .legend" },
  { name: "g-county-list", selector: "#s-overview .list" },
  { name: "g-runs-header", selector: "#s-overview .sec:has(.runs-strip) > h2" },
  { name: "g-rail", selector: ".side" },
  { name: "g-phone-chrome", selector: ".bottomnav" },
];

test.describe("capture prototype baselines", () => {
  test.skip(!prototypeUrl, "capture mode runs only when B2P_PROTOTYPE_URL is set");

  for (const region of regions) {
    test(`capture ${region.name} from the prototype`, async ({ page }, testInfo) => {
      await page.goto(prototypeUrl as string);
      const target = page.locator(region.selector).first();
      // Chrome that the prototype hides at this width (rail on phone, bottom nav on desktop) has no baseline.
      test.skip(!(await target.isVisible()), `${region.name} is not shown at this viewport`);
      const file = join(testInfo.project.testDir, "__screenshots__", testInfo.project.name, `${region.name}.png`);
      mkdirSync(dirname(file), { recursive: true });
      await target.screenshot({ path: file, animations: "disabled" });
      expect(file).toMatch(/\.png$/);
    });
  }
});
