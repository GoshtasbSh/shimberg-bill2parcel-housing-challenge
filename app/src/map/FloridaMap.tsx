// Inline SVG map of the 67 Florida counties: five teal ramp classes, a "no estimate" fill, proxy hatch, callouts, selection, scale bar and north arrow.
// Session 09; all values arrive as props and every county is a focusable button with a title.
import { useId } from "react";
import { context, counties } from "./flMapData";

export type MapClass = 0 | 1 | 2 | 3 | 4 | "none";
export interface Callout { fips: string; label: string; value: number; dx: number; dy: number }
export interface FloridaMapProps {
  values: Record<string, number | null>;
  proxy: Set<string>;
  callouts?: Callout[];
  selected?: string;
  onSelect?: (fips: string) => void;
  classes?: number[];
}

const DEFAULT_CLASSES = [50, 250, 1000, 5000];
const RAMP = ["var(--ramp-2)", "var(--ramp-3)", "var(--ramp-4)", "var(--ramp-5)", "var(--ramp-6)"];
const NO_ESTIMATE = "var(--line)";
// Approximate drawing scale: the state spans about 949 units for roughly 450 miles.
const UNITS_PER_MILE = 2.1;
const SCALE_MILES = [0, 50, 100, 200];

export function classOf(value: number | null, classes: number[]): MapClass {
  if (value == null || Number.isNaN(value)) return "none";
  const i = classes.findIndex((edge) => value < edge);
  return (i === -1 ? classes.length : i) as MapClass;
}

function fmt(n: number): string {
  return n.toLocaleString("en-US");
}

function ScaleBar(): React.JSX.Element {
  const total = SCALE_MILES[SCALE_MILES.length - 1] * UNITS_PER_MILE;
  return (
    <g data-testid="scale-bar" transform="translate(40 930)" fill="var(--text-2)" fontSize="22" fontWeight="600">
      <path d={`M0 -8 V8 H${total} V-8`} fill="none" stroke="var(--text-2)" strokeWidth="2" />
      {SCALE_MILES.map((m) => (
        <g key={m}>
          <line x1={m * UNITS_PER_MILE} x2={m * UNITS_PER_MILE} y1={-8} y2={8} stroke="var(--text-2)" strokeWidth="2" />
          <text x={m * UNITS_PER_MILE} y={-16} textAnchor="middle">{m}</text>
        </g>
      ))}
      <text x={total + 12} y={8}>miles</text>
    </g>
  );
}

function NorthArrow(): React.JSX.Element {
  return (
    <g data-testid="north-arrow" transform="translate(70 820)" fill="var(--text-2)" fontSize="24" fontWeight="700" textAnchor="middle">
      <path d="M0 -34 L14 8 L0 0 L-14 8 Z" fill="var(--text-2)" />
      <text y="38">N</text>
    </g>
  );
}

export function FloridaMap({ values, proxy, callouts = [], selected, onSelect, classes = DEFAULT_CLASSES }: FloridaMapProps): React.JSX.Element {
  const hatchId = `hatch-${useId().replace(/:/g, "")}`;
  const select = (fips: string) => onSelect?.(fips);
  return (
    <svg className="flmap" viewBox="0 0 1000 979" role="group" aria-label="Florida counties, extra homes under the selected scenario">
      <defs>
        <pattern id={hatchId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--proxy)" strokeWidth="1.2" />
        </pattern>
      </defs>
      {context.map((d, i) => (
        <path key={i} d={d} fill="var(--surface-2)" stroke="var(--line-2)" strokeWidth="1" />
      ))}
      {counties.map((c) => {
        const v = values[c.fips] ?? null;
        const k = classOf(v, classes);
        const isSel = selected === c.fips;
        return (
          <path
            key={c.fips}
            d={c.d}
            data-fips={c.fips}
            fill={k === "none" ? NO_ESTIMATE : RAMP[k]}
            stroke={isSel ? "var(--text)" : "var(--surface)"}
            strokeWidth={isSel ? 3 : 1.2}
            role="button"
            tabIndex={0}
            aria-pressed={isSel}
            onClick={() => select(c.fips)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                select(c.fips);
              }
            }}
            style={{ cursor: onSelect ? "pointer" : undefined }}
          >
            <title>{`${c.name}: ${v == null ? "no estimate" : `+${fmt(v)}`}`}</title>
          </path>
        );
      })}
      {counties.filter((c) => proxy.has(c.fips)).map((c) => (
        <path key={c.fips} d={c.d} data-hatch={c.fips} fill={`url(#${hatchId})`} stroke="none" pointerEvents="none" opacity=".55" />
      ))}
      {callouts.map((k) => {
        const c = counties.find((x) => x.fips === k.fips);
        if (!c) return null;
        const x = c.cx + k.dx;
        const y = c.cy + k.dy;
        return (
          <g key={k.fips} pointerEvents="none">
            <line data-callout={k.fips} x1={c.cx} y1={c.cy} x2={x} y2={y} stroke="var(--text-2)" strokeWidth="1" />
            <circle cx={c.cx} cy={c.cy} r="5" fill="var(--surface)" stroke="var(--text)" strokeWidth="2" />
            <g data-callout-pill={k.fips} transform={`translate(${x},${y})`}>
              <rect x="-4" y="-30" rx="8" width={k.label.length * 7 + 60} height="42" fill="var(--surface)" stroke="var(--line)" />
              <text x="6" y="-13" fontSize="12" fontWeight="600" fill="var(--text)">{k.label}</text>
              <text x="6" y="5" fontSize="14" fontWeight="700" fill="var(--accent-dark)">{`+${fmt(k.value)}`}</text>
            </g>
          </g>
        );
      })}
      <ScaleBar />
      <NorthArrow />
    </svg>
  );
}
