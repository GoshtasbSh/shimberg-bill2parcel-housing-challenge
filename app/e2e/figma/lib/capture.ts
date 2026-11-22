// Specimen capture for the component gate: renders one /gallery specimen pinned at a whole-pixel fixed position, screenshots it on a
// transparent background and reads its text runs (ruling 2 of 2026-11-06: text is gated by geometry). Session F1 made it (resume 4), out
// of components.spec.ts, so the icon guard plants (icon-guard.spec.ts) capture exactly as the gate does, with one planted change. Run 9
// (BUG T) adds each run's painted colour per text node, so a wrong text colour under the text masks fails the gate. F3 run 10 (H2)
// sizes the viewport to the Figma PNG (the 1000 x 979 county map was cut at 720 px).
import type { Browser } from "@playwright/test";
import { segColours, SPECIMEN_VIEWPORT, specimenViewport, type BuildPaint, type BuildRadius, type Overflow, type Rect, type TextRun } from "./checks.ts";
import { markHtml } from "./render.ts";

export type Comp = { name: string; png: string; selector: string; route: string };
export type Probe = { x: number; y: number; w: number; h: number; transform: string; paint: string[]; overflow: Overflow; root: { w: number; h: number; display: string } | null };
export type Capture = { actual: Buffer; pre: Probe; at: Probe; runs: TextRun[]; paints: BuildPaint[]; radii: BuildRadius[]; clip: { x: number; y: number; width: number; height: number } };

/** Browser side (BUG 7d, checker run 10): every non-text paint the specimen draws: backgrounds, borders, outlines and box shadows of every
 *  element and its ::before and ::after, and the fill and stroke of every SVG shape. Text colour is gated per run (BUG T). */
function paints(node: Element): BuildPaint[] {
  const out: BuildPaint[] = [];
  const name = (el: Element) => `${el.tagName.toLowerCase()}${typeof el.className === "string" && el.className ? `.${el.className.trim().split(/\s+/).join(".")}` : ""}`;
  for (const el of [node, ...node.querySelectorAll("*")]) {
    // The opacity product from the element up to the specimen (Figma folds node opacity into the paint alpha, as for text).
    let opacity = 1;
    for (let p: Element | null = el; p; p = p === node ? null : p.parentElement) opacity *= Number(getComputedStyle(p).opacity);
    if (el instanceof SVGElement && !(el instanceof SVGSVGElement)) {
      if (el.closest("defs, clipPath, mask")) continue;
      const st = getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden") continue;
      if (!["path", "circle", "rect", "line", "polyline", "polygon", "ellipse"].includes(el.tagName.toLowerCase())) continue;
      if (st.fill !== "none" && !st.fill.startsWith("url(") && Number(st.fillOpacity) > 0) out.push({ el: name(el), prop: "fill", value: st.fill, opacity: opacity * Number(st.fillOpacity) });
      if (st.stroke !== "none" && !st.stroke.startsWith("url(") && parseFloat(st.strokeWidth) > 0 && Number(st.strokeOpacity) > 0) out.push({ el: name(el), prop: "stroke", value: st.stroke, opacity: opacity * Number(st.strokeOpacity) });
      continue;
    }
    if (el instanceof SVGElement) continue;
    for (const pe of ["", "::before", "::after"]) {
      const st = getComputedStyle(el, pe || null);
      if (pe && (st.content === "none" || st.content === "normal")) continue;
      if (st.display === "none" || st.visibility === "hidden") continue;
      const at = `${name(el)}${pe}`;
      out.push({ el: at, prop: "background-color", value: st.backgroundColor, opacity });
      for (const side of ["top", "right", "bottom", "left"])
        if (parseFloat(st.getPropertyValue(`border-${side}-width`)) > 0 && st.getPropertyValue(`border-${side}-style`) !== "none") out.push({ el: at, prop: `border-${side}-color`, value: st.getPropertyValue(`border-${side}-color`), opacity });
      if (st.outlineStyle !== "none" && parseFloat(st.outlineWidth) > 0) out.push({ el: at, prop: "outline-color", value: st.outlineColor, opacity });
      if (st.boxShadow !== "none") out.push({ el: at, prop: "box-shadow", value: st.boxShadow, opacity });
    }
  }
  return out;
}

/** Browser side (F1 run 13, bug 1): the corner radii of the specimen's elements, held to the Figma cornerRadius of their node. css: the four
 *  computed border radii in px (a percentage resolved against the box); svg: a solid-stroked <rect>'s rx plus half its stroke width (the
 *  radius of its outer edge; a dashed rect lies on the clip, which is read below); clip: the round radii of a clip-path inset(). */
