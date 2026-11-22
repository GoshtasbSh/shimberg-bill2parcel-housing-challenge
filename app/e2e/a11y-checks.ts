// Page-side accessibility checks shared by the F1 pixel-gate a11y spec (e2e/figma/a11y.spec.ts) and the V31 route gate
// (e2e/a11y-gate.spec.ts): the section 5.0 clip and overlap rule (1.4.12, 1.4.4), the 1.4.12 spacing stylesheet and the 2.4.11
// focus-not-obscured probe. Session F1 wrote textProblems (WP2) inside its spec; session V31 moved it here unchanged and added the probe.

/** The V31 axe rule set (ARCH-27, ARCH section 6 item 7): every violation of any impact under these tags fails. */
export const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** The section 5.0 clip and overlap rule, run in the page (1.4.12 with the spacing injected, 1.4.4 at 640 px). */
export function textProblems(): string[] {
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

export const SPACING = "*{line-height:1.5!important;letter-spacing:0.12em!important;word-spacing:0.16em!important}p{margin-bottom:2em!important}";

/** 2.4.11 (run in the page after each Tab): the focused element when every probe point of it lands on a sticky or fixed layer that is
 *  not its own, else null. Elements inside an aria-modal dialog are skipped (the dialog owns the screen). Moved from the F1 spec. */
export function focusObscured(): string | null {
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
}
