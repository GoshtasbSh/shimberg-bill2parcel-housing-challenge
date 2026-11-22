// Design-review layout values of the D1 and M1 frames that the V09 Figure does not carry yet: the coverage tier the Counties card map
// draws per county, the Rules and Benchmarks bar lengths (px) and the futures-strip columns. Session F2 made it (WP1). Pages read it only
// behind the Vite mode figma check, so every other build drops it (these are frame pixels, never data; the ranges come from the Figure).
import type { FuturesColumn } from "../../kit/FuturesStrip";
import type { TierClass } from "./MiniMap";

const T1 = ["12001", "12011", "12057", "12073", "12086", "12095", "12103"];
const T2 = ["12009", "12021", "12031", "12071", "12099", "12101", "12105", "12115", "12117", "12127"];

/** Tier per county as the frame draws it (light and dark agree); every other county is tier 3. */
export function frameTier(fips: string): TierClass {
  return T1.includes(fips) ? "1" : T2.includes(fips) ? "2" : "3";
}

/** Bar lengths in px as drawn (Rules rows, then Benchmarks rows; the third benchmark row is the bill). */
export const FRAME_BARS = { rules: [186, 136.4, 74.4, 37.2], benchmarks: [161.2, 142.6, 124, 93] };

/** The strip columns every frame draws (the page-04 specimen layout). */
export const FRAME_COLUMNS: FuturesColumn[] = [{ n: 1, below: true }, { n: 1, below: true }, { n: 2 }, { n: 3 }, { n: 4 }, { n: 3 }, { n: 3 }, { n: 2 }, { n: 1 }];
