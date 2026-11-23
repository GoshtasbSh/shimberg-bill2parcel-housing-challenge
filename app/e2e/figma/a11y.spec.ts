// The section 5.0 accessibility checks the pixel gate never overrides, on every built frame's route: 1.4.10 reflow at 320 CSS px
// (no page-level horizontal scroll), 1.4.12 text spacing (no clipped or overlapping text) and 2.4.11 focus not obscured (Tab walk).
// Session F1 made it (WP3); WP2 added 1.4.4 (every route at 640 px, the clip and overlap rule) and the 320 px loss-of-function walk
// (each control the routes.json actions reach at 1280 px must be reachable at 320 px by keyboard). F3 run 10 (harness fix H1, lead ruling
// "F3 lead rulings" 2026-11-09): a phone frame (m3, m4) runs its actions at its own phone viewport, where its controls exist; an action
// control the page does not render fails at once with its key (never a silent pass or a hang); controls match by role and name
// (lib/checks.ts unreachableControls). Session V31 moved textProblems, SPACING and the 2.4.11 probe to e2e/a11y-checks.ts unchanged.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { loadRoutes, loadScope, packPresent, type RouteSpec } from "./lib/pack.ts";
import { keySelector, openFrame } from "./lib/render.ts";
import { parseColours, parseControl, ringPaintMisses, unreachableControls, type Control } from "./lib/checks.ts";
import { focusObscured, SPACING, textProblems } from "../a11y-checks.ts";

const routes = packPresent() ? loadRoutes() : new Map<string, RouteSpec>();
const built = packPresent() ? loadScope().entries.filter((e) => e.state === "check") : [];


/** H1: the width the actions run at: 1280 px for a desk frame and for every frame without actions (the Tab walk of the desk layout, as
 *  before), the frame's own viewport for a phone frame with actions (m3, m4: the M2 sheet the actions tap is a phone-layout control that
 *  the desk layout never renders). */
function actionViewport(r: RouteSpec): { width: number; height: number; phone: boolean } {
  const phone = (r.viewport.isMobile || r.viewport.width < 768) && r.actions.length > 0;
  return phone ? { width: r.viewport.width, height: r.viewport.height, phone } : { width: 1280, height: 800, phone };
}

/** Role and name of a located control (aria snapshot first line; state such as [pressed] or child text after ":" is not identity),
 *  with whether a disclosure was expanded. */
async function controlOf(loc: Locator): Promise<Control> {
  const line = (await loc.first().ariaSnapshot({ timeout: 10_000 })).split("\n")[0].replace(/^- /, "").trim()
    .replace(/^'(.*)'(:.*)?$/, (_, x: string) => x.replace(/''/g, "'")); // YAML-quoted when the name holds ": "
  const expanded = await loc.first().getAttribute("aria-expanded", { timeout: 10_000 });
  return { ...parseControl(line), ...(expanded === null ? {} : { expanded: expanded === "true" }) };
}

/** H1: runs the routes.json actions at the action viewport and returns the controls they reach. A click target the page does not render
 *  throws with its key. On a phone frame the click is performed (the next action's control appears only in the state it opens), a
 *  pointer-only target (no keyboard focus of its own, such as the M2 sheet surface; the sheet handle and the peek "Why" button are its
 *  keyboard paths) is reported in `skipped` with that reason, and the controls of the end state are walked too (at 320 px as well), so
 *  a phone frame always has controls to compare. */
async function actionControls(page: Page, r: RouteSpec, phone: boolean, walk: (p: Page) => Promise<Control[]>): Promise<{ wanted: Control[]; skipped: string[] }> {
  const wanted: Control[] = [];
  const skipped: string[] = [];
  for (const a of r.actions) {
    if (a.op === "press" && a.value) {
      await page.keyboard.press(a.value);
      const focused = await page.evaluate(() => !!document.activeElement && document.activeElement !== document.body);
      if (focused) wanted.push(await controlOf(page.locator(":focus")));
    }
    const target = a.source_key ?? a.key;
    if (a.op !== "click" || !target) continue;
    const loc = page.locator(keySelector(target)).first();
    await loc.waitFor({ state: "attached", timeout: 10_000 }).catch(() => undefined);
    if ((await loc.count()) === 0) throw new Error(`1.4.10 walk: action control ${target} is not rendered at ${page.viewportSize()?.width} px`);
    const focusable = await loc.evaluate((el) => el.matches("a[href],button:not([disabled]),input:not([disabled]),select,textarea,summary,[tabindex]:not([tabindex='-1'])"));
    if (focusable || !phone) wanted.push(await controlOf(loc));
    else skipped.push(`${target}: pointer-only target (not focusable); the walk compares the state it opens at both widths`);
    if (phone) await loc.click();
  }
  if (phone) wanted.push(...(await walk(page)));
  return { wanted, skipped };
}


