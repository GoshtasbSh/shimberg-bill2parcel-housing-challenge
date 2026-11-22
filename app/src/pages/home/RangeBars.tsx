// The horizontal bars of the D1 Rules and Benchmarks cards: one bar per row at its median length, with the 8-in-10 range (p10 to p90)
// drawn over it. Session F2 made it (WP1) for the build condition at final-approval.md:105: the Figma frame draws the bars without the
// range, so the bar regions carry a masks.json entry, and the range always comes from the row's own numbers (tested by planting).

export type BarRow = { label: string; median: number; p10: number | null; p90: number | null; bill?: boolean };

type Props = {
  rows: BarRow[];
  /** px per unit of the rows' numbers. */
  scale: number;
  /** Accessible name of the list. */
  label: string;
  /** Row frame key prefix ("<card>/visual[0]"); rows are Frame[i], the label is its own layer, the bar is Rectangle[0]. */
  figmaKey?: string;
  /** The label layer names when they differ from the shown text (figma mode keys). */
  labelKeys?: Array<string | undefined>;
  /** Drawing room for bars and ranges right of the label column (px); a range running past it is drawn open-ended. */
  track?: number;
};

/** Where a range is drawn (px from the row start): clamped to the track, open on the side it was cut. */
export function rangeBox(p10: number, p90: number, scale: number, track: number): { left: number; width: number; openRight: boolean } {
  const a = Math.max(0, Math.min(p10, p90) * scale);
  const b = Math.max(p10, p90) * scale;
  const right = Math.min(b, track);
  const left = Math.min(a, track);
  return { left: LABEL + left, width: Math.max(1, right - left), openRight: b > track };
}

const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
/** The label column plus its gap (140 + 8 px, as drawn). */
const LABEL = 148;

export function RangeBars({ rows, scale, label, figmaKey, labelKeys, track = 210 }: Props): React.JSX.Element {
  return (
    <ul className="hm-bars" aria-label={label}>
      {rows.map((r, i) => {
        const row = figmaKey ? `${figmaKey}/Frame[${i}]` : undefined;
        const lk = labelKeys?.[i] ?? (row ? `${row}/${r.label}[0]` : undefined);
        const ranged = r.p10 !== null && r.p90 !== null;
        return (
          <li key={`${r.label}-${i}`} className="hm-bar-row" {...(row ? { "data-figma-key": row } : {})}>
            <span className="hm-bar-label" {...(lk ? { "data-figma-key": lk } : {})}>{r.label}</span>
            <span className={`hm-bar${r.bill ? " bill" : ""}`} style={{ width: Math.max(0, r.median * scale) }} {...(row ? { "data-figma-key": `${row}/Rectangle[0]` } : {})} />
            {ranged ? <Range box={rangeBox(r.p10 as number, r.p90 as number, scale, track)} /> : null}
            <span className="sr-only">{ranged ? `median ${fmt(r.median)}, 8 in 10 between ${fmt(r.p10 as number)} and ${fmt(r.p90 as number)}` : `median ${fmt(r.median)}`}</span>
          </li>
        );
      })}
    </ul>
  );
}

function Range({ box }: { box: ReturnType<typeof rangeBox> }): React.JSX.Element {
  return <span className={`hm-range${box.openRight ? " open" : ""}`} data-range="" aria-hidden="true" style={{ left: box.left, width: box.width }} />;
}
