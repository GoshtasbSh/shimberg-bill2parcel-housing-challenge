// Session F4 WP2. Rules design specimen. Copy with run values comes from the F1 fixture.
import { vocabLabel } from "../../api/vocab";
import { IconArrowRight } from "../../kit/figma-icons/arrow-right";
import { IconCheckCircle } from "../../kit/figma-icons/check-circle";
import { IconFilter } from "../../kit/figma-icons/filter";
import { IconSparkles } from "../../kit/figma-icons/sparkles";
import { linkTo } from "../home/links";
import { frameKeys, useLinkParams } from "../public/chrome";
import { CompareProvenance } from "./CompareChrome";

type Frame = ReturnType<typeof frameKeys>;
const BODY = "Body[0]";
const INTRO = `${BODY}/Frame[0]`;
const PANEL = `${BODY}/Frame[3]`;
const BILL = `${PANEL}/Bill text[0]`;
const RULES = `${PANEL}/Rules[0]`;

function Copy({ frame, parent, text, className }: { frame: Frame; parent: string; text: string; className?: string }): React.JSX.Element {
  return <span className={className} data-figma-key={frame.k(`${parent}/${text}[0]`)}>{text}</span>;
}

const STAT_LABELS = ["rules approved by a person", "edited by the reviewer", "restrict building", "clauses with no rule"];
const IDENTIFIERS = ["density_max_du_ac", "height_max_stories", "parking_cut_pct"];
const HEADLINES = ["Highest density allowed anywhere in the city", null, null];
// The D5 frame names the node "... (rail, bus rapid transit)"; that name stays the Figma key, but the page says what the engine counts
// (D-1.37: bus rapid transit is not counted where no licensed GTFS feed exists; V20 audit 2026-11-23). Build note BN-transit, masks.json.
const TRANSIT_FIGMA = "Applies to: major transit stops (rail, bus rapid transit)";
const TRANSIT = "Applies to: major transit stops (rail, light rail and subway)";
const MARKED = new Set([3, 4, 15, 16]);

function BillSpecimen({ frame }: { frame: Frame }): React.JSX.Element {
  const intro = frame.at(BILL, "number");
  const sample = "Sample clause text for design review; replaced by the enrolled bill text in the build.";
  return (
    <section className="f4-bill-specimen" data-figma-key={frame.k(BILL)} aria-label="Sample enrolled bill text">
      {intro ? <p className="f4-bill-intro" data-figma-key={intro.key}>{intro.value}</p> : null}
      <Copy frame={frame} parent={BILL} text={sample} className="f4-bill-amber" />
      <div className="f4-bill-lines">
        {Array.from({ length: 17 }, (_, i) => {
          const row = `${BILL}/Frame[0]/Frame[${i}]`;
          const number = frame.at(row, "number");
          const clause = frame.at(row, "clause_text") ??
            frame.nodes.find((node) => node.key !== number?.key && node.key.slice(0, node.key.lastIndexOf("/")) === frame.k(row));
          const chip = frame.at(`${row}/Frame[0]`, "number");
          const amber = MARKED.has(i);
          const selected = i === 5 || i === 6;
          return (
            <div key={row} className={`f4-bill-line${amber ? " f4-bill-gap" : ""}${selected ? " f4-bill-selected" : ""}`}
              data-figma-key={selected ? frame.k(row) : undefined}>
              <i aria-hidden="true" data-figma-key={frame.k(`${row}/Rectangle[0]`)} />
              <span className="f4-bill-line-number" data-figma-key={number?.key}>{number?.value}</span>
              <div className="f4-bill-text">
                <span data-figma-key={clause?.key}>{clause?.value}</span>
                {chip ? (
                  <span className="f4-bill-chip" data-figma-key={frame.k(`${row}/Frame[0]`)}>
                    <span data-figma-key={chip.key}>{chip.value}</span>
                  </span>
                ) : null}
                {i === 3 || i === 15 ? <Copy frame={frame} parent={row} text="no rule drafted here" className="f4-bill-amber" /> : null}
              </div>
            </div>
          );
        })}
      </div>
      <div className="f4-bill-legend">
        <Copy frame={frame} parent={`${BILL}/Frame[1]`} text="Underlined: has an approved rule" />
        <Copy frame={frame} parent={`${BILL}/Frame[1]`} text="Amber mark: no rule drafted, check by hand" className="f4-bill-amber" />
      </div>
    </section>
  );
}

