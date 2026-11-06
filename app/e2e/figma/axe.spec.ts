// axe-core report on every built frame in the figma mode, both themes, tags wcag2a wcag2aa wcag21a wcag21aa wcag22aa (RUNBOOK-v3 F1).
// A report only, never a gate here (V31 keeps the zero-violation gate). Session F1 made it (WP3); output is report/axe/*.json + summary.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test } from "@playwright/test";
import { loadRoutes, loadScope, packPresent, REPORT, THEMES, type RouteSpec } from "./lib/pack.ts";
import { openFrame, runActions } from "./lib/render.ts";

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const routes = packPresent() ? loadRoutes() : new Map<string, RouteSpec>();
const built = packPresent() ? loadScope().entries.filter((e) => e.state === "check") : [];
const OVERRIDE: Record<string, string> = { "spec-focus-states": "focus-all" };

for (const e of built) for (const theme of THEMES) {
  test(`axe ${e.slug} ${theme}`, async ({ browser }) => {
    const r = routes.get(e.slug) as RouteSpec;
    const { ctx, page } = await openFrame(browser, OVERRIDE[e.slug] ? { ...r, actions: [] } : r, { theme, state: OVERRIDE[e.slug] });
    if (!OVERRIDE[e.slug]) await runActions(page, r);
    const res = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    await ctx.close();
    const dir = join(REPORT, "axe");
    mkdirSync(dir, { recursive: true });
    const summary = res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, tags: v.tags.filter((t) => TAGS.includes(t)) }));
    writeFileSync(join(dir, `${e.slug}-${theme}.json`), JSON.stringify({ frame: e.slug, theme, violations: summary, passes: res.passes.length, incomplete: res.incomplete.length }, null, 1));
    console.log(`axe ${e.slug} ${theme}: ${res.violations.length} violation rules (${summary.map((s) => `${s.id}x${s.nodes}`).join(", ") || "none"}), ${res.passes.length} passes, ${res.incomplete.length} incomplete`);
  });
}
