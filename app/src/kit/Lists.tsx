// Tappable list rows with a color dot and the map legend with its hatched proxy swatch.
// Session 09; values go through the shared formatter so 0 and the vocab "no value" label always read correctly.
import { vocabGloss, vocabLabel } from "../api/vocab";
import { Icon } from "./Icons";
import { formatSigned } from "./Panel";

/** Wrapper that scopes the row styles, as the prototype's .list does. */
export function List({ children }: { children: React.ReactNode }): React.JSX.Element {
  return <div className="list">{children}</div>;
}

export interface ListRowProps {
  color: string;
  label: string;
  value: number | string | null;
  onSelect?: () => void;
}

export function ListRow({ color, label, value, onSelect }: ListRowProps): React.JSX.Element {
  const shown = typeof value === "string" ? value : formatSigned(value);
  const inner = (
    <>
      <span className="dot" style={{ background: color }} aria-hidden="true" />
      <span className="lbl">{label}</span>
      <span className="v">{shown}</span>
      <Icon name="right" size={18} />
    </>
  );
  if (!onSelect) return <div className="row">{inner}</div>;
  return (
    <button className="row" type="button" onClick={onSelect}>
      {inner}
    </button>
  );
}

export interface LegendProps {
  title: React.ReactNode;
  classes: { color: string; label: string }[];
  proxyCount?: number;
  noEstimate?: boolean;
}

export function Legend({ title, classes, proxyCount, noEstimate = false }: LegendProps): React.JSX.Element {
  return (
    <div className="legend">
      <h4>{title}</h4>
      {classes.map((c) => (
        <div className="lr" key={c.label}>
          <span className="sw2" style={{ background: c.color }} aria-hidden="true" />
          {c.label}
        </div>
      ))}
      {noEstimate && (
        <div className="lr" title={vocabGloss("empty_value", "no_value")}>
          <span className="sw2 none" aria-hidden="true" />
          {vocabLabel("empty_value", "no_value")}
        </div>
      )}
      {proxyCount !== undefined && proxyCount > 0 && (
        <div className="lr">
          <span className="sw2 hatch" aria-hidden="true" />
          {vocabLabel("badge", "proxy_zoning")} ({proxyCount} counties)
        </div>
      )}
    </div>
  );
}