function RuleCards({ frame }: { frame: Frame }): React.JSX.Element {
  const finish = frame.at(`${RULES}/Frame[3]`);
  return (
    <aside className="f4-rule-cards">
      {IDENTIFIERS.map((field, i) => {
        const card = `${RULES}/Frame[${i}]`;
        const head = `${card}/Frame[0]`;
        const title = `${card}/Frame[1]`;
        const review = `${card}/Frame[2]`;
        const id = frame.at(`${head}/Frame[0]`);
        const data = frame.nodes.filter((n) => n.key.startsWith(`${frame.k(title)}/`));
        const applies = frame.at(card);
        const reviewed = frame.at(review);
        const direction = vocabLabel("bill_direction", "relaxing");
        return (
          <section key={field} className={`f4-rule-card${i === 0 ? " f4-rule-active" : ""}`} data-figma-key={frame.k(card)}>
            <div className="f4-rule-meta">
              <span className="f4-rule-id" data-figma-key={frame.k(`${head}/Frame[0]`)}><span data-figma-key={id?.key}>{id?.value}</span></span>
              <Copy frame={frame} parent={head} text={field} className="f4-rule-field" />
              <span className="f4-rule-direction" data-figma-key={frame.k(`${head}/Frame[2]`)}>
                <Copy frame={frame} parent={`${head}/Frame[2]`} text={direction} />
              </span>
            </div>
            <h2>
              {HEADLINES[i] ? <Copy frame={frame} parent={title} text={HEADLINES[i]} /> : data.map((item, j) => (
                i === 1 && j === 0 ? (
                  <span key={item.key} className="f4-rule-replaced">
                    <del data-figma-key={item.key}>{item.value}</del>
                    <IconArrowRight size={14} data-figma-key={frame.k(`${title}/Icon/arrow-right[0]`)} />
                  </span>
                ) : <span key={item.key} data-figma-key={item.key}>{item.value}</span>
              ))}
            </h2>
            <p className="f4-rule-applies" data-figma-key={applies?.key ?? frame.k(`${card}/${TRANSIT_FIGMA}[0]`)}>{applies && applies.value !== TRANSIT_FIGMA ? applies.value : TRANSIT}</p>
            <div className="f4-rule-review">
              <IconCheckCircle size={14} data-figma-key={frame.k(`${review}/Icon/check-circle[0]`)} />
              {reviewed ? <span data-figma-key={reviewed.key}>{reviewed.value}</span> : null}
            </div>
          </section>
        );
      })}
      {finish ? (
        <div className="f4-rule-download">
          <span data-figma-key={finish.key}>{finish.value}</span>
          <IconArrowRight size={14} data-figma-key={frame.k(`${RULES}/Frame[3]/Icon/arrow-right[0]`)} />
        </div>
      ) : null}
    </aside>
  );
}

export function RulesSpecimen({ frame, count, run }: { frame: Frame; count: React.ReactNode; run: string }): React.JSX.Element {
  const params = useLinkParams(run);
  const details = linkTo("d6", params);
  const heading = "Every rule a person approved, next to the words it came from";
  const over = frame.at(`${INTRO}/Frame[0]`);
  const model = frame.at(`${BODY}/Frame[1]`);
  const filters = `${BODY}/Frame[2]`;
  return (
    <main className="f4-rules f4-rules-desk">
      <header className="f4-rules-header">
        <div>
          <p className="t-label-overline" data-figma-key={over?.key}>{over?.value}</p>
          <h1 className="t-heading-h1" data-figma-key={frame.k(`${INTRO}/Frame[0]/${heading}[0]`)}>{heading}</h1>
        </div>
        <div className="f4-rule-stats" data-figma-key={frame.k(`${INTRO}/Frame[2]`)}>
          {STAT_LABELS.map((label, i) => {
            const path = `${INTRO}/Frame[2]/Frame[${i}]`;
            const value = frame.at(path);
            return (
              <div key={label}>
                <strong data-figma-key={value?.key}>{value?.value}</strong>
                <Copy frame={frame} parent={path} text={label} />
              </div>
            );
          })}
        </div>
      </header>
      <div className="f4-rule-callout" data-figma-key={frame.k(`${BODY}/Frame[1]`)}>
        <IconSparkles size={16} data-figma-key={frame.k(`${BODY}/Frame[1]/Icon/sparkles[0]`)} />
        <span data-figma-key={model?.key}>{model?.value}</span>
        <a href={details ?? undefined}>
          <Copy frame={frame} parent={`${BODY}/Frame[1]/Frame[1]`} text="How we measured" />
          <IconArrowRight size={14} data-figma-key={frame.k(`${BODY}/Frame[1]/Frame[1]/Icon/arrow-right[0]`)} />
        </a>
      </div>
      <div className="f4-rule-filters">
        <IconFilter size={16} data-figma-key={frame.k(`${filters}/Icon/filter[0]`)} />
        {Array.from({ length: 5 }, (_, i) => {
          const path = `${filters}/Frame[${i}]`;
          const item = frame.at(path);
          return <span className="f4-rule-filter" key={path} data-figma-key={frame.k(path)}><span data-figma-key={item?.key}>{item?.value}</span></span>;
        })}
        {count}
      </div>
      <div className="f4-rule-panels">
        <BillSpecimen frame={frame} />
        <RuleCards frame={frame} />
      </div>
    </main>
  );
}

