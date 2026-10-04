// Illustrative fixture data for the gallery: county values, list rows, rail sections, chart series and the scoped light and dark token blocks.
// Session 09; every number here is made up for design review and is labeled illustrative wherever it is shown.
import { counties } from "../map/flMapData";
import type { Callout } from "../map/FloridaMap";
import type { RailSection, Manifest } from "../kit/Rail";
import type { NavItem } from "../kit/Sheet";

const NAMED: Record<string, number | null> = {
  "12086": 5900, "12057": 3400, "12095": 3100, "12011": 2900, "12099": 2600, "12031": 2400,
  "12071": 2200, "12103": 1900, "12105": 1700, "12101": 1300, "12001": 420, "12073": 380, "12087": null,
};

/** Every county gets a small deterministic value unless it is named above. */
export const COUNTY_VALUES: Record<string, number | null> = Object.fromEntries(
  counties.map((c, i) => [c.fips, c.fips in NAMED ? NAMED[c.fips] : 8 + ((i * 37) % 180)]),
);

const NON_PROXY = new Set(["12086", "12011", "12095", "12057", "12103", "12073", "12001"]);
export const PROXY = new Set(counties.map((c) => c.fips).filter((f) => !NON_PROXY.has(f)));

export const CALLOUTS: Callout[] = [
  { fips: "12086", label: "Miami-Dade", value: 5900, dx: -150, dy: 70 },
  { fips: "12057", label: "Hillsborough", value: 3400, dx: -170, dy: 40 },
];

export const LEGEND_CLASSES = [
  { color: "var(--ramp-6)", label: "5,000 or more" },
  { color: "var(--ramp-5)", label: "1,000 \u2013 5,000" },
  { color: "var(--ramp-4)", label: "250 \u2013 1,000" },
  { color: "var(--ramp-3)", label: "50 \u2013 250" },
  { color: "var(--ramp-2)", label: "Fewer than 50" },
];

export const PLAIN_SENTENCE = "Letting apartments be built by right on commercial, industrial, and mixed-use land, plus county, school district, and large religious parcels, with 40 percent of units kept affordable for 30 years, could lead to about 31,000 more homes across Florida over 5 years compared with current rules.";

export const TOP_COUNTIES = [
  { fips: "12086", name: "Miami-Dade", color: "var(--ramp-6)", value: 5900 },
  { fips: "12057", name: "Hillsborough", color: "var(--ramp-5)", value: 3400 },
  { fips: "12095", name: "Orange", color: "var(--ramp-5)", value: 3100 },
  { fips: "12011", name: "Broward", color: "var(--ramp-5)", value: 2900 },
  { fips: "12031", name: "Duval", color: "var(--ramp-5)", value: 2400 },
];

export const TABLE_ROWS = [
  { name: "Miami-Dade", value: 5900, p10: 2400, p90: 9800, parcels: 184000, zoning: "connected" },
  { name: "Palm Beach", value: 2600, p10: 900, p90: 4600, parcels: 88000, zoning: "partial" },
  { name: "Alachua", value: 420, p10: 120, p90: 800, parcels: 12000, zoning: "connected" },
  { name: "Monroe", value: null, p10: 0, p90: 0, parcels: 0, zoning: "proposed" },
] as const;

export const RAIL_SECTIONS: RailSection[] = [
  { id: "overview", label: "Overview", icon: "grid" },
  { id: "bill", label: "Bill", icon: "doc", value: "er" },
  { id: "rules", label: "Rules", icon: "rules", value: "v1.2.0" },
  { id: "data", label: "Data", icon: "data", value: "11" },
  { id: "runs", label: "Runs", icon: "run", value: "3" },
  { id: "map", label: "Map", icon: "map" },
  { id: "compare", label: "Compare", icon: "compare" },
  { id: "evidence", label: "Evidence", icon: "chart" },
  { id: "export", label: "Export", icon: "export" },
];

export const MANIFEST: Manifest = { engine: "engine v0.3.1", rules: "rules a3f9c1e", data: "data 2026-09-29", run: "run 0418", seed: "seed 42" };

