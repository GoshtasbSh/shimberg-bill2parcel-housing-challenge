// The phone Florida results page (480 px or less): M2 (map + sheet peek, first render), M3 (sheet half), M9 (?view=table, sheet full),
// M10 (the passed state) and M16 (pending). Session F3 made it (WP1, phone build). Every number comes from a validated Figure through
// the DataSource; in the Vite mode figma the frame's own values come from the design fixture's later fields by node key. The answer
// sheet is page markup (kit/Sheet.tsx keeps its props): a real handle button cycles peek, half and full; the keyboard opens it to full.
// WP2 (Session F3): the M3 source marker is a button that opens the "Why this number" view (M4, County.tsx WhyPhone); its close
// button returns to the half sheet.
import { backtestStampKind, backtestText, figuresBacktestState } from "../../data/backtest";
import { DemandNote } from "../../data/demand";
import { Suspense, useRef, useState, type ComponentProps } from "react";
import { useSearchParams } from "react-router";
import { vocabLabel } from "../../api/vocab";
import type { StateFigure } from "../../api/figure";
import { RESULTS, RESULTS_PHONE, RESULTS_TEMPLATES } from "../../content/results";
import { SHELL } from "../../content/shell";
import { PageState, PENDING_TEXT, type PageResult } from "../../data/PageState";
import type { RunUnit, ShellUnit } from "../../data/source";
import { FuturesStrip } from "../../kit/FuturesStrip";
import { IconCircleSlash } from "../../kit/figma-icons/circle-slash";
import { IconCopy } from "../../kit/figma-icons/copy";
import { IconMap } from "../../kit/figma-icons/map";
import { IconTable } from "../../kit/figma-icons/table";
import { IconTrace } from "../../kit/figma-icons/trace";
import { Seal, SourceMarker } from "../../kit/Marks";
import { Stamp, type StampKind } from "../../kit/Stamp";
import { BottomNav, PublicPhoneShell } from "../../layout/PhoneShell";
import { FRAME_COLUMNS } from "../home/figmaHome";
import { linkTo, type RouteParams } from "../home/links";
import { PhoneBar, PhoneNav } from "../public/chrome";
import { key } from "../public/T";
import type { MapFill, MapStyle, default as CountyMapT } from "./CountyMap";
import { useCountyMap } from "./mapSlot";
import { OutcomeLegend } from "./OutcomeLegend";
import { PatternLegend } from "./PatternLegend";
import type { Pattern } from "../../map/mapspec";
import { about, gateOf, headlineOf, isPartial, mapClassOf, nameOf, partialPrefix, patternsOf, presentPatterns, rowsOf, sortRows, type ResultsUnits, type Row, type Sort } from "./data";
import { questionOf, tableCopy, type View } from "./Desk";
import { framePassedClass, frameTierClass } from "./figmaResults";
import { FRAME_TEXT } from "./figmaResults";
import { Actions, citation, copyText, CountyTable, FIGMA, frameOf, pick, useAnnounce, type Frame, type TableCopy } from "./parts";
import { stateWhySummary, WhyPhone } from "./County";
import { billTitle } from "../../data/defaultRun";
import { scopeName } from "../../content/scope";
import "./results-phone.css";


export type PhoneProps = { result: PageResult<ResultsUnits>; view: View; onView: (v: View) => void; passed: boolean; pending: boolean; params: RouteParams };

type Snap = "peek" | "half" | "full";
type Slug = "m2" | "m3" | "m9" | "m10" | "m16" | "";

const STAMP_KIND: Record<NonNullable<StateFigure["stamp"]>, StampKind> = {
  backtest_passed: "passed",
  backtest_not_passed: "not-passed",
  builder_response_not_backtested: "not-backtested",
  method_variant_not_backtested: "not-backtested",
};

/** Each frame's map instance box (px, relative to its map container) and its drawn strokes. M2 is fitted inside the 390 px frame
 *  (build condition, final-approval.md:105): the frame draws it 420 px wide at x -5; the build draws it 390 px wide, centred on the
 *  same point (proposed mask, report). */
