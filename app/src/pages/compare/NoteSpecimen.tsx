// Session F4 WP2. D8/M13 design review layout from the validated Figure and F1 later fields.
import { useState } from "react";
import type { StateFigure } from "../../api/figure";
import { vocabLabel } from "../../api/vocab";
import { FuturesStrip } from "../../kit/FuturesStrip";
import { IconBook } from "../../kit/figma-icons/book";
import { IconCircleSlash } from "../../kit/figma-icons/circle-slash";
import { Seal } from "../../kit/Marks";
import { Stamp } from "../../kit/Stamp";
import { FRAME_COLUMNS } from "../home/figmaHome";
import { frameKeys } from "../public/chrome";
import CountyMap from "../results/CountyMap";
import { frameTierClass } from "../results/figmaResults";
import "../results/results-page.css";

export const NOTE_TITLE = "Housing Impact Note · independent analysis";
const LIMITS = "4. What this analysis cannot tell you";
const METHODS = `Methods: ${vocabLabel("terms", "pre_registered_default")}s: option_rule max_g@<v>, demand_ceiling bebr_identity@<v>, beta_source studies@<v>`;
const TABLE_LABELS = ["County", "Tier", "Change, median (8 in 10)", "Backtest"];
const TIER_LABELS = ["Local rules", "Partly", "Proxy"];