export const NAV_ITEMS: NavItem[] = [
  { id: "map", label: "Map", icon: "map" },
  { id: "compare", label: "Compare", icon: "compare" },
  { id: "evidence", label: "Evidence", icon: "chart" },
  { id: "more", label: "More", icon: "more" },
];

export const RUNS = [
  { id: "run 0418", status: "proposed", value: 31000, range: "14,000 to 58,000" },
  { id: "run 0417", status: "published", value: 29200, range: "13,000 to 52,000" },
  { id: "run 0409", status: "pending", value: 25100, range: "12,000 to 43,000" },
] as const;

export const YEARS = [2026, 2027, 2028, 2029, 2030];
export const BUILD_OUT = { years: YEARS, median: [2000, 7000, 14000, 22000, 31000], p10: [800, 3000, 6500, 10000, 14000], p90: [3500, 12000, 24000, 38000, 58000] };
export const DOTS = [
  { label: "Miami-Dade", median: 5900, p10: 2400, p90: 9800 },
  { label: "Hillsborough", median: 3400, p10: 1500, p90: 5600 },
  { label: "Orange", median: 3100, p10: 1300, p90: 5200 },
];
export const STAGES = [
  { label: "Parcels in scope", value: 9_800_000 },
  { label: "Zoning eligible", value: 1_200_000 },
  { label: "Feasible to build", value: 210_000 },
  { label: "Built in 5 years", value: 31_000 },
];
export const TORNADO = [
  { label: "Take-up rate", low: 14000, high: 52000, base: 31000 },
  { label: "Construction cost", low: 22000, high: 38000, base: 31000 },
  { label: "Lot size filter", low: 27000, high: 34000, base: 31000 },
];

const DARK = "--bg:#0F1A1E;--water:#15262C;--surface:#172529;--surface-2:#1C2D32;--text:#EAF2F3;--text-2:#A7B8BD;--text-3:#7A8C92;--line:#243B41;--line-2:#2F4A51;--accent:#3FB39A;--accent-dark:#7FD3BF;--accent-soft:#1D3A36;--accent-text:#0F1A1E;--ramp-1:#1C3330;--ramp-2:#1F4A42;--ramp-3:#256657;--ramp-4:#2E8F7A;--ramp-5:#5AB29E;--ramp-6:#9FE0CE;--proxy:#5F7B84;--warn:#E3A33B;--warn-soft:#3A2D14;--bad:#E07070;--bad-soft:#3C1E1E;--good:#5CC48E;--shadow:0 1px 2px rgba(0,0,0,.4),0 8px 24px rgba(0,0,0,.35);color-scheme:dark;";
const LIGHT = "--bg:#F3F7F8;--water:#D6E6EC;--surface:rgb(255 255 255);--surface-2:#F7FAFB;--text:#18272D;--text-2:#5B6B70;--text-3:#8A9AA0;--line:#E1E8EA;--line-2:#CBD6DA;--accent:#00796B;--accent-dark:#0F5A4A;--accent-soft:#E3F1EE;--accent-text:rgb(255 255 255);--ramp-1:#E3F1EE;--ramp-2:#BFE3DA;--ramp-3:#8FCDBE;--ramp-4:#5AB29E;--ramp-5:#2E8F7A;--ramp-6:#0F5A4A;--proxy:#9CB6BE;--warn:#B9770E;--warn-soft:#FBF1DF;--bad:#B23A3A;--bad-soft:#FBE7E7;--good:#1E7A4E;--shadow:0 1px 2px rgba(24,39,45,.06),0 8px 24px rgba(24,39,45,.08);color-scheme:light;";

/** Subtree token scopes so one page can show both themes side by side, whatever the page theme is. */
export const SCOPED_THEME_CSS = `[data-demo-theme="dark"]{${DARK}}[data-demo-theme="light"]{${LIGHT}}[data-demo-theme]{background:var(--bg);color:var(--text)}`;