for (const e of built) {
  const r = () => routes.get(e.slug) as RouteSpec;

  test(`${e.slug} 1.4.10: no page-level horizontal scroll at 320 px`, async ({ browser }) => {
    const { ctx, page } = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 320, height: 800 }, state: null });
    const [sw, cw] = await page.evaluate(() => [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth]);
    await ctx.close();
    expect(sw, `scrollWidth ${sw} > clientWidth ${cw}`).toBeLessThanOrEqual(cw);
  });

  test(`${e.slug} 1.4.12: text spacing clips or overlaps no text`, async ({ browser }) => {
    const { ctx, page } = await openFrame(browser, r(), { theme: "light", gate: false, state: null });
    await page.addStyleTag({ content: SPACING });
    const problems = await page.evaluate(textProblems);
    await ctx.close();
    expect(problems).toEqual([]);
  });

  test(`${e.slug} 1.4.4: at 640 px (1280 at 200%) no text is clipped or overlapping`, async ({ browser }) => {
    const { ctx, page } = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 640, height: 800 }, state: null });
    const problems = await page.evaluate(textProblems);
    await ctx.close();
    expect(problems).toEqual([]);
  });

  test(`${e.slug} 1.4.10: every control the 1280 px actions reach is reachable at 320 px by keyboard`, async ({ browser }) => {
    const walk = r().actions.length === 0;
    // Tab-walk mode (team lead 2026-11-08, frames with no routes.json actions): identity is the browser's computed role and
    // accessible name (aria snapshot of the focused element), counted per name so losing one of two same-named controls fails.
    // A walk stops when focus reaches the page body or a control it already visited (also ends a focus trap), capped at 400 steps.
    // Session F7 (F7-3): the route h1 holds focus at the start (useFocusH1), so controls before it (the top bar) come only after the walk
    // wraps past the page body once; the walk now stops at the second body or a repeated control, as a keyboard user's wrap does.
    // Menus count (team lead 2026-11-08, "most same as the Figma design"): at 320 px each menu button (aria-expanded="false" or
    // aria-haspopup) is opened with Enter in a fresh page and the walk goes on from there; a control counts if any walk reaches it.
    type Step = Control & { menu: boolean };
    const id = (c: Control) => `${c.role}${c.name ? ` "${c.name}"` : ""}`;
    const tabWalk = async (page: Page, open?: { name: string; nth: number }): Promise<Step[]> => {
      const steps: Step[] = [];
      const seen = new Set<string>();
      let opened = !open;
      let hits = 0;
      let bodies = 0;
      for (let i = 0; i < 400; i++) {
        await page.keyboard.press("Tab");
        const info = await page.evaluate(() => {
          const el = document.activeElement as HTMLElement | null;
          if (!el || el === document.body) return null;
          if (!el.dataset.walkId) el.dataset.walkId = String(Math.random());
          const menu = el.getAttribute("aria-expanded") === "false" || (el.hasAttribute("aria-haspopup") && el.getAttribute("aria-haspopup") !== "false");
          return { tag: el.dataset.walkId, menu };
        });
        if (info === null) { if (++bodies > 1) break; else continue; }
        if (seen.has(info.tag)) break;
        seen.add(info.tag);
        const c = await controlOf(page.locator(":focus"));
        steps.push({ ...c, menu: info.menu });
        if (!opened && open && id(c) === open.name && ++hits === open.nth) {
          opened = true;
          await page.keyboard.press("Enter");
          seen.clear();
          bodies = 0;
        }
      }
      return steps;
    };
    // The wide render: 1280 px, or a phone frame's own viewport (H1). Record the control each action reaches (the focused element
    // after a key, the clicked key), or in tab-walk mode every control the Tab walk reaches.
    const vp = actionViewport(r());
    const wide = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: vp.width, height: vp.height }, state: null });
    const { wanted, skipped } = await actionControls(wide.page, r(), vp.phone, tabWalk);
    if (walk && !vp.phone) wanted.push(...(await tabWalk(wide.page)));
    await wide.ctx.close();
    for (const s of skipped) test.info().annotations.push({ type: "1.4.10 skipped action", description: s });
    // At 320 px: a Tab walk (opening menu buttons) must reach each recorded control with the same role and name, as often.
    const narrow = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 320, height: 800 }, state: null });
    const plain = await tabWalk(narrow.page);
    const tally = (xs: Control[]) => xs.reduce((m, x) => m.set(JSON.stringify([x.role, x.name]), [...(m.get(JSON.stringify([x.role, x.name])) ?? []), x]), new Map<string, Control[]>());
    const got = tally(plain);
    const menus: { name: string; nth: number }[] = [];
    const nth = new Map<string, number>();
    for (const x of plain) { nth.set(id(x), (nth.get(id(x)) ?? 0) + 1); if (x.menu) menus.push({ name: id(x), nth: nth.get(id(x))! }); }
    for (const mb of menus.slice(0, 12)) {
      const f = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 320, height: 800 }, state: null });
      const t = tally(await tabWalk(f.page, mb));
      await f.ctx.close();
      for (const [n, c] of t) if (c.length > (got.get(n)?.length ?? 0)) got.set(n, c);
    }
    // H1: a phone frame's actions open a state of the page (m4: the why view); the 320 px walk of that state (same actions, same clicks)
    // counts too, so its controls are compared with the same state at the frame's own width.
    if (vp.phone) {
      const g = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 320, height: 800 }, state: null });
      const t = tally((await actionControls(g.page, r(), true, tabWalk)).wanted);
      await g.ctx.close();
      for (const [n, c] of t) if (c.length > (got.get(n)?.length ?? 0)) got.set(n, c);
    }
    const missing = unreachableControls(wanted, [...got.values()].flat());
    await narrow.ctx.close();
    expect(wanted.length, "routes.json actions or the Tab walk reach no control").toBeGreaterThan(0);
    expect(missing, "controls (role and name) reachable at the wide width but not by keyboard at 320 px, or renamed there").toEqual([]);
  });

  test(`${e.slug} 2.4.11: no focused element is entirely hidden under a sticky layer`, async ({ browser }) => {
    const { ctx, page } = await openFrame(browser, r(), { theme: "light", gate: false, state: null });
    const count = await page.evaluate(() => document.querySelectorAll("a[href],button:not([disabled]),input,select,textarea,[tabindex]:not([tabindex='-1'])").length);
    const hidden: string[] = [];
    for (let i = 0; i < count; i++) {
      await page.keyboard.press("Tab");
      const res = await page.evaluate(focusObscured);
      if (res) hidden.push(res);
    }
    await ctx.close();
    expect(hidden).toEqual([]);
  });
}

