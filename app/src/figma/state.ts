// The ?figma-state=<state_id> hook of the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0, routes.json figma_state).
// Session F1 made it (WP3). It reads the query only in the Vite mode figma; in any other build the check folds to null and the
// query name and the state list are tree-shaken out of dist (tested by the dist test).
// The F1 resume run added the known-state list, with "scoped-bill" (decision D7: F0b frames D11 and M17, same route as D2/M2).

/** Every figma_state routes.json names, plus focus-all (TN-2 option b) and scoped-bill (D7). An unknown value is ignored. */
export const FIGMA_STATES = ["focus-all", "passed", "pending", "provider-refused", "re-running", "scoped-bill"] as const;
export type FigmaStateId = (typeof FIGMA_STATES)[number];

export function figmaState(): FigmaStateId | null {
  if (import.meta.env.MODE !== "figma") return null;
  const v = new URLSearchParams(window.location.search).get("figma-state");
  return (FIGMA_STATES as readonly string[]).includes(v ?? "") ? (v as FigmaStateId) : null;
}
