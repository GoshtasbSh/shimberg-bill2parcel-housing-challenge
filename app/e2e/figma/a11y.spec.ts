// The section 5.0 accessibility checks the pixel gate never overrides, on every built frame's route: 1.4.10 reflow at 320 CSS px
// (no page-level horizontal scroll), 1.4.12 text spacing (no clipped or overlapping text) and 2.4.11 focus not obscured (Tab walk).
// Session F1 made it (WP3); WP2 added 1.4.4 (every route at 640 px, the clip and overlap rule) and the 320 px loss-of-function walk
// (each control the routes.json actions reach at 1280 px must be reachable at 320 px by keyboard).
import { expect, test } from "@playwright/test";
import { loadRoutes, loadScope, packPresent, type RouteSpec } from "./lib/pack.ts";
import { openFrame } from "./lib/render.ts";
import { parseColours, ringPaintMisses } from "./lib/checks.ts";

const routes = packPresent() ? loadRoutes() : new Map<string, RouteSpec>();
const built = packPresent() ? loadScope().entries.filter((e) => e.state === "check") : [];

/** The section 5.0 clip and overlap rule, run in the page (1.4.12 with the spacing injected, 1.4.4 at 640 px). */
function textProblems(): string[] {
  const out: string[] = [];
  // WP2: a visually hidden (.sr, 1 x 1 clip) element is not visible text, so neither the clip nor the overlap rule applies to it.
  const srOnly = (el: Element) => { for (let n: Element | null = el; n; n = n.parentElement) { const r = n.getBoundingClientRect(); if (r.width <= 1 && r.height <= 1 && /hidden|clip/.test(getComputedStyle(n).overflow + getComputedStyle(n).clip)) return true; } return false; };
  const textEls = [...document.querySelectorAll<HTMLElement>("body *")].filter((el) => [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent ?? "").trim()) && el.getClientRects().length && !srOnly(el));
  const name = (el: Element) => (el as HTMLElement).dataset?.figmaKey ?? `${el.tagName.toLowerCase()}.${typeof (el as HTMLElement).className === "string" ? (el as HTMLElement).className : ""}`;
  for (const el of document.querySelectorAll<HTMLElement>("body *")) {
    const cs = getComputedStyle(el);
    const clip = /hidden|clip/.test(cs.overflowX + cs.overflowY);
    if (clip && !srOnly(el) && (el.textContent ?? "").trim() && (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1)) out.push(`clipped: ${name(el)}`);
  }
  // WP2: compare the visible part of each text box: clipped by every ancestor that does not let overflow show (a scroll pane or a
  // clipping box), so text scrolled out of view in its own pane is not reported as overlapping the content beneath that pane.
  const visible = (el: Element, r: DOMRect) => {
    let [l, t, rr, b] = [r.left, r.top, r.right, r.bottom];
    for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (cs.overflowX === "visible" && cs.overflowY === "visible") continue;
      const c = n.getBoundingClientRect();
      [l, t, rr, b] = [Math.max(l, c.left), Math.max(t, c.top), Math.min(rr, c.right), Math.min(b, c.bottom)];
    }
    return { left: l, top: t, right: rr, bottom: b };
  };
  const boxes = textEls.map((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return { el, r: visible(el, range.getBoundingClientRect()) };
  });
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const ox = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
    const oy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
    if (ox > 1 && oy > 1) out.push(`overlap: ${name(a.el)} / ${name(b.el)}`);
  }
  return out;
}

const SPACING = "*{line-height:1.5!important;letter-spacing:0.12em!important;word-spacing:0.16em!important}p{margin-bottom:2em!important}";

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
    const ident = () => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      return el.dataset.figmaKey ?? el.getAttribute("aria-label") ?? (el.textContent ?? "").trim().slice(0, 60);
    };
    // At 1280 px: run the routes.json actions; record the control each step reaches (the focused element after a key, the clicked key).
    const wide = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 1280, height: 800 }, state: null });
    const wanted: string[] = [];
    for (const a of r().actions) {
      if (a.op === "press" && a.value) { await wide.page.keyboard.press(a.value); const id = await wide.page.evaluate(ident); if (id) wanted.push(id); }
      if (a.op === "click" && a.source_key) wanted.push(a.source_key);
    }
    await wide.ctx.close();
    // At 320 px: a full Tab walk must reach each recorded control (same key, label or text).
    const narrow = await openFrame(browser, r(), { theme: "light", gate: false, viewport: { width: 320, height: 800 }, state: null });
    const total = await narrow.page.evaluate(() => document.querySelectorAll("a[href],button:not([disabled]),input,select,textarea,[tabindex]:not([tabindex='-1'])").length);
    const reached = new Set<string>();
    for (let i = 0; i < total + 1; i++) {
      await narrow.page.keyboard.press("Tab");
      const id = await narrow.page.evaluate(ident);
      if (id) reached.add(id);
    }
    await narrow.ctx.close();
    expect(wanted.length, "routes.json actions reach no control at 1280 px").toBeGreaterThan(0);
    expect(wanted.filter((w) => !reached.has(w)), "controls reachable at 1280 px but not by keyboard at 320 px").toEqual([]);
  });

  test(`${e.slug} 2.4.11: no focused element is entirely hidden under a sticky layer`, async ({ browser }) => {
    const { ctx, page } = await openFrame(browser, r(), { theme: "light", gate: false, state: null });
    const count = await page.evaluate(() => document.querySelectorAll("a[href],button:not([disabled]),input,select,textarea,[tabindex]:not([tabindex='-1'])").length);
    const hidden: string[] = [];
    for (let i = 0; i < count; i++) {
      await page.keyboard.press("Tab");
      const res = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || el === document.body || el.closest("[aria-modal='true']")) return null;
        const r = el.getBoundingClientRect();
        const pts = [[r.left + r.width / 2, r.top + r.height / 2], [r.left + 2, r.top + 2], [r.right - 2, r.top + 2], [r.left + 2, r.bottom - 2], [r.right - 2, r.bottom - 2]];
        const covered = pts.every(([x, y]) => {
          const hit = document.elementFromPoint(x, y);
          if (!hit || el.contains(hit) || hit.contains(el)) return false;
          for (let n: Element | null = hit; n; n = n.parentElement) if (/sticky|fixed/.test(getComputedStyle(n).position)) return true;
          return false;
        });
        return covered ? (el.dataset.figmaKey ?? el.outerHTML.slice(0, 80)) : null;
      });
      if (res) hidden.push(res);
    }
    await ctx.close();
    expect(hidden).toEqual([]);
  });
}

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
