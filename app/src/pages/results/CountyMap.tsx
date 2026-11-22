// The Florida county map of the results pages: the 67 V06 county outlines (app/src/map/flMapData.ts, cb_2025 display build) drawn
// at the frame box, each county filled by its class token (--tier-1..3, --tier-excluded; the D2c signed example uses --data-*).
// Session F3 made it (WP1), restyled with tokens only. It is its own lazy chunk (the outlines are about 16 KB gz), loaded only on the
// map routes, never in the first route. It is a picture (role img): the D2b table holds every value. Map logic (breaks, gate, classes) is
// V29's app/src/map/mapspec.ts (WP1b wires it through data.ts mapClassOf); patterns, overlay and keyboard per county follow in WP2b/WP3b. Run 9 added the Georgia/Alabama context band the frames
// draw north of the border (app/src/map/flContextData.ts, Census cb_2025 state outlines, about 2 KB gz, this lazy chunk only).
import { useId, useState } from "react";
import { vocabLabel } from "../../api/vocab";
import { context } from "../../map/flContextData";
import { counties, UNIT_METRES } from "../../map/flMapData";
import type { Pattern } from "../../map/mapspec";

/** The map's own styles, carried in the SVG (one style element, tokens only) so the results pages and the /gallery specimen share
 *  them without a separate CSS chunk on the first route's preload list (round 1, A2). Page placement stays in the page CSS. */
const MAP_CSS = `.rs-map{display:block;fill:var(--map-water)}.rs-ctx{fill:var(--bg-inset);stroke:var(--map-coast);stroke-width:var(--rs-stroke);vector-effect:non-scaling-stroke}.rs-c{fill:var(--rs-fill);stroke:var(--map-border);stroke-width:var(--rs-stroke);vector-effect:non-scaling-stroke}.rs-c.tier-1{--rs-fill:var(--tier-1)}.rs-c.tier-2{--rs-fill:var(--tier-2)}.rs-c.tier-3{--rs-fill:var(--tier-3)}.rs-c.excluded{--rs-fill:var(--tier-excluded);stroke:var(--line-control);stroke-dasharray:var(--rs-dash)}.rs-c.gain-1{--rs-fill:var(--data-gain-1)}.rs-c.gain-2{--rs-fill:var(--data-gain-2)}.rs-c.gain-3{--rs-fill:var(--data-gain-3)}.rs-c.loss-1{--rs-fill:var(--data-loss-1)}.rs-c.loss-2{--rs-fill:var(--data-loss-2)}.rs-c.loss-3{--rs-fill:var(--data-loss-3)}.rs-c.zero{--rs-fill:var(--data-zero)}.rs-scale-chip{fill:var(--bg-surface)}.rs-scale-bar{fill:var(--text-secondary)}.rs-scale-t{fill:var(--text-secondary)}.rs-c.seq-1{--rs-fill:var(--data-seq-1)}.rs-c.seq-2{--rs-fill:var(--data-seq-2)}.rs-c.seq-3{--rs-fill:var(--data-seq-3)}.rs-c.seq-4{--rs-fill:var(--data-seq-4)}.rs-c.seq-5{--rs-fill:var(--data-seq-5)}.rs-c.seq-6{--rs-fill:var(--data-seq-6)}.rs-c.seq-7{--rs-fill:var(--data-seq-7)}.rs-c.none{--rs-fill:var(--bg-inset)}.rs-c.not-passed{--rs-fill:var(--bg-surface);stroke:var(--line-control);stroke-width:var(--rs-np-stroke);stroke-dasharray:var(--rs-np-dash)}`;

export type MapClass = "tier-1" | "tier-2" | "tier-3" | "excluded" | "gain-1" | "gain-2" | "gain-3" | "zero" | "loss-1" | "loss-2" | "loss-3" | "not-passed" | "none";
/** A county fill: a MapClass or, on a level Figure after the pooled gate (V29 ARCH-20), one of the seven sequential classes. */
export type MapFill = MapClass | "seq-1" | "seq-2" | "seq-3" | "seq-4" | "seq-5" | "seq-6" | "seq-7";

export type MapStyle = {
  /** County stroke width in px (the frames draw 1.2 viewBox units at their own scale, or a fixed px width). */
  stroke: number;
  /** Excluded-county dash in px. */
  dash: [number, number];
  /** Not-passed outline width and dash in px (D2c, M10). */
  notPassed?: { stroke: number; dash: [number, number] };
};

