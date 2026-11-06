// Vite mode figma bootstrap: adds the gate-only CSS and marks <html> with the ?figma-state value before the first render.
// Session F1 made it (WP3). main.tsx calls it behind import.meta.env.MODE === "figma", so no other build contains this CSS
// ([data-figma-gate] hides the FIXTURE banner only under the pixel gate; the dist test proves production CSS and JS lack it).
import { figmaState } from "./state";

// The focus-all state (TN-2 option b) draws the :focus-visible ring of tokens.css on every focus specimen at once.
// "white" is the ARCH-21 FA4 white halo of the tokens.css focus rule; the gate masks the ring colour (masks.json SPEC-RING-*).
const CSS = `[data-figma-gate] .fixture-banner{display:none}
[data-figma-state="focus-all"] [data-focus-specimen]{outline:2px solid var(--mark-core);outline-offset:3px;box-shadow:0 0 0 3px var(--focus-gap,var(--bg-canvas)),0 0 0 7px white}`;

export function installFigmaMode(): void {
  const style = document.createElement("style");
  style.dataset.figmaMode = "";
  style.textContent = CSS;
  document.head.append(style);
  const state = figmaState();
  if (state) document.documentElement.dataset.figmaState = state;
}
