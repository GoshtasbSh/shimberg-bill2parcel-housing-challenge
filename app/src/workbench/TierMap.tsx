// The W6 county map: the 67 Florida county outlines (map/flMapData.ts, V06 cb_2025 geometry) filled by each county's coverage tier from
// GET /runs/{id}/counties (tier tokens of tokens.gen.css). Session F5 made it (WP3). It is a static picture (role img), not a control:
// the county table beside it carries the same rows for keyboard and screen reader users. A county with no row draws the excluded fill.
// TierLegend (live test 2026-11-30, J6) names each fill.
import { vocabLabel } from "../api/vocab";
import { fk } from "../kit/figmaKey";
import { context, counties } from "../map/flMapData";
import type { CountyResult } from "../api/workbench";
import { NEW_COPY } from "./copy";

export const TIER_FILL: Record<CountyResult["coverage_tier"], string> = {
  tier_1: "var(--tier-1)",
  tier_2: "var(--tier-2)",
  tier_3: "var(--tier-3)",
  excluded: "var(--tier-excluded)",
  not_computed: "var(--tier-excluded)",
};

export function TierMap({ rows, figmaKey }: { rows: CountyResult[]; figmaKey?: string }): React.JSX.Element {
  const tier = new Map(rows.map((r) => [r.county_fips, r.coverage_tier]));
  return (
    <svg className="wb-tiermap" viewBox="0 0 1000 979" fill="none" role="img" aria-label={NEW_COPY.tierMap} {...fk(figmaKey)}>
      {context.map((d, i) => <path key={i} d={d} fill="var(--map-water)" stroke="var(--map-coast)" strokeWidth="1" />)}
      {counties.map((c) => {
        const t = tier.get(c.fips);
        return <path key={c.fips} d={c.d} data-fips={c.fips} data-tier={t ?? "none"} fill={t ? TIER_FILL[t] : TIER_FILL.excluded} stroke="var(--map-border)" strokeWidth="1.2" />;
      })}
    </svg>
  );
}

const LEGEND: Array<CountyResult["coverage_tier"]> = ["tier_1", "tier_2", "tier_3", "excluded"];

/** Live test 2026-11-30 (J6, BUG-32 (7)): the map's legend, one swatch per tier fill above with its vocabulary label. */
export function TierLegend(): React.JSX.Element {
  return (
    <ul className="wb-tierlegend" aria-label={NEW_COPY.tierLegend} style={{ display: "flex", flexWrap: "wrap", gap: "6px 14px", margin: 0, padding: 0, listStyle: "none", fontSize: 12, lineHeight: "16px" }}>
      {LEGEND.map((t) => (
        <li key={t} style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span aria-hidden="true" style={{ width: 18, height: 10, borderRadius: 2, background: TIER_FILL[t], border: "1px solid var(--map-border)" }} />
          {vocabLabel("coverage_tier", t)}
        </li>
      ))}
    </ul>
  );
}