export function RulesPhoneSpecimen({ frame, run }: { frame: Frame; run: string }): React.JSX.Element {
  const params = useLinkParams(run);
  const details = linkTo("d6", params);
  const base = "Scroll[0]";
  const path = `${base}/Clause quote[0]`;
  const card = `${base}/Frame[0]`;
  const count = frame.at(base);
  const cite = frame.at(`${path}/Frame[0]/Frame[0]`);
  const citeLine = frame.at(`${path}/Frame[0]`);
  const quote = frame.at(`${path}/Frame[1]`, "clause_text");
  const id = frame.at(`${card}/Frame[0]/Frame[0]`);
  const rule = frame.at(card);
  const reviewed = frame.at(`${card}/Frame[1]`);
  return (
    <main className="f4-rules f4-rules-phone">
      <h1 className="t-heading-h1" data-figma-key={frame.k(`${base}/Rules from the bill[0]`)}>Rules from the bill</h1>
      <p className="f4-phone-rule-count" data-figma-key={count?.key}>{count?.value}</p>
      <section className="f4-phone-clause" data-figma-key={frame.k(path)} aria-label="Sample enrolled bill text">
        <div className="f4-phone-cite">
          <span className="f4-rule-id" data-figma-key={frame.k(`${path}/Frame[0]/Frame[0]`)}><span data-figma-key={cite?.key}>{cite?.value}</span></span>
          <span data-figma-key={citeLine?.key}>{citeLine?.value}</span>
        </div>
        <blockquote>
          <i aria-hidden="true" data-figma-key={frame.k(`${path}/Frame[1]/Rectangle[0]`)} />
          <span data-figma-key={quote?.key}>{quote?.value}</span>
        </blockquote>
        <div className="f4-rule-review">
          <IconCheckCircle size={14} data-figma-key={frame.k(`${path}/Frame[2]/Icon/check-circle[0]`)} />
          <span data-figma-key={frame.k(`${path}/Frame[2]/Review line[0]`)}>Verbatim quote found in bill text · approved by a person · Illustrative</span>
        </div>
      </section>
      <section className="f4-phone-rule-card" data-figma-key={frame.k(card)} aria-label="Sample rule">
        <div className="f4-rule-meta">
          <span className="f4-rule-id" data-figma-key={frame.k(`${card}/Frame[0]/Frame[0]`)}><span data-figma-key={id?.key}>{id?.value}</span></span>
          <Copy frame={frame} parent={`${card}/Frame[0]`} text="multifamily_allowed" className="f4-rule-field" />
        </div>
        <p data-figma-key={rule?.key}>{rule?.value}</p>
        <div className="f4-rule-review">
          <IconCheckCircle size={14} data-figma-key={frame.k(`${card}/Frame[1]/Icon/check-circle[0]`)} />
          <span data-figma-key={reviewed?.key}>{reviewed?.value}</span>
        </div>
      </section>
      <div className="f4-clause-pager">
        {["Previous", "Next clause"].map((label, i) => {
          const key = `${base}/Frame[1]/Button[${i}]`;
          return <span className="btn secondary" key={key} data-figma-key={frame.k(key)}><span data-figma-key={frame.k(`${key}/Label[0]`)}>{label}</span></span>;
        })}
      </div>
      <div className="f4-rule-phone-links">
        {details ? <a href={details}>How we measured</a> : null}
        <CompareProvenance frame={frameKeys("")} params={params} />
      </div>
    </main>
  );
}
