// Design-review layout values of the Florida results frames (D2 family, M2, M3, M9, M10, M16) that no Figure carries: the class each
// county is drawn in (coverage tier on the tier map, the signed example classes of the D2c/M10 passed state) and the range-bar spans the
// D2b rows draw. Session F3 made it (WP1). Every list is empty outside the Vite mode figma (each is built behind the mode check here,
// so the production chunk carries no frame FIPS list; these are frame pixels, never data; the signed map logic is V29's).
import { vocabLabel } from "../../api/vocab";
import type { Tier } from "../../kit/Marks";
import type { MapClass } from "./CountyMap";

const ON = import.meta.env.MODE === "figma";
const cap = (t: string): string => t.charAt(0).toUpperCase() + t.slice(1);
const T1 = !ON ? [] : ["12001", "12011", "12057", "12073", "12086", "12095", "12103"];
const T2 = !ON ? [] : ["12009", "12021", "12031", "12071", "12099", "12101", "12105", "12115", "12117", "12127"];
const EXCLUDED = !ON ? [] : ["12087"];

/** Coverage tier per county as every tier-map frame draws it (light and dark agree); every other county is tier 3. */
export function frameTierClass(fips: string): MapClass {
  return EXCLUDED.includes(fips) ? "excluded" : T1.includes(fips) ? "tier-1" : T2.includes(fips) ? "tier-2" : "tier-3";
}

const SIGNED: Record<string, MapClass> = !ON ? {} : {
  "12001": "gain-2",
  "12011": "gain-2",
  "12031": "gain-2",
  "12057": "gain-3",
  "12086": "gain-3",
  "12095": "gain-3",
  "12073": "zero",
  "12099": "loss-1",
  "12103": "gain-1",
  "12087": "excluded",
};

/** The D2c / M10 example state: nine counties passed and drawn in the signed ramp, the rest outlined as not passed yet. */
export function framePassedClass(fips: string): MapClass {
  return SIGNED[fips] ?? "not-passed";
}

/** The range bar every D2b and M9 row draws (fractions of the 96 px track: p10, median, p90). */
export const FRAME_RANGE = { min: 0, p10: 20, median: 43.3333, p90: 75, max: 100 } as const;

const ROW_TIER: Record<string, Tier> = !ON ? {} : { Alachua: "1", Broward: "1", Brevard: "2", Collier: "2", Monroe: "excluded" };

/** The tier chip each D2b / M9 row draws, by the row's county name (every other drawn row is tier 3). */
export function frameRowTier(name: string): Tier {
  return ROW_TIER[name] ?? "3";
}

/** Frame text that names frame values (the methods line, the D2c example seal, the ACSC exclusion): rendered only in figma mode. */
export const FRAME_TEXT = {
  methods: !ON ? "" : `Methods: ${vocabLabel("terms", "pre_registered_default")}s: option_rule max_g@<v>, demand_ceiling bebr_identity@<v>, beta_source studies@<v> (see provenance)`,
  passedSealOver: "Bill2Parcel check · example state after counties pass",
  passedSealDetail: `difference figures still: builder response ${vocabLabel("terms", "not_backtested")}`,
  illustrative: "Illustrative numbers for design review",
  illustrativeShort: "Illustrative",
  baselineShort: "Baseline: backtest not passed",
  noValueExcluded: `${vocabLabel("empty_value", "no_value")}: excluded (ACSC)`,
} as const;

/** One "Inputs used" row as a frame draws it: label, source and note (frame copy, or null where the design fixture holds the later
 *  field), and the source status. Session F3 (WP2). V28 and V30 own the real inputs table; it renders only in the Vite mode figma. */
export type FrameInput = { label: string; source: string | null; status: "found" | "estimate"; note: string | null };

/** D3, M4 and M5 frame copy that names frame values (inputs rows, the M4 step lines): empty outside the Vite mode figma. */
export const FRAME_COUNTY: { inputs: FrameInput[]; phoneInputs: FrameInput[]; topInputs: FrameInput[]; m4Engine: string; m4Input: string; backtest: boolean[] } = !ON
  ? { inputs: [], phoneInputs: [], topInputs: [], m4Engine: "", m4Input: "", backtest: [] }
  : {
      inputs: [
        { label: "Today's zoning", source: null, status: "found", note: null },
        { label: "Impact fees", source: "County impact fee schedule, per unit", status: "found", note: null },
        { label: "Parking minimums", source: "Own code, by district", status: "found", note: null },
        { label: "Rents", source: null, status: "found", note: null },
        { label: "Construction cost", source: "Census BPS value per unit, scaled", status: "estimate", note: "Scale is a design choice" },
        { label: "Builder response", source: null, status: "estimate", note: cap(vocabLabel("terms", "not_backtested")) },
      ],
      phoneInputs: [
        { label: "Zoning: own code", source: null, status: "found", note: null },
        { label: "Impact fees: county schedule", source: null, status: "found", note: null },
        { label: "Builder response: studies", source: null, status: "estimate", note: null },
      ],
      topInputs: [
        { label: "Parking minimum near transit", source: null, status: "found", note: null },
        { label: "Impact fee per unit", source: "County schedule", status: "found", note: null },
        { label: "Builder response (beta)", source: null, status: "estimate", note: null },
      ],
      m4Engine: "More parcels can carry small apartments under the bill.",
      m4Input: "Top input: parking cut near transit",
      /** The D3 backtest mini: each past year in range (the Census line inside the bar, a check) or not (the line above it, a cross). */
      backtest: [true, false, true, false, true, false],
    };
