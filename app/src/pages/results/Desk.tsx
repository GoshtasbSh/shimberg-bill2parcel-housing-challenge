// The desktop Florida results page "/fl/:bill/:run": D2 (map), D2b (?view=table), D2c (the passed state), D2-loading (pending) and
// D2-zoom200 (the one-column reflow at 1023 px or less). Session F3 made it (WP1). Every number comes from a validated Figure through
// the DataSource; in the Vite mode figma the frame's own values come from the design fixture's later fields by node key, so the page
// equals the frame. Controls with no built feature behind them render only in the Vite mode figma (RUNBOOK-v3 section 5.0 Actions).
import { Suspense, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { vocabLabel } from "../../api/vocab";
import { RESULTS, RESULTS_FIGMA, RESULTS_TEMPLATES, tierLabel } from "../../content/results";
import { SHELL } from "../../content/shell";
import { PageState, PENDING_TEXT } from "../../data/PageState";
import type { MethodsUnit, RunUnit, ShellUnit } from "../../data/source";
import { FuturesStrip } from "../../kit/FuturesStrip";
import { IconArrowRight } from "../../kit/figma-icons/arrow-right";
import { IconChevronRight } from "../../kit/figma-icons/chevron-right";
import { IconCircleSlash } from "../../kit/figma-icons/circle-slash";
import { IconDownload } from "../../kit/figma-icons/download";
import { IconInfo } from "../../kit/figma-icons/info";
import { IconMap } from "../../kit/figma-icons/map";
import { IconMenu } from "../../kit/figma-icons/menu";
import { IconTable } from "../../kit/figma-icons/table";
import { IconTerminal } from "../../kit/figma-icons/terminal";
import { Card } from "../../kit/Card";
import { Brand, Seal, SourceMarker, TierChip, type Tier } from "../../kit/Marks";
import { toggleTheme } from "../../kit/PublicBars";
import { Stamp, stampFor } from "../../kit/Stamp";
import { backtestStampKind, backtestText, figuresBacktestState } from "../../data/backtest";
import { billTitle } from "../../data/defaultRun";
import { resultsLabel, scopeName } from "../../content/scope";

/** "What changes in Alachua County?" for a run that is not statewide, else the frame's statewide question (V23). */
export const questionOf = (scope: string | null): string => (scope ? `What changes in ${scope}?` : RESULTS.question);
import { DemandNote } from "../../data/demand";
import { FRAME_COLUMNS } from "../home/figmaHome";
import { linkTo, type RouteParams } from "../home/links";
import { DeskBar } from "../public/chrome";
import { key } from "../public/T";
import { framePassedClass, frameTierClass } from "./figmaResults";
import { FRAME_TEXT } from "./figmaResults";
import type { MapStyle } from "./CountyMap";
import { useCountyMap } from "./mapSlot";
import { OutcomeLegend } from "./OutcomeLegend";
import { PatternLegend } from "./PatternLegend";
import { countyCsv, saveCsv } from "./csv";
import { about, gateOf, headlineOf, isPartial, mapClassOf, nameOf, partialPrefix, patternsOf, presentPatterns, rowsOf, sortRows, tierCounts, todayOf, type ResultsUnits, type Row, type Sort } from "./data";
import { Actions, citation, CountyTable, FIGMA, frameOf, pick, useAnnounce, WhyLink, type Frame, type TableCopy } from "./parts";
import type { PageResult } from "../../data/PageState";
import type { StateFigure } from "../../api/figure";
import { withBase } from "../../routes/basename";


export type View = "map" | "table";
export type DeskSlug = "d2" | "d2b" | "d2c" | "d2-loading" | "d2-zoom200";

/** The frame's map instance: 839.12 x 821.5 at (15, 180.5) in the canvas; strokes 1.2 viewBox units at that scale (px). */
const DESK_MAP = { w: 839.122, h: 821.5, style: { stroke: 1.00695, dash: [2.92717, 1.95145], notPassed: { stroke: 0.8, dash: [2, 2] } } as MapStyle };

export const tableCopy: TableCopy = {
  noValue: (r) => `${vocabLabel("empty_value", "no_value")}: ${r.noValue ?? tierLabel(r.tier).toLowerCase()}`,
  none: RESULTS_FIGMA.none,
  notRun: RESULTS_FIGMA.notRun,
};
/** Figma mode: the frame's "No value" cell names the reason the frame gives (an ACSC exclusion). */
const figmaTableCopy = (): TableCopy => ({ ...tableCopy, noValue: () => FRAME_TEXT.noValueExcluded });

// -------------------------------------------------------------------------------------------------------------------------------

/** The results breadcrumb: Florida, bill, run, then the question (D2 family) or the place (D3, last: add-only for WP2). */
export function Breadcrumb({ f, params, run, last, scope = null }: { f: Frame; params: RouteParams; run: RunUnit | null; last?: { key?: string; value: string } | null; scope?: string | null }): React.JSX.Element {
  const B = "Breadcrumb[0]";
  const bill = pick(f, B, billTitle(params.bill) ?? null, "number"); // V23: the bills.json title, not the route alias
  const runV = pick(f, B, run ? `Run ${run.run_id}` : null, "run_id");
  const status = f.at(B, "date");
  const items: Array<{ v: { key?: string; value: string }; current?: boolean }> = [
    // V23 (lead decision 5): a run that is not statewide starts the trail at its county, never at Florida
    { v: { key: f.k(`${B}/${RESULTS.florida}[0]`), value: scope ?? RESULTS.florida } },
    ...(bill ? [{ v: bill }] : []),
    ...(runV ? [{ v: runV }] : []),
    ...(last === undefined ? [{ v: { key: f.k(`${B}/${RESULTS.question}[0]`), value: questionOf(scope) }, current: true }] : last ? [{ v: last, current: true }] : []),
  ];
  return (
    <nav className="rs-crumb" aria-label={RESULTS_FIGMA.breadcrumb} {...key(f.k(B))}>
      <ol>
        {items.map((it, i) => (
          <li key={i} aria-current={it.current ? "page" : undefined}>
            {i > 0 ? <IconChevronRight size={14} {...key(f.k(`${B}/Icon/chevron-right[${i - 1}]`))} /> : null}
            <span className={it.current ? "cur" : undefined} {...key(it.v.key)}>{it.v.value}</span>
          </li>
        ))}
      </ol>
      <span className="rs-fill" aria-hidden="true" />
      {status ? <span className="rs-status t-label-caption" {...key(status.key)}>{status.value}</span> : null}
      {FIGMA ? <Stamp kind="illustrative" figmaKey={f.k(`${B}/Stamp[0]`)}>{FRAME_TEXT.illustrative}</Stamp> : null}
    </nav>
  );
}

export function Provenance({ f, params, run, head }: { f: Frame; params: RouteParams; run: RunUnit | null; head: StateFigure | undefined }): React.JSX.Element {
  const P = "Provenance[0]";
  const line = pick(f, P, run ? RESULTS_TEMPLATES.provenance(run.engine_version, run.lock_sha?.slice(0, 7) ?? null, run.run_id, run.seed, head ? head.n_draws.toLocaleString("en-US") : null) : null, "run_id");
  const repro = linkTo("d7", params);
  return (
    <footer className="rs-prov" {...key(f.k(P))}>
      <IconTerminal size={14} {...key(f.k(`${P}/Icon/terminal[0]`))} />
      {line ? <span className="t-mono-small rs-prov-line" {...key(line.key)}>{line.value}</span> : null}
      <span className="rs-fill" aria-hidden="true" />
      {FIGMA ? (
        <span className="rs-link" {...key(f.k(`${P}/Frame[1]`))}>
          <IconDownload size={14} {...key(f.k(`${P}/Frame[1]/Icon/download[0]`))} />
          <span {...key(f.k(`${P}/Frame[1]/${RESULTS.getData}[0]`))}>{RESULTS.getData}</span>
        </span>
      ) : null}
      {repro ? (
        <a className="rs-link" href={repro} {...key(f.k(`${P}/Frame[2]`))}>
          <IconTerminal size={14} {...key(f.k(`${P}/Frame[2]/Icon/terminal[0]`))} />
          <span {...key(f.k(`${P}/Frame[2]/${RESULTS.reproduce}[0]`))}>{RESULTS.reproduce}</span>
        </a>
      ) : null}
    </footer>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------
// The answer panel (D2, D2b, D2c and D2-zoom200 draw the same panel).

function AnswerPanel({ f, AP, shell, info, methods, params, announce }: { f: Frame; AP: string; shell: ShellUnit; info: RunUnit; methods: MethodsUnit; params: RouteParams; announce: (t: string) => void }): React.JSX.Element {
  const head = headlineOf(shell);
  const today = todayOf(shell);
  const sayRef = useRef<HTMLParagraphElement>(null);
  const [overline, title] = FIGMA ? f.kids(AP) : [];
  const answer = pick(f, `${AP}/Frame[1]`, head && head.median !== null && head.p10 !== null && head.p90 !== null ? partialPrefix(head) + RESULTS_TEMPLATES.answer(about(head.median), about(head.p10), about(head.p90)) : null);
  const m1 = f.at(`${AP}/Frame[1]/Source marker[0]`);
  const zero = f.at(`${AP}/Futures[0]/Futures strip (20 dots)[0]`);
  const cap = f.at(`${AP}/Futures[0]/Frame[0]`);
  const m2 = f.at(`${AP}/Futures[0]/Frame[0]/Source marker[0]`);
  const todayV = pick(f, `${AP}/Baseline[0]/Frame[0]`, today && today.median !== null ? RESULTS_TEMPLATES.today(about(today.median)) : null);
  const bt = figuresBacktestState(shell.state);
  const baseline = FIGMA ? FRAME_TEXT.baselineShort : backtestText(bt);
  const say = pick(f, `${AP}/What you can say[0]`, head ? [answer?.value, ...head.cannot_say].filter(Boolean).join(" ") : null, "clause_text");
  const methodsText = FIGMA ? FRAME_TEXT.methods : RESULTS_TEMPLATES.methods(Object.entries(methods.methods).map(([k, v]) => `${k} ${v}`).join(", "));
  const note = linkTo("d8", params);
  const compare = linkTo("d4", params);
  const bill = billTitle(params.bill) ?? "";
  const stamp = stampFor(head?.stamp);
  return (
    <section className="rs-answer" aria-labelledby="rs-h1" {...key(f.k(AP))}>
      {overline ? <p className="t-label-overline rs-over" {...key(overline.key)}>{overline.value}</p> : null}
      <h1 id="rs-h1" tabIndex={-1} className="rs-title" {...key(title?.key)}>{title?.value ?? questionOf(scopeName(shell.places))}</h1>
      {stamp || isPartial(head) ? (
        <div className="rs-stamps" {...key(f.k(`${AP}/Frame[0]`))}>
          {stamp ? <Stamp kind={stamp.kind} figmaKey={f.k(`${AP}/Frame[0]/Stamp[0]`)} data-study-answer={FIGMA && answer ? `T1:${head?.source_status}` : undefined}>{stamp.label}</Stamp> : null}
          {isPartial(head) ? <Stamp kind="estimate">{vocabLabel("source_status", "partial")}</Stamp> : null}
        </div>
      ) : null}
      {answer ? (
        <div className="rs-ans" {...key(f.k(`${AP}/Frame[1]`))}>
          <p className="rs-ans-text" {...key(answer.key)}>{answer.value}</p>
          {m1 ? <SourceMarker n={Number(m1.value)} figmaKey={f.k(`${AP}/Frame[1]/Source marker[0]`)} /> : null}
        </div>
      ) : null}
      {!FIGMA && head ? <DemandNote figure={head} /> : null}
      {FIGMA ? (
        <div className="rs-futures" {...key(f.k(`${AP}/Futures[0]`))}>
          <FuturesStrip figmaBoxes figmaKey={f.k(`${AP}/Futures[0]/Futures strip (20 dots)[0]`)} columns={FRAME_COLUMNS} zeroLabel={zero?.value} bracketLabel={RESULTS.bracket} thresholdLabel={RESULTS.threshold} />
          {cap ? (
            <div className="rs-fcap" {...key(f.k(`${AP}/Futures[0]/Frame[0]`))}>
              <p className="t-label-caption" {...key(cap.key)}>{cap.value}</p>
              {m2 ? <SourceMarker n={Number(m2.value)} figmaKey={f.k(`${AP}/Futures[0]/Frame[0]/Source marker[0]`)} /> : null}
            </div>
          ) : null}
        </div>
      ) : null}
      {todayV ? (
        <div className="rs-base" {...key(f.k(`${AP}/Baseline[0]`))}>
          <div className="rs-base-text" {...key(f.k(`${AP}/Baseline[0]/Frame[0]`))}>
            <p className="t-label-caption rs-tert" {...key(f.k(`${AP}/Baseline[0]/Frame[0]/${RESULTS.todayRules}[0]`))}>{RESULTS.todayRules}</p>
            <p className="t-body-small-strong" {...key(todayV.key)}>{todayV.value}</p>
          </div>
          <Stamp kind={FIGMA ? "not-passed" : backtestStampKind(bt)} figmaKey={f.k(`${AP}/Baseline[0]/Stamp[0]`)}>{baseline}</Stamp>
        </div>
      ) : null}
      {say ? (
        <div className="rs-say" {...key(f.k(`${AP}/What you can say[0]`))}>
          <h2 className="t-label-overline rs-over" {...key(f.k(`${AP}/What you can say[0]/${RESULTS.whatYouCanSay}[0]`))}>{RESULTS.whatYouCanSay}</h2>
          <p ref={sayRef} className="t-body-small" {...key(say.key)}>{say.value}</p>
          <Actions
            items={[{ kind: "copy" }, { kind: "cite" }, { kind: "share" }]}
            base={`${AP}/What you can say[0]/Frame[0]`}
            f={f}
            sayRef={sayRef}
            cite={() => citation(bill, info.run_id, info.run_hash, info.engine_version, info.lock_sha?.slice(0, 7) ?? null)}
            announce={announce}
          />
        </div>
      ) : null}
      <p className="t-mono-small rs-methods" {...key(FIGMA ? f.k(`${AP}/${FRAME_TEXT.methods}[0]`) : undefined)}>{methodsText}</p>
      <WhyLink f={f} base={`${AP}/Frame[2]`} href={linkTo("d9", params)} />
      {note || compare ? (
        <div className="rs-buttons" {...key(f.k(`${AP}/Frame[3]`))}>
          {note ? <a className="btn primary" href={note} {...key(f.k(`${AP}/Frame[3]/Button[0]`))}><span {...key(f.k(`${AP}/Frame[3]/Button[0]/Label[0]`))}>{RESULTS.note}</span></a> : null}
          {compare ? <a className="btn secondary" href={compare} {...key(f.k(`${AP}/Frame[3]/Button[1]`))}><span {...key(f.k(`${AP}/Frame[3]/Button[1]/Label[0]`))}>{RESULTS.compare}</span></a> : null}
        </div>
      ) : null}
    </section>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------
// The map canvas: header card, Map/Table toggle, then the map with its cards (map view) or the county table (table view).

/** The seal's status icon with its frame key (the Seal draws its default icon unkeyed). */
const sealIcon = (k: string | undefined) =>
  function SealIcon(p: { size?: number }): React.JSX.Element {
    return <IconCircleSlash {...p} {...key(k)} />;
  };

function MapHeader({ f, MH, shell, info, rows, passed, zoom }: { f: Frame; MH: string; shell: ShellUnit; info: RunUnit; rows: Row[]; passed: boolean; zoom?: boolean }): React.JSX.Element {
  const c = tierCounts(rows);
  const body = pick(f, MH, rows.length ? RESULTS_TEMPLATES.tierCounts(c.t1, c.t2, c.t3, c.ex) : null, "number");
  const S = `${MH}/Seal (run check)[0]/Frame[1]`;
  const over = pick(f, S, RESULTS_TEMPLATES.seal(info.run_id), "run_id")?.value ?? (FIGMA && passed ? FRAME_TEXT.passedSealOver : "");
  const bt = figuresBacktestState(shell.state, rows.map((r) => r.backtest));
  // F7-1 (Session F7): the D2, D2b and D2-zoom200 frames draw the not-passed status; the design fixture carries no backtest fields, so
  // in figma mode the frame's words are used as on Home (HomeBody) and Phone, never the data rule's "not run yet".
  const status = FIGMA ? (passed ? (f.at(S, "number")?.value ?? "") : vocabLabel("stamp", "backtest_not_passed")) : backtestText(bt);
  const nPassed = rows.filter((r) => r.backtest === true).length;
  const detail = FIGMA ? (passed ? FRAME_TEXT.passedSealDetail : f.at(S, "number")?.value) : rows.length && bt !== "not_run" ? RESULTS_TEMPLATES.sealDetail(nPassed, rows.length) : undefined;
  const title = passed ? RESULTS.passedHeader : RESULTS.mapHeader;
  return (
    <div className={`rs-mh${zoom ? " zoom" : ""}${passed ? " passed" : ""}`} {...key(f.k(MH))}>
      <h2 id={zoom ? undefined : "rs-mh-h"} className="t-heading-h3" {...key(f.k(`${MH}/${title}[0]`))}>{title}</h2>
      {body ? <p className="t-body-small rs-sec rs-mh-body" {...key(body.key)}>{body.value}</p> : null}
      <Seal figmaKey={f.k(`${MH}/Seal (run check)[0]`)} icon={sealIcon(f.k(`${MH}/Seal (run check)[0]/Frame[0]/Icon/circle-slash[0]`))} overline={over} status={status} detail={detail} />
    </div>
  );
}

function Toggle({ f, view, onView }: { f: Frame; view: View; onView: (v: View) => void }): React.JSX.Element {
  const T = "Body[0]/Map canvas[0]/Map Table[0]";
  const item = (v: View, i: number, Icon: typeof IconMap, label: string, layer: string) => (
    <button type="button" className="rs-tg" aria-pressed={view === v} onClick={() => onView(v)} {...key(f.k(`${T}/Frame[${i}]`))}>
      <Icon size={15} {...key(f.k(`${T}/Frame[${i}]/Icon/${layer}[0]`))} />
      <span {...key(f.k(`${T}/Frame[${i}]/${label}[0]`))}>{label}</span>
    </button>
  );
  return (
    <div className="rs-toggle" role="group" aria-label={RESULTS.viewLabel} {...key(f.k(T))}>
      {item("map", 0, IconMap, RESULTS.map, "map")}
      {item("table", 1, IconTable, RESULTS.table, "table")}
    </div>
  );
}

const TIER_CHIPS: Array<[Tier, Row["tier"]]> = [["1", "tier_1"], ["2", "tier_2"], ["3", "tier_3"], ["excluded", "excluded"]];

function TierLegend({ f, L }: { f: Frame; L: string }): React.JSX.Element {
  const foot = f.at(L);
  return (
    <div className="rs-card rs-legend" {...key(f.k(L))}>
      <h3 className="t-label-overline rs-tert" {...key(f.k(`${L}/${RESULTS.coverageTier}[0]`))}>{RESULTS.coverageTier}</h3>
      <ul>
        {TIER_CHIPS.map(([t, id], i) => (
          <li key={t}><TierChip tier={t} figmaKey={f.k(`${L}/Tier chip[${i}]`)}>{tierLabel(id)}</TierChip></li>
        ))}
      </ul>
      {foot ? <p className="t-label-caption rs-tert rs-legend-foot" {...key(foot.key)}>{foot.value}</p> : null}
    </div>
  );
}

const SIGNED_SWATCH = ["loss-3", "loss-2", "loss-1", "zero", "gain-1", "gain-2", "gain-3"] as const;

function ChangeLegend({ f, L }: { f: Frame; L: string }): React.JSX.Element {
  return (
    <div className="rs-card rs-legend signed" {...key(f.k(L))}>
      <h3 className="t-label-overline rs-tert" {...key(f.k(`${L}/${RESULTS.changeLegend}[0]`))}>{RESULTS.changeLegend}</h3>
      <div className="rs-ramp" aria-hidden="true" {...key(f.k(`${L}/Frame[0]`))}>
        {SIGNED_SWATCH.map((s, i) => <i key={s} className={s} {...key(f.k(`${L}/Frame[0]/Rectangle[${i}]`))} />)}
      </div>
      <div className="rs-ramp-labels t-label-caption rs-sec" {...key(f.k(`${L}/Frame[1]`))}>
        <span {...key(f.k(`${L}/Frame[1]/${RESULTS.fewer}[0]`))}>{RESULTS.fewer}</span>
        <span {...key(f.k(`${L}/Frame[1]/${RESULTS.aboutZero}[0]`))}>{RESULTS.aboutZero}</span>
        <span {...key(f.k(`${L}/Frame[1]/${RESULTS.more}[0]`))}>{RESULTS.more}</span>
      </div>
      <div className="rs-np t-label-caption rs-sec" {...key(f.k(`${L}/Frame[2]`))}>
        <i aria-hidden="true" {...key(f.k(`${L}/Frame[2]/Rectangle[0]`))} />
        <span {...key(f.k(`${L}/Frame[2]/${RESULTS.notPassedYet}[0]`))}>{RESULTS.notPassedYet}</span>
      </div>
    </div>
  );
}

function WhyCard({ f, W }: { f: Frame; W: string }): React.JSX.Element | null {
  const body = f.at(W);
  if (!FIGMA) return null;
  return (
    <div className="rs-card rs-whycard" {...key(f.k(W))}>
      <h3 className="rs-whyhead t-body-small-strong" {...key(f.k(`${W}/Frame[0]`))}>
        <IconInfo size={16} {...key(f.k(`${W}/Frame[0]/Icon/info[0]`))} />
        <span {...key(f.k(`${W}/Frame[0]/${RESULTS.whyNoColour}[0]`))}>{RESULTS.whyNoColour}</span>
      </h3>
      {body ? <p className="t-label-caption rs-sec" data-study-answer={FIGMA ? "T2:backtest_not_passed" : undefined} {...key(body.key)}>{body.value}</p> : null}
      <span className="rs-link" {...key(f.k(`${W}/Frame[1]`))}>
        <span {...key(f.k(`${W}/Frame[1]/${RESULTS.seeBacktest}[0]`))}>{RESULTS.seeBacktest}</span>
        <IconArrowRight size={14} {...key(f.k(`${W}/Frame[1]/Icon/arrow-right[0]`))} />
      </span>
    </div>
  );
}

function Callout({ f, C }: { f: Frame; C: string }): React.JSX.Element | null {
  const name = f.at(C, "county");
  const val = f.at(C, "number");
  if (!name || !val) return null;
  return (
    <>
      <i className="rs-dot" aria-hidden="true" {...key(f.k("Body[0]/Map canvas[0]/Ellipse[0]"))} />
      <span className="rs-callout" {...key(f.k(C))}>
        <span className="t-label-default" {...key(name.key)}>{name.value}</span>
        <span className="t-label-caption rs-sec" {...key(val.key)}>{val.value}</span>
      </span>
    </>
  );
}

function Canvas({ f, view, onView, shell, info, rows, passed, pending }: { f: Frame; view: View; onView: (v: View) => void; shell: ShellUnit | null; info: RunUnit | null; rows: Row[]; passed: boolean; pending?: boolean }): React.JSX.Element {
  const C = "Body[0]/Map canvas[0]";
  const gate = gateOf(shell, info);
  const classOf = FIGMA ? (passed ? framePassedClass : frameTierClass) : mapClassOf(rows, gate);
  const pats = patternsOf(rows, gate);
  const [sp, setSp] = useSearchParams();
  // ARCH-20 keyboard map: options in the D2b table's own order; Enter opens the county page.
  const [sort, setSort] = useState<Sort | null>(null);
  const lb = { order: (sort ? sortRows(rows, sort) : rows).map((r) => r.fips), nameOf: nameOf(rows, gate), onSelect: (fips: string) => setSp({ ...Object.fromEntries(sp), geo: `county:${fips}` }) };
  const showMap = view === "map" || pending;
  const CountyMap = useCountyMap();
  return (
    <section className={`rs-canvas${view === "table" && !pending ? " table" : ""}`} aria-labelledby="rs-mh-h" {...key(f.k(C))}>
      {showMap && CountyMap ? (
        <Suspense fallback={null}>
          <CountyMap className={pending ? "rs-dim" : undefined} width={DESK_MAP.w} height={DESK_MAP.h} style={DESK_MAP.style} classOf={classOf} patternsOf={FIGMA ? undefined : pats} listbox={FIGMA || pending ? undefined : lb} scaleBar={!FIGMA && !pending} label={passed ? RESULTS.mapPassedLabel : RESULTS.mapLabel} figmaKey={f.k(`${C}/Map/Florida counties[0]`)} />
        </Suspense>
      ) : null}
      {pending ? (
        <div className="rs-mh pending" {...key(f.k(`${C}/Map header[0]`))}>
          <h2 id="rs-mh-h" className="t-heading-h3" {...key(f.k(`${C}/Map header[0]/${RESULTS.mapHeader}[0]`))}>{RESULTS.mapHeader}</h2>
          <i className="rs-sk" style={{ width: 460, height: 16 }} {...key(f.k(`${C}/Map header[0]/Rectangle[0]`))} />
          <i className="rs-sk" style={{ width: 320, height: 16 }} {...key(f.k(`${C}/Map header[0]/Rectangle[1]`))} />
        </div>
      ) : shell && info ? (
        <MapHeader f={f} MH={`${C}/Map header[0]`} shell={shell} info={info} rows={rows} passed={passed} />
      ) : null}
      {pending ? null : <Toggle f={f} view={view} onView={onView} />}
      {pending ? null : view === "table" ? (
        <div className="rs-tablebox">
          {!FIGMA && rows.length === 0 ? (
            <EmptyCounties />
          ) : (
            <>
              <CountyTable f={f} base={`${C}/County table[0]`} rows={rows} copy={FIGMA ? figmaTableCopy() : tableCopy} sort={sort} onSort={setSort} />
              <TableFoot f={f} base={`${C}/County table[0]`} n={rows.length} csv={info ? () => saveCsv(`counties-${info.run_hash.slice(0, 12)}.csv`, countyCsv(rows, info.run_hash)) : undefined} />
            </>
          )}
        </div>
      ) : (
        <>
          <div className={`rs-cards${passed ? " signed" : ""}`}>
            {passed ? null : <WhyCard f={f} W={`${C}/Why no outcome colour[0]`} />}
            {passed ? <ChangeLegend f={f} L={`${C}/Legend[0]`} /> : <TierLegend f={f} L={`${C}/Legend[0]`} />}
            {FIGMA || !gate.pooled ? null : <OutcomeLegend rows={rows} gate={gate} />}
            {FIGMA ? null : <PatternLegend present={presentPatterns(rows, pats)} />}
          </div>
          <Callout f={f} C={`${C}/Callout Alachua[0]`} />
        </>
      )}
    </section>
  );
}

/** The state with no county Figure in the run (no frame draws it): an F1 Card with the vocab "not computed" words, no number. */
export function EmptyCounties(): React.JSX.Element {
  return (
    <Card className="rs-empty" figmaKey={undefined}>
      <p className="t-body-small" data-page-state="empty">{`${RESULTS.cols.county}: ${vocabLabel("source_status", "not_computed")}`}</p>
    </Card>
  );
}

export function TableFoot({ f, base, n, csv }: { f: Frame; base: string; n: number; csv?: () => void }): React.JSX.Element {
  const foot = f.at(base);
  const text = <p className="t-label-caption rs-tert rs-tfoot" {...key(foot?.key)}>{foot?.value ?? RESULTS_TEMPLATES.showing(n, n)}</p>;
  // Session V28 (BN-5): outside the Vite mode figma, Download CSV saves exactly these Figure rows (csv.ts); figma keeps the frame text.
  if (FIGMA || !csv) return text;
  return (
    <div className="rs-tfoot-row">
      {text}
      <button type="button" className="rs-link rs-csv" onClick={csv}>
        <IconDownload size={14} />
        <span>{RESULTS.downloadCsv}</span>
      </button>
    </div>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------
// D2-zoom200: the 720 px reflow (one column; the nav, the Map/Table toggle and the footer links move into the menu).

export function ZoomBar({ f, params, view, onView, scope = null }: { f: Frame; params: RouteParams; view: View; onView: (v: View) => void; scope?: string | null }): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const nav: Array<[string, string | null]> = [
    [SHELL.nav.questions, "/"],
    [resultsLabel(scope, SHELL.nav.results), linkTo("d2", params)],
    [SHELL.nav.rules, linkTo("d5", params)],
    [SHELL.nav.how, linkTo("d6", params)],
    [SHELL.nav.reproduce, linkTo("d7", params)],
  ];
  return (
    <header className="rs-zbar" {...key(f.k("Frame[0]"))}>
      <a className="ps-brand-link" href={withBase("/")} aria-label={SHELL.brand}><Brand figmaKey={f.k("Frame[0]/Brand[0]")} /></a>
      <span className="rs-fill" aria-hidden="true" />
      <button type="button" className="rs-menu" aria-expanded={open} aria-controls="rs-zmenu" aria-label={SHELL.menuLabel} onClick={() => setOpen((o) => !o)}>
        <IconMenu size={24} {...key(f.k("Frame[0]/Icon/menu[0]"))} />
      </button>
      {open ? (
        <div id="rs-zmenu" className="rs-zmenu">
          <nav aria-label={SHELL.mainNav}>
            {nav.map(([label, href]) => (href ? <a key={label} className="ps-nav-item" href={href} aria-current={label === resultsLabel(scope, SHELL.nav.results) ? "page" : undefined}>{label}</a> : null))}
          </nav>
          <div role="group" aria-label={RESULTS.viewLabel} className="rs-zviews">
            <button type="button" className="ps-nav-item" aria-pressed={view === "map"} onClick={() => onView("map")}>{RESULTS.map}</button>
            <button type="button" className="ps-nav-item" aria-pressed={view === "table"} onClick={() => onView("table")}>{RESULTS.table}</button>
          </div>
          <button type="button" className="ps-nav-item" onClick={toggleTheme}>{SHELL.themeLabel}</button>
        </div>
      ) : null}
    </header>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------

type DeskProps = { slug: DeskSlug | ""; result: PageResult<ResultsUnits>; view: View; onView: (v: View) => void; passed: boolean; zoom: boolean; params: RouteParams };

/** The pending page (D2-loading): the frame's skeleton, aria-busy, no number. */
function Pending({ f, params }: { f: Frame; params: RouteParams }): React.JSX.Element {
  const AP = "Body[0]/Answer panel[0]";
  const over = f.at(AP, "number");
  const text = f.at(AP, "run_id");
  const bars: Array<[number, number]> = [[420, 28], [380, 16], [300, 16], [420, 28], [420, 28], [200, 16]];
  return (
    <>
      <Breadcrumb f={f} params={params} run={null} />
      {/* aria-busy marks the pending page; the Vite mode figma leaves it off because the gate harness waits for no [aria-busy=true]
          before its screenshot (render.ts openFrame), which the pending frame state would never reach (TEAM NOTE, harness). */}
      <main id="main" className="rs-body pending" aria-busy={FIGMA ? undefined : true} data-page-state="pending" {...key(f.k("Body[0]"))}>
        <section className="rs-answer" {...key(f.k(AP))}>
          {over ? <p className="t-label-overline rs-over" {...key(over.key)}>{over.value}</p> : null}
          {bars.map(([w, h], i) => <i key={i} className="rs-sk" style={{ width: w, height: h }} {...key(f.k(`${AP}/Rectangle[${i}]`))} />)}
          <p className="t-body-small rs-sec rs-loading" {...key(text?.key)}>{text?.value ?? PENDING_TEXT}</p>
        </section>
        <Canvas f={f} view="map" onView={() => undefined} shell={null} info={null} rows={[]} passed={false} pending />
      </main>
      <Provenance f={f} params={params} run={null} head={undefined} />
    </>
  );
}

export function DeskBody({ slug, result, view, onView, passed, zoom, params }: DeskProps): React.JSX.Element {
  const f = frameOf(slug);
  const { status, announce } = useAnnounce();
  if (slug === "d2-loading" || (!FIGMA && result.status === "pending")) return <Pending f={f} params={params} />;
  const AP = zoom ? "Answer panel[0]" : "Body[0]/Answer panel[0]";
  return (
    <PageState result={result}>
      {([shell, info, methods, figures]) => {
        const rows = rowsOf(shell, figures);
        const caption = zoom ? f.at("") : undefined;
        const mapFirst = FIGMA && !zoom && view === "map" && document.documentElement.hasAttribute("data-study-active");
        const canvas = !zoom && <Canvas f={f} view={view} onView={onView} shell={shell} info={info} rows={rows} passed={passed} />;
        return (
          <>
            {zoom ? null : <Breadcrumb f={f} params={params} run={info} scope={scopeName(shell.places)} />}
            <main id="main" className={zoom ? "rs-zbody" : "rs-body"} {...key(zoom ? undefined : f.k("Body[0]"))}>
              {mapFirst && canvas}
              <AnswerPanel f={f} AP={AP} shell={shell} info={info} methods={methods} params={params} announce={announce} />
              {zoom ? (
                <>
                  <MapHeader f={f} MH="Map header[0]" shell={shell} info={info} rows={rows} passed={passed} zoom />
                  {view === "table" && !FIGMA ? (
                    <div className="rs-ztable">
                      <CountyTable f={f} base="" rows={rows} copy={tableCopy} />
                    </div>
                  ) : null}
                  {caption ? <p className="t-label-caption rs-tert rs-zcap" {...key(caption.key)}>{caption.value}</p> : null}
                </>
              ) : (
                !mapFirst && canvas
              )}
            </main>
            {zoom ? null : <Provenance f={f} params={params} run={info} head={headlineOf(shell)} />}
            {status}
          </>
        );
      }}
    </PageState>
  );
}

export function useView(): [View, (v: View) => void] {
  const [sp, setSp] = useSearchParams();
  const view: View = sp.get("view") === "table" ? "table" : "map";
  return [view, (v) => setSp((p) => { const q = new URLSearchParams(p); q.set("view", v); return q; }, { replace: false })];
}

export function useRouteParams(run_hash: string): RouteParams {
  const { bill, run } = useParams();
  return { run_hash, bill, run };
}

export { DeskBar };
