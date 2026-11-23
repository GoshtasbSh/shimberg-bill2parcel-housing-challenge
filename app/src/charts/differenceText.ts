// The difference Figure's lines (06-DESIGN D-3.16, FI-16, FI-26): after the unconditional median and 8-in-10 range, the chance the effect
// is more than T (T rendered with the rule that set it, and its SE or "SE pending"); P(> 0) only in the drill, with the line that it follows
// from the model's assumptions; and the flip-input line of a ranking (D-3.5). Session V30 (WP3) made it; the words are TEAM LEAD REVIEW rows.
import type { FlipInput } from "../api/figure";

export const ABOVE_ZERO_LINE =
  "Above zero follows from the model's assumptions (builders never respond less to a better margin; this bill only relaxes rules), not from data.";

type Chance = {
  p_meaningful?: number | null;
  threshold?: number | null;
  /** The run's own rule behind threshold, from protocol.yaml via the Figure (lead 2026-11-16): the words follow that one value. */
  threshold_rule?: { share: number; min_homes?: number | null } | null;
  se?: number | "SE pending" | null;
  /** The chance's own RQMC standard error (D-4.7, FI-26), when the Figure carries it; Figure.se is the median's and is never used here. */
  se_p_meaningful?: number | null;
};

/** The resolution of a share from 1,024 simulated futures (D-3.9: an SE below it reads "< 1 in 1,024", never 0). */
const RESOLUTION = 1 / 1024;

/** A chance's SE in the line's own unit (lead 2026-11-23): "± 0.2 in 10" (one decimal); below 1/1024 "< 1 in 1,024"; at or above
 * 1/1024 but rounding to 0.0 "± < 0.1 in 10"; none "SE pending". */
export function seOfChance(se: number | null | undefined): string {
  if (se === null || se === undefined || !Number.isFinite(se)) return "SE pending";
  if (se < RESOLUTION) return "< 1 in 1,024";
  const tenth = Math.round(se * 100) / 10;
  return tenth === 0 ? "± < 0.1 in 10" : `± ${tenth.toFixed(1)} in 10`;
}

/** X in 10 from a share: a small positive share reads "under 1", a share just below 1 reads "over 9", never 0 or 10 by rounding. */
function tenths(p: number): string {
  const r = Math.round(p * 10);
  if (r === 0 && p > 0) return "under 1";
  if (r === 10 && p < 1) return "over 9";
  return String(r);
}

const about = (n: number) => Math.round(n).toLocaleString("en-US");

const percent = (share: number) => `${Number((share * 100).toFixed(2)).toLocaleString("en-US")}%`;

/** "Chance it adds more than about T homes (T: <share>% of today's five-year total[, at least <min> homes]): X in 10 (<SE>)", or
 * null when the Figure has no p_meaningful, threshold or rule share. The share and the county minimum come from the Figure (protocol.yaml),
 * never a copy. The Figure's se is the median's; the chance's own SE is se_p_meaningful (FI-26, seOfChance), else "SE pending". */
export function chanceLine(f: Chance, scope: "state" | "county"): string | null {
  const r = f.threshold_rule;
  if (f.p_meaningful == null || f.threshold == null || !r) return null;
  const floor = scope === "county" && r.min_homes != null ? `, at least ${r.min_homes.toLocaleString("en-US")} homes` : "";
  const rule = `${percent(r.share)} of today's five-year total${floor}`;
  return `Chance it adds more than about ${about(f.threshold)} homes (T: ${rule}): ${tenths(f.p_meaningful)} in 10 (${seOfChance(f.se_p_meaningful)}).`;
}

/** The drill line: P(> 0) with its own SE (se_p_gt0, seOfChance) and its assumption line; null without p_gt0. */
export function drillLine(f: { p_gt0?: number | null; se_p_gt0?: number | null }): string | null {
  if (f.p_gt0 === null || f.p_gt0 === undefined) return null;
  return `Chance it is above zero: ${tenths(f.p_gt0)} in 10 (${seOfChance(f.se_p_gt0)}). ${ABOVE_ZERO_LINE}`;
}

/** The flip-input line of a ranking Figure; null without one. */
export function flipLine(fi: FlipInput | null | undefined): string | null {
  if (!fi) return null;
  return `The order of these two changes if ${fi.key} reaches ${fi.flip_value.toLocaleString("en-US")}, a value ${fi.inside_cited_range ? "inside" : "outside"} its cited range.`;
}