type Props = {
  width: number;
  height: number;
  classOf: (fips: string) => MapFill;
  /** ARCH-20 status patterns per county (V29 WP2b), drawn as a two-layer overlay after every county; figma mode passes none. */
  patternsOf?: (fips: string) => Pattern[];
  /** ARCH-20 keyboard map (V29 WP3b): one tab stop, a listbox with one option per county in `order` (the table order), each named by
   *  nameOf; Enter calls onSelect. Without it the map stays a picture (role img); figma mode passes none. */
  listbox?: { order: string[]; nameOf: (fips: string) => string; onSelect?: (fips: string) => void };
  /** Draw the SVG scale bar (Q6, V29 WP3b) in map units from UNIT_METRES. */
  scaleBar?: boolean;
  style: MapStyle;
  label: string;
  figmaKey?: string;
  className?: string;
};

/** The ARCH-20 pattern tiles (V29 WP2b). A copy of app/src/map/patternGeom.tsx kept here on purpose: importing it would make a shared
 *  chunk and add its entry to the first route's chunk map (+24 B gz, measured). countyMapPatterns.test.tsx pins both to one geometry. */
export const MAP_PATTERNS = { order: ["proxy", "not_passed", "no_estimate"] as Pattern[], angle: { proxy: 45, not_passed: -45, no_estimate: 0 } as Record<Pattern, number>, core: 1.5, halo: 4.5, gap: 8 };

function Tile({ id, p, u }: { id: string; p: Pattern; u: number }): React.JSX.Element {
  const s = MAP_PATTERNS.gap * u;
  const line = (stroke: string, w: number) => <line x1={0} y1={s / 2} x2={s} y2={s / 2} stroke={stroke} strokeWidth={w * u} />;
  return (
    <pattern id={id} data-pattern={p} patternUnits="userSpaceOnUse" width={s} height={s} patternTransform={`rotate(${MAP_PATTERNS.angle[p]})`}>
      {line("white", MAP_PATTERNS.halo)}
      {line("var(--mark-core)", MAP_PATTERNS.core)}
    </pattern>
  );
}

/** Visually hidden, still read (the scale description outside the listbox). */
const SR: React.CSSProperties = { position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)", whiteSpace: "nowrap" };
/** Scale bar length (statute miles, 1,609.344 m each). */
export const SCALE_MILES = 100;
/** Active-county outline, screen px: core and halo (1.5 px of halo each side), the same two layers as the patterns. */
const ACT = { core: 2, halo: 5 };
const NAV: Record<string, (i: number, n: number) => number> = {
  ArrowDown: (i, n) => Math.min(i + 1, n - 1),
  ArrowRight: (i, n) => Math.min(i + 1, n - 1),
  ArrowUp: (i) => Math.max(i - 1, 0),
  ArrowLeft: (i) => Math.max(i - 1, 0),
  Home: () => 0,
  End: (_i, n) => n - 1,
};

