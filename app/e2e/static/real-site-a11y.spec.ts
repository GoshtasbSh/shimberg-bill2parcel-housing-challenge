// The real published site, end to end for accessibility (Session V31): with B2P_STATIC_SITE set to a `make publish` folder (a real
// Alachua run checked locally, never committed), every judged page x 1440/390 px x light/dark has zero axe violations (V31 rule set), one
// h1 and no skipped heading level, a text alternative on every visible graphic over 40 px, the skip link first from the document start
// (visible, Enter lands on the main h1), a strict Tab order from the load focus point that reaches every control, and a visible focus
// indicator at each Tab stop. Without B2P_STATIC_SITE it skips (the synthetic site is covered by e2e/a11y-gate.spec.ts). Run:
// B2P_STATIC_SITE=<publish folder> pnpm exec playwright test -c playwright.static.config.ts real-site-a11y --project=static-desktop
import { readFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { AXE_TAGS } from "../a11y-checks";

test.skip(!process.env.B2P_STATIC_SITE, "needs B2P_STATIC_SITE, a real make publish folder");
const dir = process.env.B2P_STATIC_E2E_DIR ?? "";
const RUN = (JSON.parse(readFileSync(join(dir, "site", "bills.json"), "utf8")) as { bills: Array<{ run_id: string }> }).bills[0].run_id;
const B = `/fl/published/${RUN.slice(0, 8)}`;
const q = `run_hash=${RUN}`;
const PAGES: Record<string, string> = { home: "/", results: `${B}?${q}`, "results map": `${B}?view=map&${q}`, why: `${B}/why?${q}`, compare: `${B}/compare?${q}`, rules: `${B}/rules?${q}`, note: `${B}/note?${q}`, reproduce: `${B}/reproduce?${q}`, how_it_works: "/how-it-works" };
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

/** Heading outline and graphics without a text alternative, read in the page. */
function structure(page: Page): Promise<{ levels: string; h1: number; skips: string[]; graphics: number; noAlt: string[] }> {
  return page.evaluate(() => {
      const hs = [...document.querySelectorAll<HTMLElement>("h1,h2,h3,h4,h5,h6")].filter((h) => h.getClientRects().length > 0 && !h.closest("[aria-hidden='true']"));
      const levels = hs.map((h) => Number(h.tagName[1]));
      const skips: string[] = [];
      levels.forEach((l, i) => { if (i > 0 && l > levels[i - 1] + 1) skips.push(`h${levels[i - 1]}->h${l} "${hs[i].textContent?.trim().slice(0, 30)}"`); });
      const h1 = levels.filter((l) => l === 1).length;
      // Graphics: visible svg/canvas/img larger than 40 px, not aria-hidden, must have a text alternative.
      const name = (e: Element) => e.getAttribute("aria-label") || (e.getAttribute("aria-labelledby") ? e.getAttribute("aria-labelledby")!.split(/\s+/).map((id) => document.getElementById(id)?.textContent ?? "").join(" ").trim() : "") || e.querySelector(":scope > title")?.textContent || (e as HTMLImageElement).alt || "";
      const graphics = [...document.querySelectorAll<HTMLElement>("svg, canvas, img")].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 40 && r.height > 40 && !e.closest("[aria-hidden='true']") && e.getAttribute("role") !== "presentation" && e.getAttribute("role") !== "none"; });
      const noAlt = graphics.filter((e) => !name(e).trim() && !(e.closest("figure")?.querySelector("figcaption")?.textContent?.trim())).map((e) => `${e.tagName.toLowerCase()}.${(e.getAttribute("class") ?? "").slice(0, 30)} ${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`);
      return { levels: levels.join(""), h1, skips, graphics: graphics.length, noAlt };
    });
}

// Red proof: a planted h3 straight after the h1 and an unnamed 100 px svg must both be reported, and vanish once removed.
test("the structure checks turn red on a planted heading skip and an unnamed graphic", async ({ page }, info) => {
  test.skip(!info.project.name.startsWith("static-desktop"), "one project");
  await page.goto(PAGES.how_it_works);
  await expect(page.locator("main h1")).toBeVisible();
  await page.evaluate(() => {
    const h = document.createElement("h3"); h.className = "v31-planted"; h.textContent = "planted";
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("class", "v31-planted"); svg.setAttribute("width", "100"); svg.setAttribute("height", "100");
    document.querySelector("main h1")?.after(h, svg);
  });
  const red = await structure(page);
  expect(red.skips.some((x) => x.includes('"planted"'))).toBe(true);
  expect(red.noAlt.some((x) => x.startsWith("svg.v31-planted"))).toBe(true);
  await page.evaluate(() => document.querySelectorAll(".v31-planted").forEach((e) => e.remove()));
  const green = await structure(page);
  expect({ skips: green.skips, noAlt: green.noAlt }).toEqual({ skips: [], noAlt: [] });
});

