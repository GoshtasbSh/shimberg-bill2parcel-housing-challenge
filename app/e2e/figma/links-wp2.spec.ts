// The link rule for the frames F2 WP2 builds (D6, D7, D10, M12, M15; RUNBOOK-v3 F2): every links.json link whose source is in one of
// them renders, in the Vite mode figma, an anchor whose href equals routes.json[destination].route with the pack placeholders filled.
// A destination built on this branch, or whose builder session is merged, is opened and its ready key checked; every other one is
// listed as pending-<builder> in the test annotations. Session F2 made it (WP2) from links-d1.spec.ts (WP1).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { frameUrl, loadFrameRows, loadRoutes, PACK, packPresent, REPO, type RouteSpec } from "./lib/pack.ts";

type Link = { source_frame: string; source_key: string; navigation: string; destination_frame: { slug: string } | null };

const present = packPresent();
const links: Link[] = present ? (JSON.parse(readFileSync(join(PACK, "links.json"), "utf8")) as { links: Link[] }).links : [];
const routes = present ? loadRoutes() : new Map<string, RouteSpec>();
const builders = present ? new Map(loadFrameRows().map((r) => [r.slug, r.builds_it])) : new Map<string, string>();
const STATUS = present ? readFileSync(join(REPO, "docs", "reports", "v2", "STATUS.md"), "utf8") : "";
const merged = (id: string) => new RegExp(`^\\|\\s*${id}\\s*\\|\\s*MERGED\\s*\\|`, "m").test(STATUS);
// Frames this branch builds (WP1 and WP2): their destinations are opened and their ready key checked even before F2 merges.
const OWN = new Set(["d1", "m1", "d6", "d7", "d10", "m12", "m15"]);

for (const frame of ["d6", "d7", "d10", "m12", "m15"] as const) {
  test(`${frame}: every drawn link's href is its destination route (link rule)`, async ({ browser }) => {
    test.skip(!present, "figma-diff: docs/design/figma-v2/ absent; link check skipped");
    const spec = routes.get(frame) as RouteSpec;
    const ctx = await browser.newContext({ viewport: { width: spec.viewport.width, height: spec.viewport.height }, isMobile: spec.viewport.isMobile, hasTouch: spec.viewport.hasTouch });
    const page = await ctx.newPage();
    await page.goto(frameUrl(spec));
    await page.locator(`[data-figma-key="${spec.ready_key}"]`).first().waitFor();
    await page.waitForFunction(() => !document.querySelector("[aria-busy='true']"));
    const pending: string[] = [];
    for (const l of links.filter((x) => x.source_frame === frame && x.navigation === "NAVIGATE" && x.destination_frame)) {
      const dest = (l.destination_frame as { slug: string }).slug;
      const want = frameUrl(routes.get(dest) as RouteSpec);
      const src = page.locator(`[data-figma-key="${l.source_key.replace(/"/g, '\\"')}"]`).first();
      await expect(src, `${l.source_key} rendered`).toHaveCount(1);
      const href = await src.evaluate((el) => (el.closest("a") ?? el.querySelector("a"))?.getAttribute("href") ?? null);
      expect(href, `${l.source_key} -> ${dest}`).toBe(want);
      const builder = builders.get(dest) ?? "";
      if (OWN.has(dest) || merged(builder)) {
        const d = await ctx.newPage();
        await d.goto(want);
        await expect(d.locator(`[data-figma-key="${(routes.get(dest) as RouteSpec).ready_key}"]`).first()).toBeAttached();
        await d.close();
      } else pending.push(`${l.source_key} -> ${dest} (${want}): pending-${builder}`);
    }
    test.info().annotations.push(...pending.map((description) => ({ type: "pending", description })));
    console.log(`${frame} links pending:\n  ${pending.join("\n  ")}`);
    await ctx.close();
  });
}