const MAPS: Record<"m2" | "m3" | "m10" | "m16", { x: number; y: number; w: number; h: number; style: MapStyle }> = {
  m2: { x: 0, y: 74.7, w: 390, h: 381.81, style: { stroke: 0.468, dash: [2.4893, 1.6596] } },
  m3: { x: 50, y: 4, w: 300, h: 293.7, style: { stroke: 0.36, dash: [3, 2] } },
  m10: { x: 0, y: 0, w: 358, h: 350.5, style: { stroke: 0.4296, dash: [1.24884, 0.83256], notPassed: { stroke: 0.34131, dash: [0.85327, 0.85327] } } },
  m16: { x: 0, y: 0, w: 358, h: 350.5, style: { stroke: 1.00695, dash: [2.92717, 1.95145] } },
};
const figmaCopy = (): TableCopy => ({ ...tableCopy, noValue: () => FRAME_TEXT.noValueExcluded });

function PMap({ slug, f, base, classOf, patternsOf: pats, listbox, label, dim, keyCounties }: { slug: "m2" | "m3" | "m10" | "m16"; f: Frame; base: string; classOf: (fips: string) => MapFill; patternsOf?: (fips: string) => Pattern[]; listbox?: ComponentProps<typeof CountyMapT>["listbox"]; label: string; dim?: boolean; keyCounties: boolean }): React.JSX.Element {
  const m = MAPS[slug];
  const k = f.k(`${base}/Map/Florida counties[0]`);
  const CountyMap = useCountyMap();
  return (
    <div className={`rs-pm-box${dim ? " rs-dim" : ""}`} style={{ left: m.x, top: m.y, width: m.w, height: m.h }} {...key(keyCounties ? undefined : k)}>
      {CountyMap ? (
        <Suspense fallback={null}>
          <CountyMap width={m.w} height={m.h} style={m.style} classOf={classOf} patternsOf={pats} listbox={listbox} label={label} figmaKey={keyCounties ? k : undefined} className="rs-pmap" />
        </Suspense>
      ) : null}
    </div>
  );
}

/** The handle: a 40 x 5 bar on a full-width 44 px button. Pointer taps cycle peek, half, full; the keyboard opens to full and closes. */
function Handle({ f, S, snap, onSnap }: { f: Frame; S: string; snap: Snap; onSnap: (s: Snap) => void }): React.JSX.Element {
  const next = (kbd: boolean): Snap => (snap === "full" ? "peek" : kbd ? "full" : snap === "peek" ? "half" : "full");
  return (
    <button
      type="button"
      className="rs-handle"
      aria-label={RESULTS.sheetHandle}
      aria-expanded={snap === "full"}
      aria-controls="rs-sheet"
      onClick={(e) => {
        e.stopPropagation();
        onSnap(next(e.detail === 0));
      }}
      {...key(f.k(`${S}/Frame[0]`))}
    >
      <i aria-hidden="true" {...key(f.k(`${S}/Frame[0]/Rectangle[0]`))} />
    </button>
  );
}

function Sheet({ f, S, snap, onSnap, cls, children }: { f: Frame; S: string; snap: Snap; onSnap: (s: Snap) => void; cls: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <section
      id="rs-sheet"
      className={`rs-sheet ${cls}`}
      aria-label={RESULTS.sheetLabel}
      data-snap={snap}
      onClick={(e) => {
        // A tap on the peek sheet (not on one of its controls) opens it to half, as M2 -> M3 draws it.
        if (snap === "peek" && !(e.target as HTMLElement).closest("button, a")) onSnap("half");
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && snap !== "peek") onSnap("peek");
      }}
      {...key(f.k(S))}
    >
      <Handle f={f} S={S} snap={snap} onSnap={onSnap} />
      {children}
    </section>
  );
}

const sealIcon = (k: string | undefined) =>
  function SealIcon(p: { size?: number }): React.JSX.Element {
    return <IconCircleSlash {...p} {...key(k)} />;
  };

type Ctx = { f: Frame; shell: ShellUnit; info: RunUnit; rows: Row[]; params: RouteParams; announce: (t: string) => void; onWhy: () => void; sort: Sort | null; onSort: (s: Sort | null) => void };

/** The phone answer sentence (M2, M10) and the copy source of Copy sentence on those sheets. */
function useAnswer(f: Frame, S: string, shell: ShellUnit) {
  const head = headlineOf(shell);
  return pick(f, S, head && head.median !== null && head.p10 !== null && head.p90 !== null ? partialPrefix(head) + RESULTS_TEMPLATES.phoneAnswer(about(head.median), about(head.p10), about(head.p90)) : null, "range");
}

