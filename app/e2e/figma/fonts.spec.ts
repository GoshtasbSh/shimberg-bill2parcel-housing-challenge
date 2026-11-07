// Re-measures, on every run, the platform font name CDP CSS.getPlatformFontsForNode reports for each packaged family and weight,
// and fails if it differs from fonts.ts platformName or is not the packaged web font (isCustomFont). Session F1 made it (WP3).
import { expect, test } from "@playwright/test";
import { FIGMA_FONTS } from "./fonts.ts";
import { cdpFor, platformFonts } from "./lib/render.ts";

for (const [figma, font] of Object.entries(FIGMA_FONTS)) {
  for (const [weight, name] of Object.entries(font.platformName)) {
    test(`${figma} ${weight} renders with platform font "${name}"`, async ({ page }) => {
      await page.goto("/gallery");
      await page.evaluate(({ css, w }) => {
        const el = document.createElement("p");
        el.dataset.figmaKey = "font-probe";
        el.style.cssText = `font-family:"${css}";font-weight:${w};font-size:16px`;
        el.textContent = "Bill2Parcel 0123456789 homes";
        document.body.append(el);
      }, { css: font.cssFamily, w: Number(weight) });
      await page.evaluate(async ({ css, w }) => { await document.fonts.load(`${w} 16px "${css}"`, "Bill2Parcel 0123456789"); await document.fonts.ready; }, { css: font.cssFamily, w: Number(weight) });
      const faces = await platformFonts(await cdpFor(page), "font-probe");
      expect(faces.length, JSON.stringify(faces)).toBe(1);
      expect(faces[0].familyName).toBe(name);
      expect(faces[0].isCustomFont).toBe(true);
    });
  }
}
