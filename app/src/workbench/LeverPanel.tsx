// The W6 lever panel (F6, 06-DESIGN D-3.2, D-4.5, ARCH-21): one card per lever with its exact levels. The control is a native range input
// over the level index (keyboard, pointer, aria-valuetext in the lever's unit) plus a number field that snaps to the nearest exact level
// (SC 2.5.7; it shows over the value chip while focused). Bars are the scenario's state median at each saved point, every lever on one
// scale; the track, dots and thumb are drawn layers under the input, keyed to the Figma nodes. Session V27 made it; it computes no number.
import { useEffect, useId, useState } from "react";
import { fk } from "../kit/figmaKey";
import { nearestIndex } from "../kit/GridSlider";
import { formatLevel } from "./levers";

export type LeverCardData = {
  id: string;
  label: string;
  unit: string;
  levels: number[];
  /** The level index shown. */
  index: number;
  /** Bar heights in px, one per level (0: no saved point yet). */
  bars: number[];
  /** The bar medians as the engine sent them, for the bars' text alternative (null: not made yet). */
  medians: Array<number | null>;
  note: string;
  /** Why the lever moves nothing on this run (every saved point is the run's own median), or null. */
  why?: string | null;
};

/** A bar's level label: a multiplier with 2 decimals, any other level as it is. */
const barLabel = (unit: string, v: number): string => (unit.startsWith("x ") || unit === "x" ? v.toFixed(2) : String(v));
const GAP = 5.2; // px between bars (the frame's Bars row)

/** The centre of item i of n spread over the track with GAP between equal items (the bars, dots and thumb share it). */
const centre = (i: number, n: number): string => `calc((100% - ${(n - 1) * GAP}px) / ${n} * ${i + 0.5} + ${i * GAP}px)`;

export function LeverCard({ lever, busy, onMove, k }: { lever: LeverCardData; busy: boolean; onMove: (index: number) => void; k: (path: string) => string | undefined }): React.JSX.Element {
  const id = useId();
  const n = lever.levels.length;
  const i = Math.min(Math.max(0, lever.index), n - 1);
  const value = formatLevel(lever.unit, lever.levels[i]);
  const [draft, setDraft] = useState(String(lever.levels[i]));
  useEffect(() => setDraft(String(lever.levels[i])), [lever.levels, i]);
  const commit = () => {
    const v = draft.trim() === "" ? NaN : Number(draft);
    if (!Number.isFinite(v)) return setDraft(String(lever.levels[i]));
    const j = nearestIndex(lever.levels, v);
    setDraft(String(lever.levels[j]));
    if (j !== i) onMove(j);
  };
  const K = `Lever: ${lever.label}[0]`;
  const said = lever.levels.map((v, j) => `${barLabel(lever.unit, v)}: ${lever.medians[j] === null ? "not made yet" : Math.round(lever.medians[j] as number).toLocaleString("en-US")}`).join("; ");
  return (
    <section className="wb-card wb-lever" aria-labelledby={`${id}-l`} aria-busy={busy} data-live-busy={busy ? "" : undefined} {...fk(k(K))}>
      <div className="wb-lever-head" {...fk(k(`${K}/Frame[0]`))}>
        <label id={`${id}-l`} htmlFor={`${id}-r`} className="wb-lever-label" {...fk(k(`${K}/Frame[0]/${lever.label}[0]`))}>{lever.label}</label>
        <span className="wb-lever-fill" aria-hidden="true" {...fk(k(`${K}/Frame[0]/Frame[0]`))} />
        <span className="wb-lever-chip" {...fk(k(`${K}/Frame[0]/Frame[1]`))}>
          <output htmlFor={`${id}-r`} {...fk(k(`${K}/Frame[0]/Frame[1]/${value}[0]`))}>{value}</output>
          <input
            className="wb-lever-num"
            type="number"
            aria-label={`${lever.label}, exact value`}
            min={lever.levels[0]}
            max={lever.levels[n - 1]}
            step="any"
            value={draft}
            onChange={(e) => setDraft(e.currentTarget.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === "Enter") commit();
            }}
          />
        </span>
      </div>
      <div className="wb-lever-bars" role="img" aria-label={`Median change at each exact point: ${said}`} {...fk(k(`${K}/Frame[1]`))}>
        {lever.levels.map((v, j) => {
          const t = barLabel(lever.unit, v);
          return (
            <span key={v} className="wb-lever-bar" data-on={j === i ? "" : undefined} {...fk(k(`${K}/Frame[1]/Frame[${j}]`))}>
              <span className="wb-lever-rect" style={{ height: lever.bars[j] }} {...fk(k(`${K}/Frame[1]/Frame[${j}]/Rectangle[0]`))} />
              <span className="wb-lever-lvl" {...fk(k(`${K}/Frame[1]/Frame[${j}]/${t}[0]`))}>{t}</span>
            </span>
          );
        })}
      </div>
      <div className="wb-lever-track" {...fk(k(`${K}/Frame[2]`))}>
        <input
          id={`${id}-r`}
          className="wb-lever-range"
          type="range"
          min={0}
          max={n - 1}
          step={1}
          value={i}
          aria-valuetext={`${value} (${lever.unit})`}
          style={{ ["--wb-lever-thumb" as string]: `calc((310px - ${(n - 1) * GAP}px) / ${n})` }}
          onChange={(e) => onMove(Number(e.currentTarget.value))}
        />
        <span className="wb-lever-line" aria-hidden="true" {...fk(k(`${K}/Frame[2]/Rectangle[0]`))} />
        {lever.levels.map((v, j) => (
          <span key={v} className="wb-lever-dot" aria-hidden="true" style={{ left: centre(j, n) }} {...fk(k(`${K}/Frame[2]/Ellipse[${j}]`))} />
        ))}
        <span className="wb-lever-thumb" aria-hidden="true" style={{ left: centre(i, n) }} {...fk(k(`${K}/Frame[2]/Ellipse[${n}]`))}>
          <svg width="17.5" height="17.5" viewBox="0 0 17.5 17.5" aria-hidden="true"><circle cx="8.75" cy="8.75" r="7.4375" /></svg>
        </span>
      </div>
      <p className="wb-lever-note" {...fk(k(`${K}/${lever.note}[0]`))}>{lever.note}</p>
      {lever.why ? <p className="wb-lever-why" role="note">{lever.why}</p> : null}
    </section>
  );
}

export function LeverPanel({ levers, busy, onMove, k }: { levers: LeverCardData[]; busy: boolean; onMove: (lever: string, index: number) => void; k: (path: string) => string | undefined }): React.JSX.Element | null {
  if (!levers.length) return null;
  return (
    <div className="wb-levers" {...fk(k(""))}>
      {levers.map((l) => (
        <LeverCard key={l.id} lever={l} busy={busy} onMove={(j) => onMove(l.id, j)} k={(p) => k(`/${p}`)} />
      ))}
    </div>
  );
}