function cite({ info, params }: Ctx): () => string {
  return () => citation(billTitle(params.bill) ?? "", info.run_id, info.run_hash, info.engine_version, info.lock_sha?.slice(0, 7) ?? null);
}

/** M2 / M10 peek body: stamps, the sentence and Share, Copy sentence, Why. */
function PeekBody({ c, S, passed }: { c: Ctx; S: string; passed: boolean }): React.JSX.Element {
  const { f, shell, rows } = c;
  const head = headlineOf(shell);
  const ref = useRef<HTMLParagraphElement>(null);
  const answer = useAnswer(f, S, shell);
  const nPassed = rows.filter((r) => r.backtest === true).length;
  // V30 (LEAD DECISION 2026-11-16): "not passed" and "0 of N passed" only for a backtest that ran.
  const bt = figuresBacktestState(shell.state, rows.map((r) => r.backtest));
  const counties = pick(f, `${S}/Stamp[0]`, rows.length ? RESULTS_PHONE.countiesPassed(nPassed, rows.length) : null, "number");
  const st = passed ? 0 : 1;
  return (
    <>
      {passed ? (
        <>
          <h2 className="t-heading-h3 rs-ph-title" {...key(f.k(`${S}/${RESULTS.passedHeader}[0]`))}>{RESULTS.passedHeader}</h2>
          <Seal
            figmaKey={f.k(`${S}/Seal (run check)[0]`)}
            icon={sealIcon(f.k(`${S}/Seal (run check)[0]/Frame[0]/Icon/circle-slash[0]`))}
            overline={FIGMA ? FRAME_TEXT.passedSealOver : RESULTS_TEMPLATES.seal(c.info.run_id)}
            status={FIGMA ? (f.at(`${S}/Seal (run check)[0]/Frame[1]`, "number")?.value ?? "") : backtestText(bt)}
            detail={FIGMA ? FRAME_TEXT.passedSealDetail : undefined}
          />
        </>
      ) : counties ? (
        <Stamp kind={FIGMA ? "not-passed" : backtestStampKind(bt)} figmaKey={f.k(`${S}/Stamp[0]`)} data-study-answer={FIGMA ? "T2:backtest_not_passed" : undefined}>{FIGMA || bt !== "not_run" ? counties.value : backtestText(bt)}</Stamp>
      ) : null}
      {head?.stamp ? <Stamp kind={STAMP_KIND[head.stamp]} figmaKey={f.k(`${S}/Stamp[${st}]`)} data-study-answer={FIGMA && answer ? `T1:${head.source_status}` : undefined}>{vocabLabel("stamp", head.stamp)}</Stamp> : null}
      {isPartial(head) ? <Stamp kind="estimate">{vocabLabel("source_status", "partial")}</Stamp> : null}
      {FIGMA ? <Stamp kind="illustrative" figmaKey={f.k(`${S}/Stamp[${st + 1}]`)}>{passed ? FRAME_TEXT.illustrative : FRAME_TEXT.illustrativeShort}</Stamp> : null}
      {answer ? <p ref={ref} className="t-heading-h3 rs-ph-answer" {...key(answer.key)}>{answer.value}</p> : null}
      {!FIGMA && head ? <DemandNote figure={head} /> : null}
      <Actions items={[{ kind: "share" }, { kind: "copy" }, { kind: "why", href: null, onClick: c.onWhy }]} base={`${S}/Frame[1]`} f={f} sayRef={ref} cite={cite(c)} announce={c.announce} iconSize={16} className={passed ? "rs-ph-act tall" : "rs-ph-act"} />
    </>
  );
}