for (const [name, url] of Object.entries(PAGES)) for (const width of [1440, 390]) for (const theme of ["light", "dark"] as const) {
  test(`real ${name} ${width} ${theme}`, async ({ page }, info) => {
    test.skip(!info.project.name.startsWith("static-desktop"), "viewport set here");
    test.setTimeout(300_000);
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(url);
    await page.waitForLoadState("networkidle");
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator("[aria-busy='true']")).toHaveCount(0, { timeout: 60_000 });
    const res = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
    const axe = res.violations.flatMap((x) => x.nodes.map((n) => `${x.id} (${x.impact}): ${n.target.join(" ")}`));
    const struct = await structure(page);
    // Skip link from the document start.
    await page.evaluate(() => { const a = document.createElement("div"); a.id = "v31-start"; a.tabIndex = -1; document.body.prepend(a); a.focus(); });
    await page.keyboard.press("Tab");
    const skipFocused = await page.evaluate(() => document.activeElement?.classList.contains("skip") ?? false);
    const skipVisible = await page.evaluate(() => { const r = document.activeElement?.getBoundingClientRect(); return !!r && r.width > 1 && r.height > 1; });
    await page.keyboard.press("Enter");
    const skipLands = await page.evaluate(() => ({ inMain: !!document.activeElement?.closest("main"), tag: document.activeElement?.tagName.toLowerCase() }));
    await page.evaluate(() => document.getElementById("v31-start")?.remove());
    // Tab walk from the page's load state (reload): strict cyclic order from the load focus point, plus a focus indicator at each stop.
    await page.reload();
    await page.waitForLoadState("networkidle");
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await expect(page.locator("[aria-busy='true']")).toHaveCount(0, { timeout: 60_000 });
    const walk = await page.evaluate((sel) => {
      const list = [...document.querySelectorAll<HTMLElement>(sel)].filter((el) => !el.closest("[inert]") && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden");
      list.forEach((el, i) => el.setAttribute("data-kb", String(i)));
      const a = document.activeElement;
      let first = 0;
      if (a && a !== document.body) { const self = list.indexOf(a as HTMLElement); if (self >= 0) first = (self + 1) % list.length; else { const i = list.findIndex((el) => (a.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0); first = i < 0 ? 0 : i; } }
      const w = window as unknown as { kb: number[]; noRing: string[] };
      w.kb = []; w.noRing = [];
      document.addEventListener("focusin", (e) => {
        const el = e.target as HTMLElement; const at = el.getAttribute?.("data-kb"); if (at === null || at === undefined) return;
        if (!w.kb.includes(Number(at))) w.kb.push(Number(at));

      });
      return { n: list.length, first };
    }, FOCUSABLE);
    for (let i = 0; i < walk.n + 2; i++) {
      await page.keyboard.press("Tab");
      await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null; if (!el || !el.hasAttribute("data-kb")) return;
        const cs = getComputedStyle(el); const af = getComputedStyle(el, "::after");
        const ring = (cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow && cs.boxShadow !== "none") || (parseFloat(af.borderTopWidth) > 0 && af.content !== "none");
        if (!ring) (window as unknown as { noRing: string[] }).noRing.push(`${el.tagName.toLowerCase()} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 30)} | outline=${cs.outlineStyle}/${cs.outlineWidth} shadow=${cs.boxShadow} after=${af.content}/${af.borderTopWidth}`);
      });
    }
    const got = await page.evaluate(() => { const w = window as unknown as { kb: number[]; noRing: string[] }; return { kb: w.kb, noRing: [...new Set(w.noRing)] }; });
    const expected = Array.from({ length: walk.n }, (_, i) => (walk.first + i) % walk.n);
    const orderOk = got.kb.join(",") === expected.join(",");
    const out = { axe, h1: struct.h1, skips: struct.skips, noAlt: struct.noAlt, skipFocused, skipVisible, skipLands, orderOk, missed: walk.n - got.kb.length, noRing: got.noRing };
    expect(out).toEqual({ axe: [], h1: 1, skips: [], noAlt: [], skipFocused: true, skipVisible: true, skipLands: { inMain: true, tag: "h1" }, orderOk: true, missed: 0, noRing: [] });
  });
}
