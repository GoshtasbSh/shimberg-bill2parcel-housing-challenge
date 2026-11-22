// DifferenceFigure: the "What the bill changes here" card of the county page (D3 desktop, M5 phone): the overline, the face stamp,
// the sentence around the Figure's median and 8-in-10 range, the futures strip and the "why this number" control. Session F3 made it
// (WP2) once, for every frame that draws it. Visual only: each value arrives as a prop typed from the V09 Figure (app/src/api/figure.ts).
// logic: V30 (which Figure, which stamp, the strip draws and the trace behind "why this number" are V30's; nothing is computed here).
import type { CountyFigure } from "../api/figure";
import { FuturesStrip, type FuturesColumn } from "../kit/FuturesStrip";
import { IconTrace } from "../kit/figma-icons/trace";
import { SourceMarker } from "../kit/Marks";
import { Stamp, type StampKind } from "../kit/Stamp";
import "./difference-figure.css";

export type FigureText = { value: string; key?: string };

export type DifferenceFigureProps = {
  /** The county difference Figure (V09 fields only; logic: V30). The card shows no number when the median is null. */
  figure: Pick<CountyFigure, "median" | "p10" | "p90" | "stamp" | "county_fips">;
  overline: FigureText;
  stamp: { kind: StampKind; label: string } | null;
  /** The sentence around the Figure numbers (formatted by the page from the Figure, or the frame text in the Vite mode figma). */
  sentence: FigureText | null;
  /** V30 (WP3, D-3.16): the chance line after the sentence (P(effect > T) with T, its rule and SE), from differenceText.chanceLine. */
  chance?: string | null;
  /** The source marker number after the sentence (desktop only). */
  marker?: number;
  /** The futures strip as drawn (the Vite mode figma only until V30 supplies the draws). */
  strip?: { columns: FuturesColumn[]; zeroLabel?: string; bracketLabel: string; thresholdLabel: string; scale?: number } | null;
  /** The "why this number" control: desktop shows the open state ("Showing: ..."), phone opens the why view. */
  why: { label: string; expanded: boolean; onToggle: () => void; controls?: string; ariaLabel?: string };
  layout: "desk" | "phone";
  /** The frame key of the card (its layers are keyed under it). */
  figmaKey?: string;
  headingId?: string;
};

const fk = (k: string | undefined, layer?: string) => (k ? { "data-figma-key": layer ? `${k}/${layer}` : k } : {});

export function DifferenceFigure({ figure, overline, stamp, sentence, chance, marker, strip, why, layout, figmaKey, headingId }: DifferenceFigureProps): React.JSX.Element {
  const desk = layout === "desk";
  const whyBox = desk ? "Frame[1]" : "Frame[0]";
  const showSentence = sentence !== null && (figure.median !== null || figmaKey !== undefined);
  return (
    <section className={`df df-${layout}`} aria-labelledby={headingId} data-fips={figure.county_fips} {...fk(figmaKey)}>
      <h2 id={headingId} className="t-label-overline df-over" {...fk(overline.key)}>{overline.value}</h2>
      {stamp ? <Stamp kind={stamp.kind} figmaKey={figmaKey ? `${figmaKey}/Stamp[0]` : undefined}>{stamp.label}</Stamp> : null}
      {showSentence && sentence ? (
        desk ? (
          <div className="df-ans" {...fk(figmaKey, "Frame[0]")}>
            <p className="t-heading-h3 df-text" {...fk(sentence.key)}>{sentence.value}</p>
            {marker !== undefined ? <SourceMarker n={marker} figmaKey={figmaKey ? `${figmaKey}/Frame[0]/Source marker[0]` : undefined} /> : null}
          </div>
        ) : (
          <p className="t-heading-h3 df-text" {...fk(sentence.key)}>{sentence.value}</p>
        )
      ) : null}
      {chance ? <p className="t-body-small df-chance">{chance}</p> : null}
      {strip ? (
        <FuturesStrip figmaBoxes scale={strip.scale} figmaKey={figmaKey ? `${figmaKey}/Futures strip (20 dots)[0]` : undefined} columns={strip.columns} zeroLabel={strip.zeroLabel} bracketLabel={strip.bracketLabel} thresholdLabel={strip.thresholdLabel} />
      ) : null}
      <button type="button" className={`df-why ${desk ? "df-chip" : "df-link"}`} aria-expanded={why.expanded} aria-controls={why.controls} aria-label={why.ariaLabel} onClick={why.onToggle} {...fk(figmaKey, whyBox)}>
        <IconTrace size={14} {...fk(figmaKey, `${whyBox}/Icon/trace[0]`)} />
        <span {...fk(figmaKey, `${whyBox}/${why.label}[0]`)}>{why.label}</span>
      </button>
    </section>
  );
}