/** The county outlines in a 1000 x 979 viewBox, scaled to width x height (the Figma instance box). */
export default function CountyMap({ width, height, classOf, style, label, figmaKey, className, patternsOf, listbox, scaleBar }: Props): React.JSX.Element {
  const uid = useId().replace(/[^A-Za-z0-9_-]/g, "");
  // The active county is kept by fips (not by index), so a new option order (a table sort) keeps it.
  const [actFips, setActFips] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const order = listbox?.order ?? [];
  const rank = new Map(order.map((f, i) => [f, i] as const));
  const oid = (fips: string) => `rs-opt-${uid}-${fips}`;
  const actShape = actFips ? counties.find((c) => c.fips === actFips) : undefined;
  const u = 1000 / width;
  const box = listbox
    ? {
        role: "listbox",
        tabIndex: 0,
        "aria-activedescendant": actFips ? oid(actFips) : undefined,
        "aria-owns": order.map(oid).join(" "),
        onFocus: () => setActFips((a) => (a !== null && rank.has(a) ? a : (order[0] ?? null))),
        onKeyDown: (e: React.KeyboardEvent) => {
          const go = NAV[e.key];
          if (go && order.length) {
            e.preventDefault();
            setActFips((a) => order[go(a !== null && rank.has(a) ? (rank.get(a) as number) : 0, order.length)] ?? null);
          } else if (e.key === "Enter" && actFips) {
            e.preventDefault();
            setSel(actFips);
            listbox.onSelect?.(actFips);
          }
        },
      }
    : { role: "img" };
  const over = patternsOf ? counties.flatMap((c) => patternsOf(c.fips).map((p) => ({ c, p }))) : [];
  const pid = (p: Pattern) => `rs-pat-${uid}-${p}`;
  const key = (layer: string) => (figmaKey ? { "data-figma-key": `${figmaKey}/${layer}` } : {});
  return (
    <>
    <svg
      className={`rs-map${className ? ` ${className}` : ""}`}
      width={width}
      height={height}
      viewBox="0 0 1000 979"
      {...box}
      aria-label={label}
      aria-describedby={scaleBar ? `rs-scale-${uid}` : undefined}
      style={{ "--rs-stroke": `${style.stroke}px`, "--rs-dash": `${style.dash[0]}px ${style.dash[1]}px`, "--rs-np-stroke": `${style.notPassed?.stroke ?? style.stroke}px`, "--rs-np-dash": style.notPassed ? `${style.notPassed.dash[0]}px ${style.notPassed.dash[1]}px` : "none" } as React.CSSProperties}
      {...(figmaKey ? { "data-figma-key": figmaKey } : {})}
    >
      <style>{MAP_CSS}</style>
      {patternsOf ? <defs>{MAP_PATTERNS.order.map((p) => <Tile key={p} id={pid(p)} p={p} u={1000 / width} />)}</defs> : null}
      {/* The frames draw the outlines 1.73 viewBox units higher than the V06 fit (median of 64 county boxes, D2 light, measured). */}
      <g transform="translate(0 -1.73)">
        {/* Out-of-state context (Georgia, Alabama): a picture only, under the counties, no tier class, no keyboard stop. */}
        <g className="rs-ctx-band" aria-hidden="true">
          {context.map((s) => (
            <path key={s.fips} d={s.d} className="rs-ctx" data-state={s.fips} />
          ))}
        </g>
        {counties.map((c) => (
          <path
            key={c.fips}
            d={c.d}
            className={`rs-c ${classOf(c.fips)}`}
            data-fips={c.fips}
            {...(listbox && rank.has(c.fips) ? { role: "option", id: oid(c.fips), "aria-label": listbox.nameOf(c.fips), "aria-selected": sel === c.fips, "aria-posinset": (rank.get(c.fips) ?? 0) + 1, "aria-setsize": order.length } : listbox ? { role: "presentation" } : {})}
            {...key(`c${c.fips}[0]`)}
          />
        ))}
        {patternsOf ? (
          <g className="rs-ovl" aria-hidden="true" pointerEvents="none">
            {over.map(({ c, p }) => (
              <path key={`${c.fips}-${p}`} d={c.d} fill={`url(#${pid(p)})`} stroke="none" data-over={c.fips} data-pattern={p} />
            ))}
          </g>
        ) : null}
        {actShape ? (
          <g className="rs-act" aria-hidden="true" pointerEvents="none" fill="none">
            <path d={actShape.d} stroke="white" strokeWidth={ACT.halo} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
            <path d={actShape.d} stroke="var(--mark-core)" strokeWidth={ACT.core} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          </g>
        ) : null}
      </g>
      {scaleBar ? (
        // Bottom left, over the Gulf: a --bg-surface chip holds the bar and its label (text never sits on a map fill). Hidden from the
        // accessibility tree (a listbox may own options only, axe aria-required-children); the map's aria-describedby names the scale.
        <g className="rs-scale" aria-hidden="true" transform={`translate(${16 * u} ${979 - 40 * u})`}>
          <rect x={-6 * u} y={-18 * u} width={(SCALE_MILES * 1609.344) / UNIT_METRES + 12 * u} height={30 * u} rx={4 * u} className="rs-scale-chip" />
          <rect x={0} y={0} width={(SCALE_MILES * 1609.344) / UNIT_METRES} height={4 * u} className="rs-scale-bar" />
          <text x={0} y={-5 * u} fontSize={11 * u} className="rs-scale-t" aria-hidden="true">{`${SCALE_MILES} ${vocabLabel("map", "scale_unit")}`}</text>
        </g>
      ) : null}
    </svg>
    {scaleBar ? (
      <span id={`rs-scale-${uid}`} style={SR}>{`${vocabLabel("map", "scale_name")}: ${SCALE_MILES} ${vocabLabel("map", "scale_unit")}`}</span>
    ) : null}
    </>
  );
}