type Frame = ReturnType<typeof frameKeys>;
function NoteMap({ frame, path }: { frame: Frame; path: string }): React.JSX.Element {
  const key = `${path}/Map key[0]`;
  return (
    <div className="f4-note-map" data-figma-key={frame.k(path)}>
      <div data-figma-key={frame.k(`${path}/Map/Florida counties[0]`)}>
        <CountyMap width={300} height={293.7} classOf={frameTierClass}
          style={{ stroke: 0.36, dash: [3, 2] }} label="Florida county coverage tiers" />
      </div>
      <div className="f4-note-map-key" data-figma-key={frame.k(key)}>
        {TIER_LABELS.map((label, i) => (
          <span key={label}>
            <i aria-hidden="true" data-figma-key={frame.k(`${key}/Rectangle[${i}]`)} />
            <span data-figma-key={frame.k(`${key}/${label}[0]`)}>{label}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function CountyRows({ frame, path }: { frame: Frame; path: string }): React.JSX.Element {
  const head = `${path}/Frame[0]`;
  return (
    <table className="f4-note-counties">
      <thead><tr>{TABLE_LABELS.map((label) => (
        <th key={label} scope="col" className="t-label-overline"><span data-figma-key={frame.k(`${head}/${label}[0]`)}>{label}</span></th>
      ))}</tr></thead>
      <tbody>
        {Array.from({ length: 5 }, (_, index) => {
          const row = `${path}/Frame[${index + 1}]`;
          const backtest = "not passed";
          return (
            <tr key={row} data-figma-key={frame.k(row)}>
              {["county", "number", "range"].map((field) => {
                const cell = frame.at(row, field);
                return <td key={field}><span data-figma-key={cell?.key}>{cell?.value}</span></td>;
              })}
              <td className="f4-note-backtest"><span data-figma-key={frame.k(`${row}/${backtest}[0]`)}>{backtest}</span></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function NoteWhere({ frame, page, phone }: { frame: Frame; page: string; phone: boolean }): React.JSX.Element {
  const base = `${page}/Frame[2]`;
  const where = `${base}/Frame[0]`;
  const map = phone ? `${where}/Scroll region · Map[0]/Frame[0]` : `${where}/Frame[0]`;
  const table = phone ? `${where}/Scroll region · County table[0]/Frame[0]` : `${where}/Frame[1]`;
  const foot = frame.at(phone ? where : table);
  return (
    <section>
      <h2 data-figma-key={frame.k(`${base}/2. Where the change happens[0]`)}>2. Where the change happens</h2>
      <div className="f4-note-where">
        <div className="f4-note-scroll" role="region" aria-label="County coverage map" tabIndex={0}>
          <NoteMap frame={frame} path={map} />
        </div>
        <div className="f4-note-table-panel">
          <div className="f4-note-scroll" role="region" aria-label="County estimates table" tabIndex={0}>
            <CountyRows frame={frame} path={table} />
          </div>
          {foot ? <p className="f4-note-county-foot" data-figma-key={foot.key}>{foot.value}</p> : null}
        </div>
      </div>
    </section>
  );
}

function NoteToolbar({ frame, phone }: { frame: Frame; phone: boolean }): React.JSX.Element {
  const path = phone ? "Scroll[0]/Frame[0]" : "Frame[0]";
  const name = frame.at(path, "run_id");
  const csv = "CSV of all counties";
  const pdf = frame.at(`${path}/Button[1]`);
  return (
    <div className="f4-note-toolbar">
      <span data-figma-key={name?.key}>{name?.value}</span>
      <div className="f4-note-exports">
        <span className="btn secondary" data-figma-key={frame.k(`${path}/Button[0]`)}>
          <span data-figma-key={frame.k(`${path}/Button[0]/Label[0]`)}>{csv}</span>
        </span>
        <span className="btn primary" data-figma-key={frame.k(`${path}/Button[1]`)}>
          <span data-figma-key={pdf?.key}>{pdf?.value}</span>
        </span>
      </div>
    </div>
  );
}

function NoteCitation({ frame, path, citation }: { frame: Frame; path: string; citation: string }): React.JSX.Element {
  const [copyStatus, setCopyStatus] = useState("");
  const citeKey = frame.k(`${path}/${citation}[0]`);
  return (
    <>
      <div className="f4-note-cite" data-figma-key={frame.k(path)}>
        <IconBook size={16} data-figma-key={frame.k(`${path}/Icon/book[0]`)} />
        <span data-figma-key={citeKey}>{citation}</span>
        <button type="button" onClick={async () => {
          try {
            await navigator.clipboard.writeText(citation);
            setCopyStatus("Copied");
          } catch {
            setCopyStatus("Copy failed");
          }
        }} data-figma-key={frame.k(`${path}/Copy[0]`)}>Copy</button>
      </div>
      <span className="sr-only" role="status">{copyStatus}</span>
    </>
  );
}

export function NoteSpecimen({ figure, slug, citation }: { figure: StateFigure; slug: "d8" | "m13"; citation?: string }): React.JSX.Element {
  const frame = frameKeys(slug);
  const phone = slug === "m13";
  const page = phone ? "Scroll[0]/Note page[0]" : "Note page[0]";
  const intro = `${page}/Frame[0]`;
  const title = frame.at(intro, "number");
  const disclaimer = frame.at(intro, "run_id");
  const seal = `${page}/Seal (run check)[0]`;
  const sealOver = frame.at(`${seal}/Frame[1]`, "run_id");
  const sealDetail = frame.at(`${seal}/Frame[1]`, "number");
  const answer = `${page}/Frame[1]`;
  const paragraph = frame.at(answer, "range");
  const futures = `${answer}/${phone ? "Scroll region · Futures strip[0]/" : ""}Futures strip (20 dots)[0]`;
  const benefits = `${page}/Frame[3]`;
  const benefit = frame.at(benefits);
  const limits = `${page}/Frame[4]`;
  const methods = `${page}/Frame[5]`;
  const source = frame.at(methods);
  const ledger = frame.nodes.find((node) => node.key.startsWith(`${frame.k(methods)}/x of N clauses`));
  const citePath = `${page}/Frame[6]`;
  const SealIcon = ({ size }: { size?: number }) =>
    <IconCircleSlash size={size} data-figma-key={frame.k(`${seal}/Frame[0]/Icon/circle-slash[0]`)} />;

  return (
    <main className={`f4-note f4-note-design${phone ? " f4-note-phone" : ""}`}>
      <NoteToolbar frame={frame} phone={phone} />
      <article className="f4-note-sheet" data-figma-key={frame.k(page)}>
        <header>
          <p className="t-label-overline" data-figma-key={frame.k(`${intro}/${NOTE_TITLE}[0]`)}>{NOTE_TITLE}</p>
          <h1 data-figma-key={title?.key}>{title?.value ?? NOTE_TITLE}</h1>
          {disclaimer ? <p className="f4-note-disclaimer" data-figma-key={disclaimer.key}>{disclaimer.value}</p> : null}
        </header>
        {sealOver ? (
          <div className="f4-note-seal">
            <Seal overline={sealOver.value} status={vocabLabel("stamp", "backtest_not_passed")}
              detail={sealDetail?.value} figmaKey={frame.k(seal)} icon={SealIcon} />
          </div>
        ) : null}
        <section className="f4-note-answer">
          <h2 data-figma-key={frame.k(`${answer}/1. The answer[0]`)}>1. The answer</h2>
          <Stamp kind="not-backtested" figmaKey={frame.k(`${answer}/Stamp[0]`)}>
            {vocabLabel("stamp", "builder_response_not_backtested")}
          </Stamp>
          {paragraph ? <p className="f4-note-answer-text" data-figma-key={paragraph.key}>{paragraph.value}</p> : null}
          <div className="f4-note-scroll" role="region" aria-label={`${vocabLabel("terms", "simulated_futures").replace(/^./, (first) => first.toUpperCase())} chart`} tabIndex={0}>
            <FuturesStrip columns={FRAME_COLUMNS} figmaKey={frame.k(futures)} figmaBoxes />
          </div>
          <p className="f4-note-methods" data-figma-key={frame.k(`${answer}/${METHODS}[0]`)}>{METHODS}</p>
        </section>
        <NoteWhere frame={frame} page={page} phone={phone} />
        <section className="f4-note-benefits">
          <h2 data-figma-key={frame.k(`${benefits}/3. Who benefits[0]`)}>3. Who benefits</h2>
          {benefit ? <p data-figma-key={benefit.key}>{benefit.value}</p> : null}
        </section>
        <section className="f4-note-limits" aria-labelledby="f4-note-limits" data-figma-key={frame.k(limits)}>
          <h2 id="f4-note-limits" data-figma-key={frame.k(`${limits}/${LIMITS}[0]`)}>{LIMITS}</h2>
          <ul className="f4-note-figure-caveats">
            {figure.cannot_say.map((text, i) => (
              <li key={i} data-figma-key={frame.k(`${limits}/${text.replace(/^•\s+/, "• ")}[0]`)}>{text}</li>
            ))}
          </ul>
        </section>
        <section className="f4-note-sources">
          <h2 data-figma-key={frame.k(`${methods}/5. Method and sources[0]`)}>5. Method and sources</h2>
          {source ? <p data-figma-key={source.key}>{source.value}</p> : null}
          {ledger ? <p className="f4-note-ledger" data-figma-key={ledger.key}>{ledger.value}</p> : null}
        </section>
        {citation ? <NoteCitation frame={frame} path={citePath} citation={citation} /> :
          <p>Citation: {vocabLabel("source_status", "not_computed")}</p>}
      </article>
    </main>
  );
}
