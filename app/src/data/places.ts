// The place rollup unit (A2-10 UI, V30 carryover after V23): per county and bill scenario, each place's bill minus today homes paired
// by draw, unincorporated land, the county's new-plat line and the county total, as b2p.places.place_unit writes them. Session V30
// made it; source.ts loads it only when a page asks (dynamic import), so the first route does not carry it.

export type PlaceBand = { median: number; p10: number; p90: number };
export type PlaceRow = PlaceBand & { place: string; name: string | null };
export type PlaceCounty = {
  county_fips: string;
  scenario: string;
  places: PlaceRow[];
  unincorporated: PlaceBand;
  new_plat: PlaceBand;
  county: PlaceBand;
  /** The per-draw sum equals the run's county outcome (true), does not (false), or was not checked (null). */
  matches_county: boolean | null;
};
export type PlacesUnit = { run_hash: string; counties: PlaceCounty[] };

const obj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const str = (v: unknown): v is string => typeof v === "string";

function band(v: unknown): PlaceBand | null {
  if (!obj(v) || !num(v.median) || !num(v.p10) || !num(v.p90) || !(v.p10 <= v.median && v.median <= v.p90)) return null;
  return { median: v.median, p10: v.p10, p90: v.p90 };
}

/** The unit, or null when anything is missing or out of order (the source then refuses it). */
export function parsePlaces(d: unknown, run_hash: string): PlacesUnit | null {
  if (!obj(d) || d.run_hash !== run_hash || d.unit !== "places" || !Array.isArray(d.counties)) return null;
  const counties: PlaceCounty[] = [];
  for (const c of d.counties) {
    if (!obj(c) || !str(c.county_fips) || !/^\d{5}$/.test(c.county_fips) || !str(c.scenario) || !Array.isArray(c.places)) return null;
    const [unincorporated, new_plat, county] = [band(c.unincorporated), band(c.new_plat), band(c.county)];
    if (!unincorporated || !new_plat || !county) return null;
    if (!(c.matches_county === true || c.matches_county === false || c.matches_county === null)) return null;
    const places: PlaceRow[] = [];
    for (const p of c.places) {
      const b = band(p);
      if (!obj(p) || !str(p.place) || !p.place || !(p.name === null || str(p.name)) || !b) return null;
      places.push({ place: p.place, name: p.name as string | null, ...b });
    }
    if (new Set(places.map((p) => p.place)).size !== places.length) return null; // a place appears once per county and scenario
    counties.push({ county_fips: c.county_fips, scenario: c.scenario, places, unincorporated, new_plat, county, matches_county: c.matches_county });
  }
  return { run_hash, counties };
}
