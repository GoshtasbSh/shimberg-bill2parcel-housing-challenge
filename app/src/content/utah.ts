// The shipped copy of the Utah capacity-only page (D10 desktop, M15 phone). Session F2 made it (WP2). The stamp is the vocab.ts
// capacity_only status with the frame's own reason; every sentence about what a Utah run reports is a claim of V33's Utah data and is
// written as `__B2P_FEATURE__.ut_capacity ? <text> : null` (app/src/content/features.ts), so no build claims a Utah run before it exists.
import { vocabLabel } from "../api/vocab";

export const UTAH = {
  overline: "Utah · a second state with thinner data",
  title: "What capacity would a Utah housing bill open?",
  stamp: `${vocabLabel("source_status", "capacity_only")}: no permit model for Utah`,
  lead: __B2P_FEATURE__.ut_capacity
    ? `Utah has no statewide zoning layer, so the tool reports how many parcels the bill makes eligible and how many homes they could hold, not how many would be permitted. Utah counties carry the label "${vocabLabel("source_status", "capacity_only")}", and the coverage tiers used in Florida do not apply.`
    : null,
  stats: __B2P_FEATURE__.ut_capacity
    ? [
        { label: "Parcels newly eligible", note: "statewide, from county parcel data" },
        { label: "Homes they could hold", note: "physical capacity, not permits" },
        { label: "Counties with data", note: `the rest: ${vocabLabel("empty_value", "no_value").toLowerCase()}, data missing` },
      ]
    : null,
  why: __B2P_FEATURE__.ut_capacity
    ? { title: "Why capacity, not permits", body: "A permit estimate needs today's zoning and fees per place. Florida has them for some counties; Utah does not yet. Showing capacity keeps the method honest where data is thin." }
    : null,
  notDone: "NOT DONE",
} as const;

/** The frame's placeholder values ("about N", "about M"): drawn text, not data, so the Vite mode figma only. */
export const UTAH_FIGMA = import.meta.env.MODE === "figma" ? { values: ["about N", "about M"] } : null;
