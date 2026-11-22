// The small Florida county map of the D1 Counties card: the 67 V06 county outlines (app/src/map/flMapData.ts) at 105 px wide, filled by
// coverage tier. The out-of-state context is an unpainted keyed box (no repo geometry for it; masked, TEAM NOTE). Session F2 made it (WP1). It loads lazily (its outlines are 16 KB gz,
// kept out of the first-route chunk, ARCH-18) and only where a page has tiers to show; it is a picture, the table on D2b holds the values.
import { counties } from "../../map/flMapData";

export type TierClass = "1" | "2" | "3" | "excluded";
const FILL: Record<TierClass, string> = { "1": "var(--tier-1)", "2": "var(--tier-2)", "3": "var(--tier-3)", excluded: "var(--tier-excluded)" };

type Props = { tierOf: (fips: string) => TierClass; label: string; figmaKey?: string };

/** The context box: the Figma context node's box, unpainted (no out-of-state geometry exists in the repo, so none is drawn). */
const CONTEXT = "M-72 -544H852V132H-72Z";

export default function MiniMap({ tierOf, label, figmaKey }: Props): React.JSX.Element {
  const key = (layer: string) => (figmaKey ? { "data-figma-key": `${figmaKey}/${layer}` } : {});
  return (
    <svg className="hm-map" width="105" height="102.795" viewBox="0 0 1000 979" role="img" aria-label={label} {...(figmaKey ? { "data-figma-key": figmaKey } : {})}>
      <path d={CONTEXT} className="hm-map-context" {...key("context[0]")} />
      {counties.map((c) => (
        <path key={c.fips} d={c.d} fill={FILL[tierOf(c.fips)]} className="hm-map-county" {...key(`c${c.fips}[0]`)} />
      ))}
    </svg>
  );
}