/** M3 half body: overline, stamp, the sentence with its source, the futures strip, What you can say with Copy. */
function HalfBody({ c, S }: { c: Ctx; S: string }): React.JSX.Element {
  const { f, shell } = c;
  const head = headlineOf(shell);
  const ref = useRef<HTMLParagraphElement>(null);
  const over = pick(f, S, null, "number");
  const answer = pick(f, `${S}/Frame[1]`, head && head.median !== null && head.p10 !== null && head.p90 !== null ? partialPrefix(head) + RESULTS_TEMPLATES.answer(about(head.median), about(head.p10), about(head.p90)) : null, "range");
  const m1 = f.at(`${S}/Frame[1]/Source marker[0]`);
  const zero = f.at(`${S}/Futures strip (20 dots)[0]`);
  const say = pick(f, `${S}/Frame[2]`, head ? [answer?.value, ...head.cannot_say].filter(Boolean).join(" ") : null, "clause_text");
  const copy = async (): Promise<void> => c.announce((await copyText(ref.current?.textContent ?? "")) ? RESULTS.copied : RESULTS.copyFailed);
  return (
    <>
      {over ? <p className="t-label-overline rs-over" {...key(over.key ?? f.k(`${S}/${over.value}[0]`))}>{over.value}</p> : null}
      {head?.stamp ? <Stamp kind={STAMP_KIND[head.stamp]} figmaKey={f.k(`${S}/Stamp[0]`)} data-study-answer={FIGMA && answer ? `T1:${head.source_status}` : undefined}>{vocabLabel("stamp", head.stamp)}</Stamp> : null}
      {isPartial(head) ? <Stamp kind="estimate">{vocabLabel("source_status", "partial")}</Stamp> : null}
      {answer ? (
        <div className="rs-ph-ans" {...key(f.k(`${S}/Frame[1]`))}>
          <p className="t-heading-h2" {...key(answer.key)}>{answer.value}</p>
          {m1 ? (
            <button type="button" className="rs-ph-src" aria-label={RESULTS.why} onClick={c.onWhy}>
              <SourceMarker n={Number(m1.value)} figmaKey={f.k(`${S}/Frame[1]/Source marker[0]`)} />
            </button>
          ) : null}
        </div>
      ) : null}
      {FIGMA ? null : (
        <button type="button" className="rs-act" onClick={c.onWhy}>
          <IconTrace size={14} />
          <span>{RESULTS.why}</span>
        </button>
      )}
      {FIGMA ? <FuturesStrip figmaBoxes scale={0.97} figmaKey={f.k(`${S}/Futures strip (20 dots)[0]`)} columns={FRAME_COLUMNS} zeroLabel={zero?.value} bracketLabel={RESULTS.bracket} thresholdLabel={RESULTS.threshold} /> : null}
      {say ? (
        <div className="rs-ph-say half" {...key(f.k(`${S}/Frame[2]`))}>
          <h2 className="t-label-overline rs-over" {...key(f.k(`${S}/Frame[2]/${RESULTS.whatYouCanSay}[0]`))}>{RESULTS.whatYouCanSay}</h2>
          <p ref={ref} className="t-body-small" {...key(say.key)}>{say.value}</p>
          <button type="button" className="rs-act rs-ph-copy" onClick={() => void copy()} aria-label={RESULTS.copySentence} {...key(f.k(`${S}/Frame[2]/Frame[0]`))}>
            <IconCopy size={14} {...key(f.k(`${S}/Frame[2]/Frame[0]/Icon/copy[0]`))} />
            <span {...key(f.k(`${S}/Frame[2]/Frame[0]/${RESULTS_PHONE.copy}[0]`))}>{RESULTS_PHONE.copy}</span>
          </button>
        </div>
      ) : null}
    </>
  );
}

