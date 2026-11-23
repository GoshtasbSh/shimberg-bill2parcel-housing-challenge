// Browser-side steps of the FIGMA PIXEL GATE: open a frame's route in a fixed render context, wait for fonts the section 5.0 way,
// collect every data-figma-key element (box, text Range box and lines, computed type and colour) and ask CDP which font face drew it.
// Session F1 made it (WP3); gate.spec.ts, a11y.spec.ts, axe.spec.ts and fonts.spec.ts use it.
import type { Browser, BrowserContext, CDPSession, Page } from "@playwright/test";
import { FIGMA_FONTS, type FigmaFamily } from "../fonts.ts";
import { frameUrl, type RouteSpec, type TextNode, type Theme } from "./pack.ts";

/** No animation, transition or caret, so two renders of one frame are identical. */
const STILL = "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}";

export type OpenOptions = { theme: Theme | null; colorScheme?: "light" | "dark"; gate?: boolean; viewport?: { width: number; height: number }; state?: string | null };

/**
 * Init-script body that sets attributes on <html> before the first layout. Chromium runs init scripts before the parser creates the
 * <html> element, so a plain setAttribute is lost; a MutationObserver re-applies the attributes the moment the element exists.
 */
export function markHtml(attrs: Record<string, string>): void {
  const apply = () => {
    const h = document.documentElement;
    if (h) for (const [k, v] of Object.entries(attrs)) h.setAttribute(k, v);
    return !!h;
  };
  apply();
  const mo = new MutationObserver(() => apply());
  mo.observe(document, { childList: true });
  document.addEventListener("DOMContentLoaded", () => { apply(); mo.disconnect(); });
}

/** A context at the frame viewport, dsf 1, reduced motion, with data-figma-gate and data-theme set before the first layout. */
export async function openFrame(browser: Browser, r: RouteSpec, o: OpenOptions): Promise<{ ctx: BrowserContext; page: Page }> {
  const vp = o.viewport ?? { width: r.viewport.width, height: r.viewport.height };
  const ctx = await browser.newContext({
    viewport: vp,
    deviceScaleFactor: 1,
    isMobile: r.viewport.isMobile,
    hasTouch: r.viewport.hasTouch,
    reducedMotion: "reduce",
    colorScheme: o.colorScheme ?? (o.theme ?? "light"),
  });
  const attrs: Record<string, string> = {};
  if (o.gate ?? true) attrs["data-figma-gate"] = "";
  if (o.theme) attrs["data-theme"] = o.theme;
  await ctx.addInitScript(markHtml, attrs);
  await ctx.addInitScript(
    ({ still }) => {
      const add = () => {
        const s = document.createElement("style");
        s.textContent = still;
        document.head.append(s);
      };
      if (document.head) add();
      else document.addEventListener("DOMContentLoaded", add);
    },
    { still: STILL },
  );
  const page = await ctx.newPage();
  await page.goto(frameUrl(r, o.state === undefined ? (r.figma_state?.value ?? null) : o.state));
  // Lazy routes (WP2: /gallery is a React.lazy chunk) render a Suspense fallback with aria-busy first; wait until the route is in.
  await page.waitForLoadState("networkidle");
  // Session V27 (F6): a live slider re-running a point is busy by design (D-3.2, the W6-rerunning frame); it carries data-live-busy and
  // does not hold the shot. Any other aria-busy (a loading route or fetch) still does.
  await page.waitForFunction(() => !!document.querySelector("#root > *") && !document.querySelector("[aria-busy='true']:not([data-live-busy])"));
  return { ctx, page };
}

/** Runs the routes.json actions (click a source key, press a key). */
export async function runActions(page: Page, r: RouteSpec): Promise<void> {
  for (const a of r.actions) {
    if (a.op === "press" && a.value) await page.keyboard.press(a.value);
    // The design pack's routes.json names the clicked element `key`; older specs used `source_key`.
    const target = a.source_key ?? a.key;
    if (a.op === "click" && target) await page.locator(keySelector(target)).click();
  }
}

/** CSS attribute selector for a data-figma-key (keys hold quotes, brackets, slashes and spaces). */
export function keySelector(key: string): string {
  return `[data-figma-key="${key.replace(/["\\]/g, "\\$&").replace(/\n/g, "\\a ")}"]`;
}

/**
 * Section 5.0 fonts: for each family, weight and size in the frame's TEXT nodes, document.fonts.load("<weight> <size>px <family>", text),
 * then document.fonts.ready. Returns an error for every load that resolves to no FontFace (a family name mismatch).
 */
