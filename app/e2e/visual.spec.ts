// Visual baseline capture: with B2P_PROTOTYPE_URL set it opens the accepted prototype and screenshots seven regions as baseline PNGs.
// Session 09 started it in Task 0; Task 6 adds the compare mode, which checks the same regions of /gallery with toHaveScreenshot at a 1 percent pixel budget.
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
      await page.goto(prototypeUrl as string, { waitUntil: "networkidle" });
      await page.evaluate(() => document.fonts.ready);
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

const canCompare = process.platform === "darwin" || process.env.B2P_VISUAL === "1";

test.describe("compare gallery regions with the baselines", () => {
  test.skip(!!prototypeUrl, "compare mode is off while capturing baselines");
  test.skip(!canCompare, "baselines are macOS font renders; set B2P_VISUAL=1 to compare on another platform");

  for (const region of regions) {
    test(`${region.name} matches the prototype baseline`, async ({ page }) => {
      await page.goto("/gallery");
      // Wait for the gallery to render before the count below: without it the SPA was often still empty, so every region skipped
      // (F1 dashed-stamp run: 28 of 28 skipped in one run, 2 compared in the next).
      await page.getByTestId("g-impact-card").waitFor();
      await page.evaluate(() => document.fonts.ready);
      const target = page.getByTestId(region.name);
      test.skip((await target.count()) === 0, `${region.name} is not shown at this viewport`);
      await page.addStyleTag({ content: "[data-testid='sheet']{visibility:hidden}" });
      // The gallery keeps a collapsed sheet on the phone that the prototype overview does not show; hide it (layout kept) so it never covers a region.
      await expect(target).toHaveScreenshot(`${region.name}.png`, { maxDiffPixelRatio: 0.01, animations: "disabled" });
    });
  }
});