/** M9 full body: overline, the illustrative stamp, the Map/Table switch, the county table, its foot, What you can say with actions. */
function FullBody({ c, S, view, onView }: { c: Ctx; S: string; view: View; onView: (v: View) => void }): React.JSX.Element {
  const { f, shell, rows } = c;
  const head = headlineOf(shell);
  const ref = useRef<HTMLParagraphElement>(null);
  const over = f.at(S, "number");
  const foot = FIGMA ? f.kids(S).find((v) => v.key !== over?.key) : undefined;
  const say = pick(f, `${S}/What you can say[0]`, head ? [head.median !== null && head.p10 !== null && head.p90 !== null ? partialPrefix(head) + RESULTS_TEMPLATES.answer(about(head.median), about(head.p10), about(head.p90)) : null, ...head.cannot_say].filter(Boolean).join(" ") : null, "clause_text");
  const T = `${S}/Map Table[0]`;
  const R = `${S}/Scroll region · County table[0]`;
  const item = (v: View, i: number, Icon: typeof IconMap, label: string, layer: string) => (
    <button type="button" className="rs-tg" aria-pressed={view === v} onClick={() => onView(v)} {...key(f.k(`${T}/Frame[${i}]`))}>
      <Icon size={15} {...key(f.k(`${T}/Frame[${i}]/Icon/${layer}[0]`))} />
      <span {...key(f.k(`${T}/Frame[${i}]/${label}[0]`))}>{label}</span>
    </button>
  );
  return (
    <>
      {over ? <p className="t-label-overline rs-over rs-ph-w" {...key(over.key)}>{over.value}</p> : null}
      {FIGMA ? <Stamp kind="illustrative" figmaKey={f.k(`${S}/Stamp[0]`)}>{FRAME_TEXT.illustrative}</Stamp> : null}
      <div className="rs-toggle rs-ph-toggle" role="group" aria-label={RESULTS.viewLabel} {...key(f.k(T))}>
        {item("map", 0, IconMap, RESULTS.map, "map")}
        {item("table", 1, IconTable, RESULTS.table, "table")}
      </div>
      {view === "table" ? (
        <>
          <div className="rs-ph-scroll" {...key(f.k(R))}>
            <CountyTable f={f} base={`${R}/County table[0]`} rows={rows} copy={FIGMA ? figmaCopy() : tableCopy} tableKey={f.k(`${R}/County table[0]`)} sort={c.sort} onSort={c.onSort} />
          </div>
          <p className="t-label-caption rs-tert rs-ph-w" {...key(foot?.key)}>{foot?.value ?? RESULTS_TEMPLATES.showing(rows.length, rows.length)}</p>
        </>
      ) : null}
      {say ? (
        <div className="rs-ph-say" {...key(f.k(`${S}/What you can say[0]`))}>
          <h2 className="t-label-overline rs-over" {...key(f.k(`${S}/What you can say[0]/${RESULTS.whatYouCanSay}[0]`))}>{RESULTS.whatYouCanSay}</h2>
          <p ref={ref} className="t-body-small" {...key(say.key)}>{say.value}</p>
          <Actions items={[{ kind: "copy" }, { kind: "cite" }, { kind: "share" }]} base={`${S}/What you can say[0]/Frame[0]`} f={f} sayRef={ref} cite={cite(c)} announce={c.announce} className="rs-ph-act tall" />
        </div>
      ) : null}
    </>
  );
}

/** M16 pending: the map with its header skeleton, the sheet skeleton, no number (aria-busy outside the Vite mode figma only). */
function PendingBody({ f, onSnap }: { f: Frame; onSnap: (s: Snap) => void }): React.JSX.Element {
  const S = "Sheet (peek)[0]";
  const over = f.at(S, "number");
  const text = f.at(S, "run_id");
  const bars: Array<[number, number]> = [[350, 28], [271, 16], [214, 16], [350, 28], [350, 28], [143, 16]];
  return (
    <main id="main" className="rs-ph-flow" aria-busy={FIGMA ? undefined : true} data-page-state="pending">
      <div className="rs-ph-map pending" {...key(f.k("Map[0]"))}>
        <h1 className="t-heading-h3 rs-ph-w2" tabIndex={-1} {...key(f.k(`Map[0]/${RESULTS.mapHeader}[0]`))}>{RESULTS.mapHeader}</h1>
        <i className="rs-sk" style={{ width: 358, height: 16 }} {...key(f.k("Map[0]/Rectangle[0]"))} />
        <i className="rs-sk" style={{ width: 240, height: 16 }} {...key(f.k("Map[0]/Rectangle[1]"))} />
        <div className="rs-ph-mapslot" style={{ height: 350.5 }}>
          <PMap slug="m16" f={f} base="Map[0]" classOf={frameTierClass} label={RESULTS.mapLabel} dim keyCounties />
        </div>
      </div>
      <Sheet f={f} S={S} snap="peek" onSnap={onSnap} cls="flow gap12">
        {over ? <p className="t-label-overline rs-over rs-ph-w" {...key(over.key)}>{over.value}</p> : null}
        {bars.map(([w, h], i) => <i key={i} className="rs-sk" style={{ width: w, height: h }} {...key(f.k(`${S}/Rectangle[${i}]`))} />)}
        <p className="t-body-small rs-sec rs-ph-w" {...key(text?.key)}>{text?.value ?? PENDING_TEXT}</p>
        {FIGMA ? <Stamp kind="illustrative" figmaKey={f.k(`${S}/Stamp[0]`)}>{FRAME_TEXT.illustrative}</Stamp> : null}
      </Sheet>
    </main>
  );
}

const SIGNED = ["loss-3", "loss-2", "loss-1", "zero", "gain-1", "gain-2", "gain-3"] as const;

