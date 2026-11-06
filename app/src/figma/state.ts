// The ?figma-state=<state_id> hook of the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0, routes.json figma_state).
// Session F1 made it (WP3). It reads the query only in the Vite mode figma; in any other build the check folds to null and the
// query name is tree-shaken out of dist (tested by the dist test).
export function figmaState(): string | null {
  if (import.meta.env.MODE !== "figma") return null;
  return new URLSearchParams(window.location.search).get("figma-state");
}