function radii(node: Element): BuildRadius[] {
  const out: BuildRadius[] = [];
  const name = (el: Element) => `${el.tagName.toLowerCase()}${typeof el.className === "string" && el.className ? `.${el.className.trim().split(/\s+/).join(".")}` : ""}`;
  for (const el of [node, ...node.querySelectorAll("*")]) {
    const st = getComputedStyle(el);
    if (st.display === "none") continue;
    const b = el.getBoundingClientRect();
    const clip = /round\s+([^)]*)\)/.exec(st.clipPath);
    if (clip) {
      const v = clip[1].split(/\s+/).map(parseFloat).filter(Number.isFinite);
      if (v.length) out.push({ el: name(el), kind: "clip", r: [v[0], v[1] ?? v[0], v[2] ?? v[0], v[3] ?? v[1] ?? v[0]], w: b.width, h: b.height });
    }
    if (el instanceof SVGElement) {
      if (el.closest("defs, clipPath, mask") || el.tagName.toLowerCase() !== "rect") continue;
      if (st.stroke === "none" || !(parseFloat(st.strokeWidth) > 0) || st.strokeDasharray !== "none") continue;
      const r = (parseFloat(st.rx) || 0) + parseFloat(st.strokeWidth) / 2;
      out.push({ el: name(el), kind: "svg", r: [r, r, r, r], w: b.width, h: b.height });
      continue;
    }
    const px = (prop: string): number => {
      const tok = st.getPropertyValue(prop).trim().split(/\s+/)[0] ?? "0";
      return tok.endsWith("%") ? (parseFloat(tok) / 100) * b.width : parseFloat(tok) || 0;
    };
    out.push({ el: name(el), kind: "css", r: ["top-left", "top-right", "bottom-right", "bottom-left"].map((c) => px(`border-${c}-radius`)), w: b.width, h: b.height });
  }
  return out;
}

/** Browser side: the specimen's box, its own transform, and the computed paint (colours, opacity) of it and every descendant. */
function probe(node: Element): Probe {
  const r = node.getBoundingClientRect();
  const paint = [node, ...node.querySelectorAll("*")].map((n) => {
    const st = getComputedStyle(n);
    return [st.color, st.backgroundColor, st.borderTopColor, st.borderRightColor, st.borderBottomColor, st.borderLeftColor, st.fill, st.stroke, st.outlineColor, st.opacity].join(" ");
  });
  // F1 run 11 (item 6): how far any descendant reaches past the specimen box (pinned to the Figma PNG size, so growth is clipped, not
  // resized), and the box's own scroll overflow.
  const overflow = { left: 0, top: 0, right: 0, bottom: 0, scrollW: node.scrollWidth - node.clientWidth, scrollH: node.scrollHeight - node.clientHeight };
  // SVG shapes are left out: their geometry box is not what they paint (the dashed stamp's backing rect sits 2 px outside, clipped by the
  // edge's clip-path); the outermost <svg> box stands for them.
  for (const el of node.querySelectorAll("*")) {
    if (el instanceof SVGElement && !(el instanceof SVGSVGElement && !el.parentElement?.closest("svg"))) continue;
    const b = el.getBoundingClientRect();
    if (!b.width && !b.height) continue;
    overflow.left = Math.max(overflow.left, r.left - b.left);
    overflow.top = Math.max(overflow.top, r.top - b.top);
    overflow.right = Math.max(overflow.right, b.right - r.right);
    overflow.bottom = Math.max(overflow.bottom, b.bottom - r.bottom);
  }
  // The component root (the specimen's first element): its own box and display, for the size check of shrink-to-fit components.
  const first = node.firstElementChild;
  const rb = first?.getBoundingClientRect();
  const root = first && rb ? { w: rb.width, h: rb.height, display: getComputedStyle(first).display } : null;
  return { x: r.x, y: r.y, w: r.width, h: r.height, transform: getComputedStyle(node).transform, paint, overflow, root };
}

/** Browser side: every text run of the specimen, one per rendered line, relative to the specimen origin. A run is the outermost element
 *  holding a non-empty text node (inline children such as the Brand's accent "2" belong to it); its text is innerText (text-transform). */
