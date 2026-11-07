// Vite mode figma bootstrap: adds the gate-only CSS and marks <html> with the ?figma-state value before the first render.
// Session F1 made it (WP3). main.tsx calls it behind import.meta.env.MODE === "figma", so no other build contains this CSS
// ([data-figma-gate] hides the FIXTURE banner only under the pixel gate; the dist test proves production CSS and JS lack it).
import { figmaState } from "./state";

const CSS = `[data-figma-gate] .fixture-banner{display:none}`;

const FOCUS_ALL = '[data-figma-state="focus-all"] ';

/** Top-level parts of a selector list (commas inside :is(), :not() and the like stay in their part). */
function selectorParts(sel: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let cur = "";
  for (const ch of sel) {
    if (ch === "(" || ch === "[") depth++;
    else if (ch === ")" || ch === "]") depth--;
    if (ch === "," && depth === 0) { out.push(cur.trim()); cur = ""; } else cur += ch;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

/** F1 gate tightening (item 2): the focus-all selector for a production selector, or null when it has no :focus-visible. Each
 *  :focus-visible becomes [data-focus-specimen] (the same specificity, 0,1,0) under the focus-all state, so the Spec frame draws the
 *  production ring rules of tokens.css and components.css themselves, never a copy. */
export function focusAllSelector(sel: string): string | null {
  const parts = selectorParts(sel).filter((p) => p.includes(":focus-visible"));
  if (!parts.length) return null;
  return parts.map((p) => FOCUS_ALL + p.replaceAll(":focus-visible", "[data-focus-specimen]")).join(", ");
}

/** The focus-all rules derived from every :focus-visible rule of the loaded style sheets (inside @media and @supports as well). */
function focusAllCss(skip: Node): string {
  const walk = (rules: CSSRuleList): string => {
    let text = "";
    for (const r of rules) {
      if (r instanceof CSSStyleRule) {
        const sel = focusAllSelector(r.selectorText);
        if (sel) text += `${sel}{${r.style.cssText}}`;
      } else if (r instanceof CSSMediaRule) {
        const inner = walk(r.cssRules);
        if (inner) text += `@media ${r.conditionText}{${inner}}`;
      } else if (r instanceof CSSSupportsRule) {
        const inner = walk(r.cssRules);
        if (inner) text += `@supports ${r.conditionText}{${inner}}`;
      }
    }
    return text;
  };
  let text = "";
  for (const sheet of document.styleSheets) {
    if (sheet.ownerNode === skip) continue;
    try { text += walk(sheet.cssRules); } catch { /* a sheet not yet loaded has no rules; rebuilt on its load event */ }
  }
  return text;
}

export function installFigmaMode(): void {
  const style = document.createElement("style");
  style.dataset.figmaMode = "";
  style.textContent = CSS;
  document.head.append(style);
  const state = figmaState();
  if (state) document.documentElement.dataset.figmaState = state;
  if (state !== "focus-all") return;
  // The focus-all state (TN-2 option b) draws the :focus-visible ring on every focus specimen at once. Its rules are re-derived whenever
  // a style sheet is added or loads (lazy route CSS), so the gated frame always shows the production ring.
  const ring = document.createElement("style");
  ring.dataset.figmaFocusAll = "";
  document.head.append(ring);
  const build = () => { const t = focusAllCss(ring); if (ring.textContent !== t) ring.textContent = t; };
  build();
  window.addEventListener("load", build);
  document.addEventListener("load", build, true);
  new MutationObserver(build).observe(document.head, { childList: true, subtree: true, characterData: true });
}
