// The run's place scope for page copy (lead decision 5, 2026-11-22): a run of one county names it, a run of all 67 Florida counties
// keeps the statewide words, any other count names the count. Session V23 made it; figma mode keeps the frames' own words.
const ALL_COUNTIES = 67;

/** The run's place words: null for a statewide run (all 67 counties), no place list, or figma mode; else "Alachua County" or "3 counties". */
export function scopeName(places: ReadonlyArray<{ kind: string; name?: string }> | null | undefined): string | null {
  if (import.meta.env.MODE === "figma" || !places) return null;
  const counties = places.filter((p) => p.kind === "county");
  if (counties.length === 0 || counties.length >= ALL_COUNTIES) return null;
  return counties.length === 1 && counties[0].name ? counties[0].name : `${counties.length} ${counties.length === 1 ? "county" : "counties"}`;
}

/** "Alachua County results", or the statewide nav word. */
export const resultsLabel = (scope: string | null, statewide: string): string => (scope ? `${scope} results` : statewide);