type RawRun = { text: string; line: number; box: [number, number, number, number]; size: number; weight: number; segs: Array<{ text: string; fill: string; opacity: number; fx?: string[] }> };
function textRuns(node: Element): RawRun[] {
  const o = node.getBoundingClientRect();
  const holders = [node, ...node.querySelectorAll("*")].filter((el) => !(el instanceof SVGElement) && [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent ?? "").trim()));
  const set = new Set(holders);
  const tops = holders.filter((el) => { for (let p = el.parentElement; p && node.contains(p); p = p.parentElement) if (set.has(p)) return false; return true; });
  return tops.flatMap((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const lines: Array<[number, number, number, number]> = [];
    for (const r of [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0).sort((a, b) => a.top - b.top || a.left - b.left)) {
      const same = lines.find((l) => Math.abs(l[1] + l[3] / 2 - (r.top + r.height / 2)) < r.height / 2);
      if (same) { const x1 = Math.max(same[0] + same[2], r.right); same[0] = Math.min(same[0], r.left); same[2] = x1 - same[0]; same[1] = Math.min(same[1], r.top); }
      else lines.push([r.left, r.top, r.width, r.height]);
    }
    const cs = getComputedStyle(el);
    const text = (el as HTMLElement).innerText.replace(/\s+/g, " ").trim();
    // BUG T: the colour each text node paints (-webkit-text-fill-color, which is color unless set) and the opacity product up to the specimen.
    const segs: RawRun["segs"] = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      const host = t.parentElement;
      if (!host || host.closest("svg") || !(t.textContent ?? "").trim()) continue;
      let opacity = 1;
      for (let p: Element | null = host; p; p = p === node ? null : p.parentElement) opacity *= Number(getComputedStyle(p).opacity);
      // Checker run 10 (BUG 2a, 7b): pseudo-element colours and text paint other than colour, from the text's element up to the root.
      const fx: string[] = [];
      const hs = getComputedStyle(host);
      // F5r H1 (checker, lead OK 2026-11-08): an ancestor decoration is not drawn across an atomic inline (inline-block, -flex, -grid,
      // -table), a float or an out-of-flow box; once the walk steps out of one, ancestor decorations no longer count.
      let drawsDeco = true;
      for (let p: Element | null = host; p; p = p === node ? null : p.parentElement) {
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
    return lines.map((l, line) => ({ text, line, box: [l[0] - o.x, l[1] - o.y, l[2], l[3]] as [number, number, number, number], size: parseFloat(cs.fontSize), weight: Number(cs.fontWeight), segs }));
  });
}

/** Renders and captures one specimen; `plant` (icon-guard.spec.ts) changes the specimen in the page before the capture. */
export async function captureSpecimen(browser: Browser, c: Comp, theme: "light" | "dark", plant?: (node: Element) => void, png?: { width: number; height: number }): Promise<Capture> {
  // F3 run 10 (H2): the viewport grows to the Figma PNG (lib/checks.ts specimenViewport), so a specimen over 1280 x 720 is never cut.
  const ctx = await browser.newContext({ deviceScaleFactor: 1, reducedMotion: "reduce", colorScheme: theme, viewport: specimenViewport(png ?? SPECIMEN_VIEWPORT) });
  await ctx.addInitScript(markHtml, { "data-figma-gate": "", "data-theme": theme });
  const page = await ctx.newPage();
  try {
    await page.goto(c.route);
    await page.evaluate(() => document.fonts.ready);
    const el = page.locator(c.selector.replaceAll("{theme}", theme)).first();
    // The page-04 PNGs are transparent outside the component: clear every ancestor background so the screenshot is too (WP2).
    await el.evaluate((node) => {
      for (let n = node.parentElement; n; n = n.parentElement) n.style.setProperty("background", "transparent", "important");
    });
    await el.scrollIntoViewIfNeeded();
    if (plant) await el.evaluate(plant);
    // Lift the specimen to a whole-pixel fixed position, as stamp-dash.spec.ts does: a transform snap of a specimen laid out at a fractional
    // x or y (dark column x.625, every row y.03125) still paints its SVG off the pixel grid. The node stays in the DOM inside its
    // [data-theme-scope] block, so tokens resolve as before; its box is pinned to the measured size, and the rest of the page is hidden so
    // nothing shows through its transparent pixels. Size and computed colours are checked unchanged against the in-flow render.
    const pre = await el.evaluate(probe);
    const saved = await el.evaluate((node: HTMLElement, sz) => {
      const keys = ["position", "left", "top", "width", "height", "min-height", "max-width", "margin", "box-sizing", "z-index", "visibility"];
      const prior = { body: document.body.style.visibility, node: keys.map((k) => [k, node.style.getPropertyValue(k), node.style.getPropertyPriority(k)]) };
      document.body.style.visibility = "hidden";
      Object.assign(node.style, { position: "fixed", left: "0px", top: "0px", width: `${sz.w}px`, height: `${sz.h}px`, minHeight: "0", maxWidth: "none", margin: "0", boxSizing: "border-box", zIndex: "9999", visibility: "visible" });
      return prior;
    }, { w: pre.w, h: pre.h });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const at = await el.evaluate(probe);
    const b = await el.boundingBox();
    if (!b) throw new Error(`component ${c.name}: specimen not rendered`);
    const clip = { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) };
    const actual = await page.screenshot({ clip, animations: "disabled", caret: "hide", omitBackground: true });
    const runs = (await el.evaluate(textRuns)).map(({ segs, ...r }) => ({ ...r, box: r.box as Rect, colours: segColours(segs) }));
    const painted = await el.evaluate(paints);
    const corner = await el.evaluate(radii);
    await el.evaluate((node: HTMLElement, prior) => {
      document.body.style.visibility = prior.body;
      for (const [k, v, pr] of prior.node) node.style.setProperty(k, v, pr);
    }, saved);
    return { actual, pre, at, runs, paints: painted, radii: corner, clip };
  } finally {
    await ctx.close();
  }
}