function PhoneLegend({ f, L }: { f: Frame; L: string }): React.JSX.Element {
  return (
    <div className="rs-ph-legend" {...key(f.k(L))}>
      <h2 className="t-label-overline rs-tert" {...key(f.k(`${L}/${RESULTS.changeLegend}[0]`))}>{RESULTS.changeLegend}</h2>
      <div className="rs-ramp" aria-hidden="true" {...key(f.k(`${L}/Frame[0]`))}>
        {SIGNED.map((s, i) => <i key={s} className={s} {...key(f.k(`${L}/Frame[0]/Rectangle[${i}]`))} />)}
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

const LEGEND: Array<[string, string]> = [["tier-1", RESULTS.legendShort.local], ["tier-2", RESULTS.legendShort.partly], ["tier-3", RESULTS.legendShort.proxy], ["excluded", RESULTS.legendShort.excluded]];

function TierPill({ f }: { f: Frame }): React.JSX.Element {
  const P = "Map[0]/Frame[0]";
  return (
    <ul className="rs-ph-pill" aria-label={RESULTS.coverageTier} {...key(f.k(P))}>
      {LEGEND.map(([cls, label], i) => (
        <li key={cls}>
          <i className={cls} aria-hidden="true" {...key(f.k(`${P}/Rectangle[${i}]`))} />
          <span {...key(f.k(`${P}/${label}[0]`))}>{label}</span>
        </li>
      ))}
    </ul>
  );
}

function Callout({ f, base, dot }: { f: Frame; base: string; dot: string }): React.JSX.Element | null {
  const C = `${base}/Callout Alachua[0]`;
  const name = f.at(C, "county");
  const val = f.at(C, "number");
  if (!name || !val) return null;
  return (
    <>
      <i className="rs-ph-dot" aria-hidden="true" {...key(f.k(dot))} />
      <span className="rs-callout rs-ph-callout" {...key(f.k(C))}>
        <span className="t-label-default" {...key(name.key)}>{name.value}</span>
        <span className="t-label-caption rs-sec" {...key(val.key)}>{val.value}</span>
      </span>
    </>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------

export default function PhonePage({ result, view, onView, passed, pending, params }: PhoneProps): React.JSX.Element {
  // The workbench "More" link needs a project id; figma mode uses the frame's design project, as chrome.tsx does.
  params = FIGMA ? { ...params, id: params.id ?? "design" } : params;
  const [snapState, setSnap] = useState<Snap>("peek");
  const [sp, setSp] = useSearchParams();
  const [sort, setSort] = useState<Sort | null>(null);
  const [why, setWhy] = useState(false);
  const snap: Snap = view === "table" ? "full" : snapState;
  const onSnap = (s: Snap): void => {
    if (view === "table" && s !== "full") onView("map");
    setSnap(s);
  };
  const flow = pending || passed || snap === "full";
  // The full sheet takes the M9 keys in either view (only ?view=table is a frame); the passed state opens to it from the keyboard.
  const slug: Slug = !FIGMA ? "" : pending ? "m16" : snap === "full" ? "m9" : passed ? "m10" : snap === "half" ? "m3" : "m2";
  const f = frameOf(slug);
  const { status, announce } = useAnnounce();
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  const items = [
    { id: "questions" as const, label: SHELL.phoneNav.questions, href: "/", current: false },
    ...([["results", "m2", SHELL.phoneNav.results], ["rules", "m7", SHELL.phoneNav.rules], ["more", "m8", SHELL.phoneNav.more]] as const).map(([id, d, label]) => {
      const href = linkTo(d, params);
      return href ? { id, label, href, current: id === "results" } : null;
    }),
  ];
  const nav = flow ? <PhoneNav slug={slug} current="results" params={params} /> : <BottomNav figmaKey={f.k("Bottom nav[0]")} items={items} label={SHELL.phoneNavLabel} />;
  const body =
    pending || (!FIGMA && result.status === "pending") ? (
      <PendingBody f={f} onSnap={() => undefined} />
    ) : (
      <PageState result={result}>
        {([sh, info, , figures]) => {
          const rows = rowsOf(sh, figures);
          const c: Ctx = { f, shell: sh, info, rows, params, announce, onWhy: () => setWhy(true), sort, onSort: setSort };
          const gate = gateOf(sh, info);
          const classOf = FIGMA ? (passed ? framePassedClass : frameTierClass) : mapClassOf(rows, gate);
          const pats = patternsOf(rows, gate);
          // ARCH-20 keyboard map: options in the M9 table's own order; Enter opens the county page.
          const lb = { order: (sort ? sortRows(rows, sort) : rows).map((r) => r.fips), nameOf: nameOf(rows, gate), onSelect: (fips: string) => setSp({ ...Object.fromEntries(sp), geo: `county:${fips}` }) };
          const h1 = <h1 className="rs-sr" tabIndex={-1}>{questionOf(scopeName(sh.places))}</h1>;
          // The desktop answer panel's links (no phone frame draws them): kept in the tab order, drawn only while one has focus
          // (WCAG 1.4.10 at 320 px; the same clip-until-focus pattern as the phone section menu, F2r).
          // F3 run 10: the full sheet (M9, the table view) draws no why control, so its D9 link joins these (WCAG 1.4.10 at 320 px).
          const links: Array<[string, string | null]> = [[RESULTS.note, linkTo("d8", params)], [RESULTS.compare, linkTo("d4", params)], [RESULTS.reproduce, linkTo("d7", params)], ...(snap === "full" ? [[RESULTS.why, linkTo("d9", params)] as [string, string | null]] : [])];
          const more = links.some(([, h]) => h) ? (
            <nav className="rs-ph-links clip" aria-label={RESULTS.sheetLabel}>
              {links.map(([label, href]) => (href ? <a key={label} className="rs-act" href={href}>{label}</a> : null))}
            </nav>
          ) : null;
          if (passed && snap !== "full") {
            const S = "Sheet (peek)[0]";
            return (
              <main id="main" className="rs-ph-flow">
                {h1}
                <div className="rs-ph-map passed" {...key(f.k("Map[0]"))}>
                  <div className="rs-ph-mapslot" style={{ height: 350.5 }}>
                    <PMap slug="m10" f={f} base="Map[0]" classOf={classOf} label={RESULTS.mapPassedLabel} keyCounties />
                  </div>
                  <PhoneLegend f={f} L="Map[0]/Legend[0]" />
                  <Callout f={f} base="Map[0]" dot="Map[0]/Ellipse[0]" />
                </div>
                <Sheet f={f} S={S} snap="peek" onSnap={onSnap} cls="flow gap8">
                  <PeekBody c={c} S={S} passed />
                </Sheet>
                {more}
              </main>
            );
          }
          if (snap === "full") {
            const S = "Sheet (full)[0]";
            return (
              <main id="main" className="rs-ph-flow">
                {h1}
                <Sheet f={f} S={S} snap="full" onSnap={onSnap} cls="flow gap12 full">
                  <FullBody c={c} S={S} view={view} onView={onView} />
                </Sheet>
                {more}
              </main>
            );
          }
          const half = snap === "half";
          const S = half ? "Sheet (half)[0]" : "Sheet (peek)[0]";
          return (
            <main id="main" className={`rs-ph-view${half ? " half" : ""}`}>
              {h1}
              <div className="rs-ph-vmap" {...key(f.k(half ? "Frame[0]" : "Map[0]"))}>
                <PMap slug={half ? "m3" : "m2"} f={f} base={half ? "Frame[0]" : "Map[0]"} classOf={classOf} patternsOf={FIGMA ? undefined : pats} listbox={FIGMA ? undefined : lb} label={RESULTS.mapLabel} keyCounties={half} />
                {half ? null : <TierPill f={f} />}
                {FIGMA || !gate.pooled ? null : <OutcomeLegend rows={rows} gate={gate} />}
                {FIGMA ? null : <PatternLegend present={presentPatterns(rows, pats)} />}
              </div>
              <Sheet f={f} S={S} snap={snap} onSnap={onSnap} cls={half ? "abs half gap12" : "abs peek gap10"}>
                {half ? <HalfBody c={c} S={S} /> : <PeekBody c={c} S={S} passed={false} />}
              </Sheet>
              {more}
            </main>
          );
        }}
      </PageState>
    );
  if (why && shell) {
    const head = headlineOf(shell);
    return <WhyPhone summary={stateWhySummary(head)} figure={head} params={params} shell={shell} onClose={() => { setWhy(false); setSnap("half"); }} />;
  }
  return (
    <div className={flow ? "rs-ph flow" : "rs-ph"}>
      <PublicPhoneShell flow={flow} figmaKey={slug || undefined} top={<PhoneBar slug={slug} shell={shell} current="d2" params={params} />} nav={nav}>
        {body}
        {status}
      </PublicPhoneShell>
    </div>
  );
}
