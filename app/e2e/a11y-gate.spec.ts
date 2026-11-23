// The V31 accessibility gate (RUNBOOK-v2 V31 WP1, ARCH-27, RUNBOOK-v3 V31 row): axe-core with tags wcag2a wcag2aa wcag21a wcag21aa
// wcag22aa on every public and workbench route x light/dark x 390/1280 px, zero violations of any impact, plus no page-level
// horizontal scroll at 390 and 320 px on the workbench routes (public routes: e2e/reflow.spec.ts), and on every route at 390 and
// 1280 px a keyboard walk (2.1.1, 2.4.3), 1.4.12 text spacing and 2.4.11 focus not obscured in both themes. Session V31 made it (WP1).
// Public routes come from the static route registry with the synthetic fixture run; workbench routes use the re-seeded synthetic
// API sample (one project, one run) that playwright.config.ts starts. Planted defects (an unlabeled control, a tabindex=2 control, a clipping box, a sticky overlay, a frozen slider) prove each gate can turn red.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { AXE_TAGS, focusObscured, SPACING, textProblems } from "./a11y-checks";
import { SKIP_TO_MAIN } from "../src/api/emptyValue";
import { APP_DIR, fillPath, staticPaths } from "./static-routes";

const THEMES = ["light", "dark"] as const;
const WIDTHS = [390, 1280] as const;
const bill = JSON.parse(readFileSync(join(APP_DIR, "src", "fixtures", "synthetic", "public", "bill.json"), "utf8")) as { latest_run_of_bill: string };
const group = (name: string) => join(APP_DIR, "src", "routes", "public", `${name}.tsx`);
const PATHS = [...new Set([...staticPaths(), ...staticPaths(group("results")), ...staticPaths(group("compare"))])];
// Plus the results views reached by query: the table view and the county page (Alachua, FIPS 12001).
const PUBLIC = [
  ...PATHS.map((p) => ({ name: p, url: fillPath(p, bill.latest_run_of_bill) })),
  // V31-gate2: the query goes after fillPath (which reads "?" after a param as the optional marker and would glue it into the path).
  { name: "/fl/:bill/:run?view=table", url: `${fillPath("/fl/:bill/:run", bill.latest_run_of_bill)}&view=table` },
  { name: "/fl/:bill/:run?geo=county:12001", url: `${fillPath("/fl/:bill/:run", bill.latest_run_of_bill)}&geo=county:12001` },
];
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";
// V31-gate2: every workbench route in the registry (routes/workbench.tsx), so a new route is gated without editing this list.
const wbSrc = readFileSync(join(APP_DIR, "src", "routes", "workbench.tsx"), "utf8");
const wbP = /const P = "([^"]+)"/.exec(wbSrc)?.[1] ?? "";
const WORKBENCH = [...wbSrc.matchAll(/path: (`[^`]*`|"[^"]*"|P)\s*,/g)].map((m) => (m[1] === "P" ? wbP : m[1].slice(1, -1).replace("${P}", wbP)));

/** The seeded sample's project and run ids, read once through the preview's /api proxy. */
async function sampleIds(page: Page): Promise<{ id: string; run: string }> {
  const projects = (await (await page.request.get("/api/projects")).json()) as { id: string }[];
  expect(projects.length, "the synthetic API sample holds a project").toBeGreaterThan(0);
  const id = projects[0].id;
  const runs = (await (await page.request.get(`/api/projects/${id}/runs`)).json()) as { run_id: string }[];
  expect(runs.length, "the synthetic API sample holds a run").toBeGreaterThan(0);
  return { id, run: runs[0].run_id };
}

async function open(page: Page, url: string, theme: (typeof THEMES)[number], width: number): Promise<void> {
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ colorScheme: theme });
  await page.goto(url);
  await page.waitForLoadState("networkidle");
  await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
  await page.evaluate(() => document.fonts.ready);
  await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
}

async function violations(page: Page): Promise<string[]> {
  const res = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  return res.violations.flatMap((v) => v.nodes.map((n) => `${v.id} (${v.impact}): ${n.target.join(" ")}`));
}

const one = (name: string) => name !== "desktop-1440x900";

test("the workbench route list is the whole registry", () => {
  expect(WORKBENCH.length).toBe((wbSrc.match(/\bpath: /g) ?? []).length);
  expect(WORKBENCH).toContain("/workbench/settings");
  expect(WORKBENCH.every((p) => p.startsWith("/workbench"))).toBe(true);
});

// V31-gate2: the query views are really opened. fillPath() reads "?" after a param as the optional-segment marker, so a view URL is built
// from the plain results path plus its query; the table view shows the county table and the county page its county CSV button.
test("the gate's table and county entries open the table view and the county page", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  const table = PUBLIC.find((r) => r.name === "/fl/:bill/:run?view=table")!;
  const county = PUBLIC.find((r) => r.name === "/fl/:bill/:run?geo=county:12001")!;
  expect(new URL(table.url, "http://x").searchParams.get("view")).toBe("table");
  expect(new URL(county.url, "http://x").searchParams.get("geo")).toBe("county:12001");
  await open(page, table.url, "light", 1280);
  await expect(page.locator(".rs-table").first()).toBeVisible();
  await open(page, county.url, "light", 1280);
  await expect(page.getByRole("button", { name: "Download county CSV" })).toBeVisible();
});

test("the gate turns red on a planted unlabeled control", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC[0].url, "light", 1280);
  await page.evaluate(() => { const b = document.createElement("button"); b.className = "v31-planted"; document.querySelector("main")?.append(b); });
  expect((await violations(page)).some((v) => v.startsWith("button-name") && v.includes(".v31-planted"))).toBe(true);
});

for (const r of PUBLIC) for (const theme of THEMES) for (const width of WIDTHS) {
  test(`axe ${r.name} ${theme} ${width}: zero violations`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    await open(page, r.url, theme, width);
    expect(await violations(page)).toEqual([]);
  });
}

// The refusal pages and the catch-all page (session V31-catchall): an unknown run_hash (UNKNOWN_RUN_TITLE), a run whose data file
// fails to load (the "failed" state, the run chunk answered 404) and an unmatched URL (F7's NotFound on the * route). Each test first
// checks the page's own h1 is shown, so an empty page cannot pass.
const RESULTS_URL = fillPath("/fl/:bill/:run", bill.latest_run_of_bill);
const REFUSALS = [
  { name: "unknown run", url: fillPath("/fl/:bill/:run", "b".repeat(64)), heading: "This run is not in this workspace", setup: async (_page: Page) => {} },
  { name: "catch-all", url: "/no-such-page", heading: null, setup: async (_page: Page) => {} },
  {
    name: "failed run file",
    url: RESULTS_URL,
    heading: "This run's data does not match this app version",
    setup: (page: Page) => page.route(`**/assets/run.${bill.latest_run_of_bill}*.js`, (r) => r.fulfill({ status: 404, body: "" })),
  },
];

for (const r of REFUSALS) for (const theme of THEMES) for (const width of WIDTHS) {
  test(`axe ${r.name} page ${theme} ${width}: zero violations`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    await r.setup(page);
    await open(page, r.url, theme, width);
    if (r.heading) await expect(page.getByRole("heading", { name: r.heading })).toBeVisible();
    else await expect(page.locator("main[data-page-state='not_found'] h1")).toHaveText(/\S/);
    expect(await violations(page)).toEqual([]);
  });
}

for (const path of WORKBENCH) {
  for (const theme of THEMES) for (const width of WIDTHS) {
    test(`axe ${path} ${theme} ${width}: zero violations`, async ({ page }, info) => {
      test.skip(one(info.project.name), "viewport set here; one project is enough");
      const ids = await sampleIds(page);
      await open(page, path.replace(":id", ids.id).replace(":run", ids.run), theme, width);
      expect(await violations(page)).toEqual([]);
    });
  }
  for (const width of [390, 320]) {
    test(`${path} at ${width} px: no page-level horizontal scroll`, async ({ page }, info) => {
      test.skip(one(info.project.name), "viewport set here; one project is enough");
      const ids = await sampleIds(page);
      await open(page, path.replace(":id", ids.id).replace(":run", ids.run), "light", width);
      const s = await page.evaluate(() => { const el = document.scrollingElement as HTMLElement; return { scrollWidth: el.scrollWidth, clientWidth: el.clientWidth }; });
      expect(s.scrollWidth).toBeLessThanOrEqual(s.clientWidth);
    });
  }
}

/** Every route as a resolved URL (workbench ids from the sample). */
async function every(page: Page): Promise<{ name: string; url: string }[]> {
  const ids = await sampleIds(page);
  return [...PUBLIC, ...WORKBENCH.map((p) => ({ name: p, url: p.replace(":id", ids.id).replace(":run", ids.run) }))];
}
const ALL = [...PUBLIC.map((r) => r.name), ...WORKBENCH];

/** Puts the sequential focus starting point before the first page control: a tabindex=-1 anchor as the first child of body. */
async function focusStart(page: Page): Promise<void> {
  await page.evaluate(() => {
    let a = document.getElementById("v31-kb-start");
    if (!a) { a = document.createElement("div"); a.id = "v31-kb-start"; a.tabIndex = -1; document.body.prepend(a); }
    a.focus();
  });
}

/** The keyboard walk (2.1.1, 2.4.3) on a freshly opened page: no positive tabindex, Tab reaches every visible control, the first Tab
 *  lands on the first control after the load focus point (control 0 when nothing is focused; the app's route focus moves to the page
 *  heading, so then the first control after that heading), and the whole order is document order from there, wrapping once. It starts
 *  from the page's own load state (not a planted anchor), where a browser sends Tab to positive-tabindex controls first. One round trip
 *  per Tab: an in-page focusin listener records the order (a per-Tab evaluate timed out under load 80+). Returns the problems; [] passes. */
async function keyboardProblems(page: Page): Promise<string[]> {
  const out = (await page.locator("[tabindex]").evaluateAll((els) => els.filter((e) => Number(e.getAttribute("tabindex")) > 0).map((e) => e.outerHTML.slice(0, 80)))).map((h) => `positive tabindex: ${h}`);
  const wanted = await page.evaluate((sel) => {
    document.querySelectorAll("[data-kb-order]").forEach((el) => el.removeAttribute("data-kb-order"));
    // V31-gate2: only Tab stops count. A tabindex=-1 control (roving tabindex, reached by arrow keys) is not one, and a radio group has
    // one Tab stop: its checked radio, else its first radio.
    const radioStop = (el: HTMLElement) => {
      if (!(el instanceof HTMLInputElement) || el.type !== "radio" || !el.name) return true;
      const group = [...document.querySelectorAll<HTMLInputElement>(`input[type="radio"][name="${CSS.escape(el.name)}"]`)].filter((r) => r.form === el.form && !r.disabled);
      return el === (group.find((r) => r.checked) ?? group[0]);
    };
    const list = [...document.querySelectorAll<HTMLElement>(sel)].filter((el) => !el.closest("[inert]") && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden" && el.getAttribute("tabindex") !== "-1" && radioStop(el));
    list.forEach((el, i) => el.setAttribute("data-kb-order", String(i)));
    const w = window as unknown as { kbSeen: number[]; kbOn?: boolean };
    w.kbSeen = [];
    if (!w.kbOn) {
      w.kbOn = true;
      document.addEventListener("focusin", (e) => {
        const at = (e.target as HTMLElement).getAttribute?.("data-kb-order");
        if (at !== null && at !== undefined && !w.kbSeen.includes(Number(at))) w.kbSeen.push(Number(at));
      });
    }
    return list.length;
  }, FOCUSABLE);
  test.setTimeout(30_000 + wanted * 1_000);
  // The first control after the load focus point, in document order (0 when nothing is focused or nothing follows it). When the
  // load focus is itself a listed control, Tab starts at the next one (that control comes last, after the wrap).
  const first = await page.evaluate(() => {
    const a = document.activeElement;
    const list = [...document.querySelectorAll<HTMLElement>("[data-kb-order]")];
    if (!a || a === document.body || list.length === 0) return 0;
    const self = list.indexOf(a as HTMLElement);
    if (self >= 0) return (self + 1) % list.length;
    const i = list.findIndex((el) => (a.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0);
    return i < 0 ? 0 : i;
  });
  for (let i = 0; i < wanted + 2; i += 1) await page.keyboard.press("Tab");
  const seen = await page.evaluate(() => (window as unknown as { kbSeen: number[] }).kbSeen);
  const missed = await page.evaluate((s) => [...document.querySelectorAll<HTMLElement>("[data-kb-order]")].filter((el) => !s.includes(Number(el.dataset.kbOrder))).map((el) => `${el.tagName.toLowerCase()} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 40)}`), seen);
  out.push(...missed.map((m) => `Tab never reaches: ${m}`));
  if (wanted > 0 && seen[0] !== first) out.push(`first Tab lands on control ${seen[0]}, not the first page control ${first}`);
  const expected = Array.from({ length: wanted }, (_, i) => (first + i) % wanted);
  if (seen.join(",") !== expected.slice(0, seen.length).join(",")) out.push(`Tab order ${seen.join(",")} is not document order ${expected.join(",")}`);
  return out;
}

/** The 2.4.11 walk: Tab from the page start through every control and list each focused control hidden under a sticky or fixed layer. */
async function obscuredProblems(page: Page): Promise<string[]> {
  const count = await page.evaluate((sel) => document.querySelectorAll(sel).length, FOCUSABLE);
  test.setTimeout(30_000 + count * 1_000);
  await focusStart(page);
  const hidden: string[] = [];
  for (let i = 0; i < count; i++) {
    await page.keyboard.press("Tab");
    const res = await page.evaluate(focusObscured);
    if (res) hidden.push(res);
  }
  return hidden;
}

// Red proofs: each planted defect must turn its gate red, and the same page must pass again once the plant is removed.
test("the keyboard gate turns red on a planted tabindex=2 control, then passes without it", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  // The results page has controls after the plant (end of main), so a browser's positive-tabindex jump shows as an order break.
  const url = PUBLIC.find((r) => r.name === "/fl/:bill/:run")!.url;
  await open(page, url, "light", 1280);
  await page.evaluate(() => { const b = document.createElement("button"); b.className = "v31-planted"; b.tabIndex = 2; b.textContent = "planted"; document.querySelector("main")?.append(b); });
  const red = await keyboardProblems(page);
  expect(red.some((p) => p.startsWith("positive tabindex:") && p.includes("v31-planted"))).toBe(true);
  expect(red.some((p) => p.startsWith("Tab order ") || p.startsWith("first Tab lands on control"))).toBe(true);
  await open(page, url, "light", 1280);
  expect(await keyboardProblems(page)).toEqual([]);
});

test("the keyboard gate passes when the load focus is itself a control (Tab starts at the next control)", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC.find((r) => r.name === "/fl/:bill/:run")!.url, "light", 1280);
  await page.evaluate((sel) => document.querySelectorAll<HTMLElement>(sel)[2]?.focus(), FOCUSABLE);
  expect(await keyboardProblems(page)).toEqual([]);
});

// Green proof (session V31-gate2): roving tabindex (a tablist whose inactive tab has tabindex=-1, reached by arrow keys) and a radio group
// (one Tab stop, the checked radio) are correct keyboard patterns, so the walk must not report their non-Tab-stop members.
test("the keyboard gate passes a roving-tabindex tablist and a radio group", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC[0].url, "light", 1280);
  await page.evaluate(() => {
    const box = document.createElement("div"); box.className = "v31-planted";
    box.innerHTML = '<div role="tablist" aria-label="planted tabs"><button role="tab" aria-selected="true">One</button><button role="tab" aria-selected="false" tabindex="-1">Two</button></div><fieldset><legend>planted radios</legend><label><input type="radio" name="v31p" value="a"> A</label><label><input type="radio" name="v31p" value="b" checked> B</label><label><input type="radio" name="v31p" value="c"> C</label></fieldset>';
    document.querySelector("main")?.append(box);
  });
  expect(await keyboardProblems(page)).toEqual([]);
});

test("the 1.4.12 gate turns red on a planted overflow-hidden box that clips its text, then passes without it", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC[0].url, "light", 1280);
  await page.addStyleTag({ content: SPACING });
  await page.evaluate(() => { const d = document.createElement("div"); d.className = "v31-planted"; d.style.cssText = "height:12px;width:160px;overflow:hidden"; d.innerHTML = "<span>planted text that wraps onto several lines and is clipped by its fixed-height box</span>"; document.querySelector("main")?.append(d); });
  expect((await page.evaluate(textProblems)).some((p) => p.startsWith("clipped:") && p.includes("v31-planted"))).toBe(true);
  await page.evaluate(() => document.querySelector(".v31-planted")?.remove());
  expect(await page.evaluate(textProblems)).toEqual([]);
});

test("the 2.4.11 gate turns red on a planted sticky overlay over a control, then passes without it", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC[0].url, "light", 1280);
  await page.evaluate(() => {
    const b = document.createElement("button"); b.className = "v31-planted-focus"; b.textContent = "planted"; document.querySelector("main")?.prepend(b);
    const o = document.createElement("div"); o.className = "v31-planted-overlay"; o.style.cssText = "position:fixed;inset:0;z-index:2147483647;background:transparent"; document.body.append(o);
  });
  expect((await obscuredProblems(page)).some((p) => p.includes("v31-planted-focus"))).toBe(true);
  await page.evaluate(() => { document.querySelector(".v31-planted-overlay")?.remove(); document.querySelector(".v31-planted-focus")?.remove(); });
  expect(await obscuredProblems(page)).toEqual([]);
});

for (const name of ALL) for (const width of WIDTHS) {
  test(`keyboard ${name} ${width}: no positive tabindex, Tab from the page start reaches every visible control in document order`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    const r = (await every(page)).find((x) => x.name === name)!;
    await open(page, r.url, "light", width);
    expect(await keyboardProblems(page)).toEqual([]);
  });

  for (const theme of THEMES) {
    test(`1.4.12 ${name} ${theme} ${width}: text spacing clips or overlaps no text`, async ({ page }, info) => {
      test.skip(one(info.project.name), "viewport set here; one project is enough");
      const r = (await every(page)).find((x) => x.name === name)!;
      await open(page, r.url, theme, width);
      await page.addStyleTag({ content: SPACING });
      expect(await page.evaluate(textProblems)).toEqual([]);
    });

    test(`2.4.11 ${name} ${theme} ${width}: no focused control is hidden under a sticky layer`, async ({ page }, info) => {
      test.skip(one(info.project.name), "viewport set here; one project is enough");
      const r = (await every(page)).find((x) => x.name === name)!;
      await open(page, r.url, theme, width);
      expect(await obscuredProblems(page)).toEqual([]);
    });
  }
}

// The skip link (session V31-skip, WCAG 2.4.1): on every route it is the first focusable element, hidden until focused. From the
// document start (a tabindex=-1 point before everything, where a keyboard user is after clicking the page top) one Tab focuses it and
// shows it; Enter moves focus into the main landmark, onto its h1. On load ARCH-18 already focuses the page h1 inside main, so the
// load state needs no skip; the strict keyboard walk above meets the skip link last, after the wrap.
for (const name of ALL) for (const width of WIDTHS) {
  test(`skip link ${name} ${width}: first focusable, Tab from the document start shows it, Enter focuses the main h1`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    const r = (await every(page)).find((x) => x.name === name)!;
    await open(page, r.url, "light", width);
    const firstFocusable = await page.evaluate((sel) => {
      const el = [...document.querySelectorAll<HTMLElement>(sel)].find((e) => !e.closest("[inert]") && e.getClientRects().length > 0);
      return el ? `${el.tagName.toLowerCase()}.${el.className}|${(el.textContent ?? "").trim()}` : null;
    }, FOCUSABLE);
    expect(firstFocusable).toBe(`a.sr skip|${SKIP_TO_MAIN}`);
    await focusStart(page);
    await page.keyboard.press("Tab");
    const skip = page.locator("a.skip");
    await expect(skip).toBeFocused();
    const box = await skip.boundingBox();
    expect(box && box.width > 1 && box.height > 1, "the focused skip link is visible").toBe(true);
    await page.keyboard.press("Enter");
    const at = await page.evaluate(() => { const a = document.activeElement; return { inMain: !!a?.closest("main"), tag: a?.tagName.toLowerCase() ?? null }; });
    expect(at).toEqual({ inMain: true, tag: "h1" });
  });
}

// Heading order (session V31-headings, WCAG 1.3.1 and 2.4.6): every route at 390 and 1280 px has exactly one visible h1 and never
// skips a level going down (h1 then h3 is a skip). Hidden headings (aria-hidden, display none) are not read and are not counted.
for (const name of ALL) for (const width of WIDTHS) {
  test(`headings ${name} ${width}: one h1, no skipped level`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    const r = (await every(page)).find((x) => x.name === name)!;
    await open(page, r.url, "light", width);
    const h = await page.evaluate(() => {
      const hs = [...document.querySelectorAll<HTMLElement>("h1,h2,h3,h4,h5,h6")].filter((e) => e.getClientRects().length > 0 && !e.closest("[aria-hidden='true']"));
      const levels = hs.map((e) => Number(e.tagName[1]));
      const skips = levels.flatMap((l, i) => (i > 0 && l > levels[i - 1] + 1 ? [`h${levels[i - 1]} -> h${l} "${(hs[i].textContent ?? "").trim().slice(0, 30)}"`] : []));
      return { h1: levels.filter((l) => l === 1).length, skips };
    });
    expect(h).toEqual({ h1: 1, skips: [] });
  });
}

/** The WP2 slider keyboard script, per visible range input: Home reaches the minimum, End the maximum, ArrowRight from the minimum
 *  moves up one step, and aria-valuetext is set and follows the value (W6 sliders once F6 merges; RUNBOOK-v3 W20). */
async function sliderProblems(page: Page): Promise<string[]> {
  const out: string[] = [];
  const n = await page.locator("input[type='range']:visible").count();
  for (let i = 0; i < n; i++) {
    const s = page.locator("input[type='range']:visible").nth(i);
    const name = (await s.getAttribute("aria-label")) ?? `slider ${i}`;
    const read = () => s.evaluate((el: HTMLInputElement) => ({ v: Number(el.value), min: Number(el.min || 0), max: Number(el.max || 100), t: el.getAttribute("aria-valuetext") ?? "" }));
    await s.focus();
    await page.keyboard.press("Home");
    const lo = await read();
    if (lo.v !== lo.min) out.push(`${name}: Home gives ${lo.v}, not the minimum ${lo.min}`);
    if (!lo.t) out.push(`${name}: no aria-valuetext`);
    await page.keyboard.press("ArrowRight");
    const up = await read();
    if (!(up.v > lo.v)) out.push(`${name}: ArrowRight does not move up from the minimum`);
    if (up.t === lo.t) out.push(`${name}: aria-valuetext "${up.t}" does not follow the value`);
    await page.keyboard.press("End");
    const hi = await read();
    if (hi.v !== hi.max) out.push(`${name}: End gives ${hi.v}, not the maximum ${hi.max}`);
  }
  return out;
}

test("the slider script turns red on a planted slider whose aria-valuetext never changes", async ({ page }, info) => {
  test.skip(one(info.project.name), "viewport set here; one project is enough");
  await open(page, PUBLIC[0].url, "light", 1280);
  await page.evaluate(() => { const s = document.createElement("input"); s.type = "range"; s.min = "0"; s.max = "4"; s.value = "2"; s.setAttribute("aria-label", "planted"); s.setAttribute("aria-valuetext", "fixed"); document.querySelector("main")?.prepend(s); });
  expect(await sliderProblems(page)).toEqual(['planted: aria-valuetext "fixed" does not follow the value']);
});

for (const name of ALL) for (const width of WIDTHS) {
  test(`sliders ${name} ${width}: arrows, Home and End work and aria-valuetext follows`, async ({ page }, info) => {
    test.skip(one(info.project.name), "viewport set here; one project is enough");
    const r = (await every(page)).find((x) => x.name === name)!;
    await open(page, r.url, "light", width);
    expect(await sliderProblems(page)).toEqual([]);
  });
}