export async function loadFonts(page: Page, texts: TextNode[]): Promise<string[]> {
  const groups = new Map<string, { css: string; weight: number; size: number; text: string }>();
  for (const t of texts) {
    const f = FIGMA_FONTS[t.style.fontFamily as FigmaFamily];
    const css = f ? f.cssFamily : t.style.fontFamily;
    const id = `${css}|${t.style.fontWeight}|${t.style.fontSize}`;
    const g = groups.get(id) ?? { css, weight: t.style.fontWeight, size: t.style.fontSize, text: "" };
    g.text += t.characters;
    groups.set(id, g);
  }
  return page.evaluate(async (gs) => {
    const errors: string[] = [];
    for (const g of gs) {
      const faces = await document.fonts.load(`${g.weight} ${g.size}px "${g.css}"`, g.text || "a");
      if (faces.length === 0) errors.push(`fonts: "${g.css}" ${g.weight} ${g.size}px resolved to no FontFace (family name mismatch)`);
    }
    await document.fonts.ready;
    return errors;
  }, [...groups.values()]);
}

export type DomItem = {
  key: string;
  box: [number, number, number, number];
  textBox: [number, number, number, number] | null;
  lines: number;
  text: string;
  style: Record<string, string>;
  colours: Array<{ prop: string; value: string }>;
  /** F1 run 13: the four computed border radii in px (a percentage resolved against the box), top-left first. */
  radii: number[];
  /** BUG T: per text node the painted colour (-webkit-text-fill-color) and the opacity product up to the document. */
  segs: Array<{ text: string; fill: string; opacity: number; fx?: string[] }>;
};

