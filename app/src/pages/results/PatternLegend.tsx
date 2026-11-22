// The status pattern legend of the results map (ARCH-20, V29 WP2b): one swatch per pattern on the map, drawn with the same two-layer
// line pair as the map overlay (white halo under --mark-core, app/src/map/patternGeom.tsx), with the pattern's words. Real-data mode
// only: the figma frames draw no pattern legend. Session V29 made it, on the Session F3 results pages.
import type { Pattern } from "../../map/mapspec";
import { patternWord } from "../../map/mapspec";
import { LinePair, PATTERN_ANGLE } from "../../map/patternGeom";

const SW = 14;

export function PatternLegend({ present }: { present: Pattern[] }): React.JSX.Element | null {
  if (present.length === 0) return null;
  return (
    <ul className="rs-pat-legend t-label-caption">
      {present.map((p) => (
        <li key={p}>
          <svg width={SW} height={SW} viewBox={`0 0 ${SW} ${SW}`} aria-hidden="true" focusable="false">
            <g transform={`rotate(${PATTERN_ANGLE[p]} ${SW / 2} ${SW / 2})`}>
              <LinePair size={SW} u={1} />
            </g>
          </svg>
          <span>{patternWord(p)}</span>
        </li>
      ))}
    </ul>
  );
}