// H1 plant (F3 run 10): an action control the page does not render fails the walk with its key, at the phone viewport too (never a hang
// until the test timeout, never a silent pass).
test("H1 plant: a 1.4.10 action whose control is not rendered fails with its key", async ({ browser }) => {
  const m3 = routes.get("m3");
  test.skip(!m3, "m3 route not in the pack");
  const planted: RouteSpec = { ...(m3 as RouteSpec), actions: [{ op: "click", key: "m2/No such control (plant)[0]", frame: "m2" }] };
  const vp = actionViewport(planted);
  expect(vp).toEqual({ width: 390, height: 844, phone: true });
  const { ctx, page } = await openFrame(browser, planted, { theme: "light", gate: false, viewport: { width: vp.width, height: vp.height }, state: null });
  try {
    await expect(actionControls(page, planted, vp.phone, async () => [])).rejects.toThrow("action control m2/No such control (plant)[0] is not rendered at 390 px");
  } finally {
    await ctx.close();
  }
  expect(actionViewport(routes.get("d2") as RouteSpec)).toEqual({ width: 1280, height: 800, phone: false });
});

// F1 resume 4, ruling 3a (team lead 2026-11-06): buttons and stamps draw the ARCH-21 FA4 ring as a ::after box 5 px outside the control
// (3 px gap kept) with radius control + 3, as the Spec ring frames do (13 for the radius-10 buttons, 9 for the radius-6 stamp): 2 px
// --mark-core inner stroke plus a 2 px white halo outside it. Keyboard focus shows it in both themes and moves no layout box.
// F1 run 11 (gate tightening, item 1): the ring must also be rendered, not only declared: the ::after and every ancestor visible
// (visibility, display, the opacity product 1) and the core and halo painted on a screenshot of the focused control.
for (const theme of ["light", "dark"] as const) {
  test(`FA4 focus ring: ::after at control radius + 3, keyboard focus, no layout shift (${theme})`, async ({ browser }) => {
    test.skip(!routes.get("spec-focus-states"), "spec-focus-states route not in the pack");
    // The Spec specimens render under ?figma-state=focus-all; the attribute that draws all five rings at once is removed, so only real
    // keyboard focus draws a ring.
    const { ctx, page } = await openFrame(browser, { ...(routes.get("spec-focus-states") as RouteSpec), actions: [] }, { theme, gate: false, state: "focus-all" });
    await page.locator("[data-focus-specimen]").first().waitFor();
    await page.evaluate(() => document.documentElement.removeAttribute("data-figma-state"));
    const boxes = () => page.evaluate(() => [...document.querySelectorAll("[data-focus-specimen]")].map((el) => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].join(","); }));
    const before = await boxes();
    const seen: Array<Record<string, string>> = [];
    const painted: string[] = [];
    for (let i = 0; i < 40 && seen.length < 4; i++) {
      await page.keyboard.press("Tab");
      const ring = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || !el.matches(".btn, .stamp")) return null;
        const a = getComputedStyle(el, "::after"), s = getComputedStyle(el);
        const core = getComputedStyle(document.documentElement).getPropertyValue("--mark-core").trim();
        // The painted ring box: the containing block is the padding box, so add the control's border to the computed offsets.
        const r = el.getBoundingClientRect();
        const bw = (side: string) => parseFloat(s.getPropertyValue(`border-${side}-width`));
        const ringBox = [r.left + bw("left") + parseFloat(a.left), r.top + bw("top") + parseFloat(a.top), r.right - bw("right") - parseFloat(a.right), r.bottom - bw("bottom") - parseFloat(a.bottom)];
        const outer = [r.left - 5, r.top - 5, r.right + 5, r.bottom + 5];
        // Rendered, not only declared: visibility, display and the opacity product of the ::after and the control's ancestors.
        let opacity = Number(a.opacity);
        let shown = a.visibility === "visible" && a.display !== "none";
        for (let p: Element | null = el; p; p = p.parentElement) { const q = getComputedStyle(p); opacity *= Number(q.opacity); if (q.display === "none" || q.visibility !== "visible") shown = false; }
        return { rendered: `${shown} ${+opacity.toFixed(3)}`, rect: [r.left, r.top, r.width, r.height].join(","), cls: el.className, ctl: s.borderTopLeftRadius, radius: a.borderTopLeftRadius, content: a.content, position: a.position, ring: ringBox.map((v, i) => +(v - outer[i]).toFixed(3)).join(","),
          border: `${a.borderTopWidth} ${a.borderTopStyle} ${a.borderTopColor}`, shadow: a.boxShadow, outline: s.outlineStyle, visible: String(el.matches(":focus-visible")), core };
      });
      if (ring && !seen.some((r) => r.cls === ring.cls)) {
        seen.push(ring);
        // The painted ring on a whole-pixel clip around the control: core (--mark-core) inside the ring box, white halo outside it.
        const [x, y, w, h] = ring.rect.split(",").map(Number);
        const cx = Math.floor(x - 10), cy = Math.floor(y - 10);
        const shot = await page.screenshot({ clip: { x: cx, y: cy, width: Math.ceil(w + 20), height: Math.ceil(h + 20) }, animations: "disabled", caret: "hide" });
        const core = parseColours(ring.core.startsWith("#") ? `rgb(${[1, 3, 5].map((i) => parseInt(ring.core.slice(i, i + 2), 16)).join(",")})` : ring.core)[0];
        painted.push(...ringPaintMisses(shot, [x - 5 - cx, y - 5 - cy, w + 10, h + 10], parseFloat(ring.radius), core, [255, 255, 255, 1]).map((m) => `${ring.cls}: ${m}`));
      }
    }
    const after = await boxes();
    await ctx.close();
    expect(seen.length, "Tab reaches the three buttons and the stamp").toBe(4);
    expect(painted, "the FA4 ring is painted (core and halo on the screenshot)").toEqual([]);
    for (const r of seen) {
      expect(r.visible, r.cls).toBe("true");
      expect(r.rendered, `${r.cls}: ring rendered (visible, displayed, opacity product 1)`).toBe("true 1");
      expect(r.content, r.cls).toBe('""');
      expect(r.position, r.cls).toBe("absolute");
      expect(r.ring, `${r.cls}: painted ring box = control border box + 5 px (3 px gap, 2 px stroke)`).toBe("0,0,0,0");
      expect(parseFloat(r.radius), `${r.cls}: ring radius = control radius + 3 (Spec ring frame)`).toBe(parseFloat(r.ctl) + 3);
      expect(parseFloat(r.radius), r.cls).toBe(r.cls.includes("stamp") ? 9 : 13);
      expect(r.border, `${r.cls}: 2 px --mark-core inner stroke`).toBe("2px solid rgb(24, 39, 45)");
      expect(r.shadow, `${r.cls}: 2 px white halo outside, the 3 px gap keeps the surface`).toMatch(/^rgb\(255, 255, 255\) 0px 0px 0px 2px, rgb\(\d+, \d+, \d+\) 0px 0px 0px 3px inset$/);
      expect(r.outline, `${r.cls}: no second ring`).toBe("none");
    }
    expect(after, "focus moves no layout box").toEqual(before);
  });
}
