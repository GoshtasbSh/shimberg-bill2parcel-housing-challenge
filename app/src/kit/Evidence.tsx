// Evidence pieces from Figma page 04: the Clause quote (section chip, source, verbatim quote, review line) and the Trace chain
// (clause -> rule -> engine -> figure). Session F1 made it (WP2), visual only; the text always comes from the page that uses them.
import { fk, type FigmaKeyed } from "./figmaKey";
import { FIGMA_ICONS } from "./figma-icons";

type ClauseProps = FigmaKeyed & { section: string; source: string; quote: string; review: string };

export function ClauseQuote({ section, source, quote, review, figmaKey }: ClauseProps): React.JSX.Element {
  const Check = FIGMA_ICONS["check-circle"];
  return (
    <figure className="clause" style={{ margin: 0 }} {...fk(figmaKey)}>
      <figcaption className="clause-head" {...fk(figmaKey, "Frame[0]")}>
        <span className="clause-sec" {...fk(figmaKey, "Frame[0]/Frame[0]")}><span {...fk(figmaKey, "Frame[0]/Frame[0]/Section[0]")}>{section}</span></span>
        <span className="clause-src" {...fk(figmaKey, "Frame[0]/Source[0]")}>{source}</span>
      </figcaption>
      <div className="clause-body" {...fk(figmaKey, "Frame[1]")}>
        <span className="clause-rule" aria-hidden="true" {...fk(figmaKey, "Frame[1]/Rectangle[0]")} />
        <blockquote className="clause-quote" {...fk(figmaKey, "Frame[1]/Quote[0]")}>{quote}</blockquote>
      </div>
      <div className="clause-foot" {...fk(figmaKey, "Frame[2]")}>
        <Check size={14} {...fk(figmaKey, "Frame[2]/Icon/check-circle[0]")} />
        <span className="clause-review" {...fk(figmaKey, "Frame[2]/Review line[0]")}>{review}</span>
      </div>
    </figure>
  );
}

/** minWidth: the Figma page-04 specimen draws its first box 4 px wider than its text needs (157 px); pages leave it unset. */
export type TraceStep = { label: string; value: string; icon: keyof typeof FIGMA_ICONS; minWidth?: number };

export function TraceChain({ steps, figmaKey, label = "Trace from clause to figure" }: FigmaKeyed & { steps: TraceStep[]; label?: string }): React.JSX.Element {
  const Chevron = FIGMA_ICONS["chevron-right"];
  return (
    <ol className="trace" aria-label={label} {...fk(figmaKey)}>
      {steps.map((s, i) => {
        const Glyph = FIGMA_ICONS[s.icon];
        return (
          <li key={i}>
            {i > 0 ? <span className="trace-join" aria-hidden="true"><i /><Chevron size={14} /></span> : null}
            <div className={`trace-step${i === steps.length - 1 ? " end" : ""}`} style={s.minWidth ? { minWidth: s.minWidth } : undefined} {...fk(figmaKey, `Step[${i}]`)}>
              <Glyph size={16} />
              <span>
                <span className="trace-lab">{s.label}</span>
                <span className="trace-val">{s.value}</span>
              </span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
