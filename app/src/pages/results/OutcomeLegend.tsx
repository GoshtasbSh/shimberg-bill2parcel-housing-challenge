// The real-data outcome legend of the results map (ARCH-20, V29 gap fix agreed with the lead 2026-11-16): once the pooled gate opens,
// one swatch per outcome class the map draws, in ramp order, with its per-1,000 range from the run's shared break set and the about-zero
// class; the title is the map's legend title. Before the gate it renders nothing (the tier legend stays). Session V29 made it on the
// Session F3 results pages; words come from vocab group map.
import { legendTitle } from "../../map/mapspec";
import { legendClasses, type MapGate, type Row } from "./data";

export function OutcomeLegend({ rows, gate }: { rows: Row[]; gate: MapGate }): React.JSX.Element | null {
  const items = legendClasses(rows, gate);
  if (items.length === 0) return null;
  return (
    <div className="rs-ol t-label-caption">
      <p className="rs-ol-t">{legendTitle(gate.scope)}</p>
      <ul>
        {items.map((i) => (
          <li key={i.cls}>
            <i className={`rs-ol-sw ${i.cls}`} aria-hidden="true" />
            <span>{i.range}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