/** Every data-figma-key element, boxes relative to the root element (data-figma-key = slug). */
export async function collectDom(page: Page, slug: string): Promise<{ root: [number, number, number, number] | null; items: DomItem[] }> {
  return page.evaluate((rootKey) => {
    const els = [...document.querySelectorAll<HTMLElement>("[data-figma-key]")];
    const rootEl = els.find((e) => e.dataset.figmaKey === rootKey);
    if (!rootEl) return { root: null, items: [] };
    const r0 = rootEl.getBoundingClientRect();
    const rel = (r: DOMRect): [number, number, number, number] => [r.left - r0.left, r.top - r0.top, r.width, r.height];
    const items = els.map((el) => {
      const cs = getComputedStyle(el);
      const hasOwnText = [...el.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && (n.textContent ?? "").trim() !== "");
      let textBox: [number, number, number, number] | null = null;
      let lines = 0;
      if ((el.textContent ?? "").trim() !== "") {
        const range = document.createRange();
        range.selectNodeContents(el);
        textBox = rel(range.getBoundingClientRect());
        lines = new Set([...range.getClientRects()].filter((r) => r.width > 0).map((r) => Math.round(r.top))).size;
      }
      const colours: Array<{ prop: string; value: string }> = [];
      if (hasOwnText || el instanceof SVGElement) colours.push({ prop: "color", value: cs.color });
      colours.push({ prop: "background-color", value: cs.backgroundColor });
      for (const side of ["top", "right", "bottom", "left"]) {
        if (parseFloat(cs.getPropertyValue(`border-${side}-width`)) > 0 && cs.getPropertyValue(`border-${side}-style`) !== "none") colours.push({ prop: `border-${side}-color`, value: cs.getPropertyValue(`border-${side}-color`) });
      }
      if (cs.boxShadow !== "none") colours.push({ prop: "box-shadow", value: cs.boxShadow });
      if (/gradient\(/.test(cs.backgroundImage)) colours.push({ prop: "background-image", value: cs.backgroundImage });
      if (cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0) colours.push({ prop: "outline-color", value: cs.outlineColor });
      for (const s of [el, ...el.querySelectorAll("svg *")]) {
        const ss = getComputedStyle(s);
        if (s instanceof SVGElement && ss.fill !== "none") colours.push({ prop: "fill", value: ss.fill });
        // F1 run 13: a stroke counts only when it paints (width, opacity, display and visibility), so a stamp edge set to width 0 is no stroke.
        if (s instanceof SVGElement && ss.stroke !== "none" && parseFloat(ss.strokeWidth) > 0 && Number(ss.strokeOpacity) > 0 && Number(ss.opacity) > 0 && ss.display !== "none" && ss.visibility !== "hidden") colours.push({ prop: "stroke", value: ss.stroke });
      }
      const segs: Array<{ text: string; fill: string; opacity: number; fx?: string[] }> = [];
      if (textBox) {
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        for (let t = walker.nextNode(); t; t = walker.nextNode()) {
          const host = t.parentElement;
          if (!host || host.closest("svg") || !(t.textContent ?? "").trim()) continue;
          let opacity = 1;
          for (let p: Element | null = host; p; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);
          // Checker run 10 (BUG 2a, 7b): pseudo-element colours and text paint other than colour, from the text's element up to the root.
          const fx: string[] = [];
          const hs = getComputedStyle(host);
          // F5r H1 (checker, lead OK 2026-11-08): an ancestor decoration is not drawn across an atomic inline (inline-block, -flex, -grid,
          // -table), a float or an out-of-flow box; once the walk steps out of one, ancestor decorations no longer count.
          let drawsDeco = true;
          for (let p: Element | null = host; p; p = p.parentElement) {
            const ps = getComputedStyle(p);
            for (const pe of ["::first-letter", "::first-line"]) {
              const q = getComputedStyle(p, pe);
              for (const k of ["color", "webkitTextFillColor", "textShadow", "textDecorationLine", "webkitTextStrokeWidth", "backgroundColor"] as const)
                // F5r ruling A: text-decoration-line is not inherited, so a pseudo-element of decorated text computes none; only a pseudo that adds its own decoration counts.
                if (q[k] !== (k === "backgroundColor" ? "rgba(0, 0, 0, 0)" : ps[k]) && !(k === "textDecorationLine" && q[k] === "none")) fx.push(`${pe} ${k} ${q[k]}`);
            }
            if (drawsDeco && ps.textDecorationLine !== "none") fx.push(`text-decoration-line ${ps.textDecorationLine}`);
            if (/^inline-(block|flex|grid|table)$/.test(ps.display) || ps.float !== "none" || ps.position === "absolute" || ps.position === "fixed") drawsDeco = false;
            if (ps.filter !== "none") fx.push(`filter ${ps.filter}`);
            if (ps.mixBlendMode !== "normal") fx.push(`mix-blend-mode ${ps.mixBlendMode}`);
          }
          if (hs.textShadow !== "none") fx.push(`text-shadow ${hs.textShadow}`);
          if (parseFloat(hs.webkitTextStrokeWidth) > 0) fx.push(`-webkit-text-stroke-width ${hs.webkitTextStrokeWidth}`);
          segs.push({ text: t.textContent ?? "", fill: getComputedStyle(host).webkitTextFillColor, opacity, ...(fx.length ? { fx } : {}) });
        }
      }
      const bb = el.getBoundingClientRect();
      const radii = ["top-left", "top-right", "bottom-right", "bottom-left"].map((c) => {
        const tok = cs.getPropertyValue(`border-${c}-radius`).trim().split(/\s+/)[0] ?? "0";
        return tok.endsWith("%") ? (parseFloat(tok) / 100) * bb.width : parseFloat(tok) || 0;
      });
      const style: Record<string, string> = {};
      for (const p of ["font-family", "font-size", "font-weight", "line-height", "letter-spacing", "font-feature-settings", "font-variation-settings", "font-optical-sizing"]) style[p] = cs.getPropertyValue(p);
      return { key: el.dataset.figmaKey ?? "", box: rel(el.getBoundingClientRect()), textBox, lines, text: (el.innerText ?? el.textContent ?? "").trim(), style, colours, radii, segs };
    });
    return { root: rel(r0), items };
  }, slug);
}

/** Each token custom property resolved to its computed rgb() in the active theme (non-colour properties dropped). */
export async function resolveTokens(page: Page, names: string[]): Promise<string[]> {
  return page.evaluate((ns) => {
    const host = document.createElement("div");
    host.style.color = "rgb(1, 2, 3)";
    const probe = document.createElement("span");
    host.append(probe);
    document.body.append(host);
    const out: string[] = [];
    for (const n of ns) {
      probe.style.color = `var(${n})`;
      const c = getComputedStyle(probe).color;
      if (c !== "rgb(1, 2, 3)") out.push(c);
    }
    host.remove();
    return out;
  }, names);
}

/** The platform font faces CDP reports for the text inside the keyed element (familyName, isCustomFont, glyphCount). */
export async function platformFonts(cdp: CDPSession, key: string): Promise<Array<{ familyName: string; isCustomFont: boolean; glyphCount: number }>> {
  const { root } = await cdp.send("DOM.getDocument", { depth: 0 });
  const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: keySelector(key) });
  if (!nodeId) return [];
  const { fonts } = await cdp.send("CSS.getPlatformFontsForNode", { nodeId });
  return fonts;
}

export async function cdpFor(page: Page): Promise<CDPSession> {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("DOM.enable");
  await cdp.send("CSS.enable");
  return cdp;
}
