// The county page "/fl/:bill/:run?geo=county:<fips>": D3 (desktop, with the "Why this number" sheet open), M5 (phone) and the phone
// "Why this number" view (M4, also opened from M5). Session F3 made it (WP2). Every number comes from a validated Figure through the
// DataSource; "What we could not check" is the Figure's cannot_say list (BN-3), never template text. In the Vite mode figma the frame's
// own values come from the design fixture (later fields by node key; cannot_say from the frame's Figure data).
import { useEffect, useId, useRef, useState } from "react";
import { vocabLabel } from "../../api/vocab";
import type { CountyFigure, StateFigure } from "../../api/figure";
import { chanceLine, drillLine } from "../../charts/differenceText";
import { CountyPlaces } from "./PlaceRollup";
import { DifferenceFigure } from "../../charts/DifferenceFigure";
import { RESULTS, RESULTS_COUNTY, RESULTS_TEMPLATES, tierLabel } from "../../content/results";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { combine, PageState, useUnit, type PageResult } from "../../data/PageState";
import type { CountyUnit, RunUnit, ShellUnit } from "../../data/source";
import { designFixture } from "../../fixtures/source";
import { RangeBar } from "../../kit/DataTable";
import { ClauseQuote } from "../../kit/Evidence";
import { IconAlert } from "../../kit/figma-icons/alert";
import { IconArrowRight } from "../../kit/figma-icons/arrow-right";
import { IconCheckCircle } from "../../kit/figma-icons/check-circle";
import { IconChevronRight } from "../../kit/figma-icons/chevron-right";
import { IconDatabase } from "../../kit/figma-icons/database";
import { IconDownload } from "../../kit/figma-icons/download";
import { IconExternal } from "../../kit/figma-icons/external";
import { IconTrace } from "../../kit/figma-icons/trace";
import { IconX } from "../../kit/figma-icons/x";
import { TierChip, type Tier } from "../../kit/Marks";
import { Stamp, type StampKind } from "../../kit/Stamp";
import { PublicDesktopShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { FRAME_COLUMNS } from "../home/figmaHome";
import { linkTo, type RouteParams } from "../home/links";
import { DeskBar, PhoneBar, PhoneNav } from "../public/chrome";
import { key } from "../public/T";
import { about, headlineOf } from "./data";

/** The change phrase of a signed median ("1,700 more" / "1,700 fewer"), so a bill that cuts homes never reads "About -1,700 more". */
const change = (n: number): string => RESULTS_COUNTY.change(about(Math.abs(n)), n < 0);

/** Moves focus when a view opens or closes (round 1 review, WCAG 2.4.3): after every change of `state` but the first render, focus
 *  the element `target(state)` selects. The disclosure chip keeps focus when the D3 sheet opens; closing returns it to the chip. */
function useFocusOn<T>(state: T, target: (s: T) => string | null): void {
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const sel = target(state);
    if (sel) document.querySelector<HTMLElement>(sel)?.focus();
  }, [state]);
}
import { Breadcrumb, EmptyCounties, Provenance } from "./Desk";
import { FRAME_COUNTY, FRAME_RANGE, frameTierClass, type FrameInput } from "./figmaResults";
import { laterNodes } from "../../fixtures/laterField";
import { FIGMA, frameOf, pick, type Frame, type Val } from "./parts";
import { figuresCsv, saveCsv } from "./csv";
import { billTitle } from "../../data/defaultRun";
import { scopeName } from "../../content/scope";
import "./county-page.css";

export type CountyUnits = readonly [ShellUnit, RunUnit, CountyUnit];

/** "county:12001" to "12001"; anything else is no county (the page then shows the not-computed card, no number). */
export function geoFips(geo: string | null): string | null {
  const m = /^county:(\d{5})$/.exec(geo ?? "");
  return m ? m[1] : null;
}

/** The Vite mode figma only: the county the frame draws (its "County · FIPS 12001" later field). The gate fills <fips> in the route
 *  from data fields only, where no FIPS is, so it opens county:00000 (TEAM NOTE, harness); the frame's own county is used instead. */
export function frameFips(): string | null {
  if (!FIGMA) return null;
  return /\b(\d{5})\b/.exec(frameOf("d3").at("Body[0]/Main[0]/Frame[0]/Frame[0]", "fips")?.value ?? "")?.[1] ?? null;
}

/** The shell, run and county units of the route's run, as one PageState result (no county unit is loaded for a bad geo). */
export function useCounty(fips: string | null): { result: PageResult<CountyUnits>; run_hash: string } {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const shell = useUnit(() => src.shell(run_hash), [src, run_hash]);
  const run = useUnit(() => src.run(run_hash), [src, run_hash]);
  const county = useUnit(
    () => (fips ? src.county(run_hash, fips) : Promise.resolve({ status: "ok" as const, ok: true as const, fixture: false, figure: { run_hash, schema_version: "", methods_ref: "", county_fips: "", figures: [] } })),
    [src, run_hash, fips],
  );
  return { result: combine<CountyUnits>(shell, run, county), run_hash };
}

/** BN-3: the "What we could not check" lines are the Figure's cannot_say field; in the Vite mode figma, the frame's Figure data. */
export function cannotSay(slug: string, figure: { cannot_say: readonly string[] } | undefined): Val[] {
  if (FIGMA) return (designFixture(slug)?.data ?? []).filter((d) => d.field === "cannot_say").map((d) => ({ key: d.key, value: d.value }));
  return (figure?.cannot_say ?? []).map((value) => ({ value }));
}

const STAMP_KIND: Record<NonNullable<CountyFigure["stamp"]>, StampKind> = {
  backtest_passed: "passed",
  backtest_not_passed: "not-passed",
  builder_response_not_backtested: "not-backtested",
  method_variant_not_backtested: "not-backtested",
};
const TIER_CHIP: Record<CountyFigure["coverage_tier"], Tier | null> = { tier_1: "1", tier_2: "2", tier_3: "3", excluded: "excluded", not_computed: null };
const CLASS_TIER: Record<string, CountyFigure["coverage_tier"]> = { "tier-1": "tier_1", "tier-2": "tier_2", "tier-3": "tier_3", excluded: "excluded" };
/** The county's coverage tier: the Figure's, or in the Vite mode figma the tier the frame draws for that county. */
const tierOf = (diff: CountyFigure): CountyFigure["coverage_tier"] => (FIGMA ? (CLASS_TIER[frameTierClass(diff.county_fips)] ?? diff.coverage_tier) : diff.coverage_tier);

/** A later field directly under parent whose node name holds brackets (the D3 summary "... five years [1]"), which pick() skips. */
function laterUnder(slug: string, parent: string, field: string): Val | null {
  const pre = `${slug}/${parent}/`;
  const n = FIGMA && slug ? laterNodes(slug).find((x) => x.field === field && x.key.startsWith(pre) && !x.key.slice(pre.length).includes("/")) : undefined;
  return n ? { key: n.key, value: n.value } : null;
}

const has = (f: CountyFigure | undefined): f is CountyFigure & { median: number; p10: number; p90: number } => !!f && f.median !== null && f.p10 !== null && f.p90 !== null;

/** The county's difference Figure and its today level Figure (side "today"), from the county unit. */
function figuresOf(unit: CountyUnit): { diff: CountyFigure | undefined; today: CountyFigure | undefined } {
  return { diff: unit.figures.find((x) => x.side === null), today: unit.figures.find((x) => x.side === "today") };
}

const nameOf = (shell: ShellUnit, fips: string): string | null => shell.places.find((p) => p.kind === "county" && p.fips === fips)?.name ?? null;

/** The backtest stamp of the county header (D3, M5): the frame label in the Vite mode figma, else only when the Figure carries a result. */
function backtestStamp(f: Frame, parent: string, diff: CountyFigure | undefined): { kind: StampKind; label: string } | null {
  if (FIGMA) {
    const v = f.at(parent);
    return v ? { kind: "not-passed", label: v.value } : null;
  }
  const b = diff?.backtest_pass ?? null;
  return b === null ? null : { kind: b ? "passed" : "not-passed", label: RESULTS_TEMPLATES.backtest(b) };
}

function InputStamp({ status, figmaKey }: { status: FrameInput["status"]; figmaKey?: string }): React.JSX.Element {
  return <Stamp kind={status === "found" ? "passed" : "estimate"} figmaKey={figmaKey}>{vocabLabel("source_status", status)}</Stamp>;
}

/** The frame's "Inputs used" rows (the Vite mode figma only: V28 and V30 own the real inputs table). */
function frameInputs(f: Frame, base: string, rows: FrameInput[], first = 1): Array<FrameInput & { p: string; sourceV: Val | null; noteV: Val | null }> {
  return rows.map((r, i) => {
    const p = `${base}/Frame[${i + first}]`;
    const kids = [...f.kids(p)];
    const sourceV = r.source !== null ? { key: f.k(`${p}/${r.source}[0]`), value: r.source } : (kids.shift() ?? null);
    const noteV = r.note !== null ? { key: f.k(`${p}/${r.note}[0]`), value: r.note } : (kids.shift() ?? null);
    return { ...r, p, sourceV, noteV };
  });
}

// -------------------------------------------------------------------------------------------------------------------------------
// The "What we could not check" box (D3 sheet, M4): one paragraph per cannot_say line, 12 px stack (BN-3) on desktop.

function CannotCheck({ f, base, lines, icon, headKey }: { f: Frame; base: string; lines: Val[]; icon: boolean; headKey: string }): React.JSX.Element | null {
  if (!lines.length) return null;
  const head = (
    <h3 className="t-label-default cy-cc-head" {...key(icon ? f.k(`${headKey}/Heading row[0]`) : undefined)}>
      {icon ? <IconAlert size={16} {...key(f.k(`${headKey}/Heading row[0]/Icon/alert[0]`))} /> : null}
      <span {...key(f.k(`${icon ? `${headKey}/Heading row[0]` : headKey}/${RESULTS_COUNTY.cannotCheck}[0]`))}>{RESULTS_COUNTY.cannotCheck}</span>
    </h3>
  );
  return (
    <section className={`cy-cc${icon ? " desk" : ""}`} aria-label={RESULTS_COUNTY.cannotCheck} data-cannot-say="" {...key(f.k(base))}>
      <div className="cy-cc-in">
        {head}
        <div className="cy-cc-list">
          {lines.map((l, i) => <p key={i} className="t-label-caption" {...key(l.key)}>{l.value}</p>)}
        </div>
      </div>
    </section>
  );
}

function Step({ f, base, n, numKey, children }: { f: Frame; base: string; n: Val | null | undefined; numKey: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <li className="cy-step" {...key(f.k(base))}>
      <span className="cy-step-n t-label-default" aria-hidden="true" {...key(f.k(numKey))}><span {...key(n?.key)}>{n?.value}</span></span>
      {children}
    </li>
  );
}

/** The D3 sheet: header with close, the summary line, the four trace steps (figma mode until V30), could-not-check and run_hash. */
function WhySheet({ f, diff, name, run, onClose, id }: { f: Frame; diff: CountyFigure | undefined; name: string | null; run: RunUnit; onClose: () => void; id: string }): React.JSX.Element {
  const W = "Body[0]/Why this number (sheet)[0]";
  const summary = FIGMA ? laterUnder(f.slug, W, "number") : has(diff) && name ? { value: RESULTS_COUNTY.whySummary(change(diff.median), name) } : null;
  const BX = `${W}/Frame[2]/Frame[0]/Frame[0]`;
  const RB = `${W}/Frame[3]/Frame[0]/Frame[0]`;
  const CQ = `${W}/Frame[4]/Frame[0]/Clause quote[0]`;
  const [ruleId, ruleText] = f.kids(RB);
  const showAll = f.at(`${BX}/Frame[3]`);
  const runHash = FIGMA ? designFixture("d3")?.data.find((d) => d.field === "run_hash") : null;
  const hashV = runHash ? { key: runHash.key, value: runHash.value } : { value: RESULTS_COUNTY.runHash(`${run.run_hash.slice(0, 4)}…${run.run_hash.slice(-4)}`) };
  const lines = cannotSay("d3", diff);
  return (
    <aside id={id} className="cy-sheet" aria-labelledby={`${id}-h`} {...key(f.k(W))}>
      <div className="cy-sheet-head" {...key(f.k(`${W}/Frame[0]`))}>
        <IconTrace size={20} {...key(f.k(`${W}/Frame[0]/Icon/trace[0]`))} />
        <h2 id={`${id}-h`} className="t-heading-h2" {...key(f.k(`${W}/Frame[0]/${RESULTS_COUNTY.why}[0]`))}>{RESULTS_COUNTY.why}</h2>
        <span className="cy-fill" aria-hidden="true" />
        <button type="button" className="cy-close" aria-label={RESULTS_COUNTY.close} onClick={onClose} {...key(f.k(`${W}/Frame[0]/Frame[1]`))}>
          <IconX size={16} {...key(f.k(`${W}/Frame[0]/Frame[1]/Icon/x[0]`))} />
        </button>
      </div>
      {summary ? <p className="t-body-small cy-sec" {...key(summary.key)}>{summary.value}</p> : null}
      {!FIGMA && diff && drillLine(diff) ? <p className="t-body-small cy-sec">{drillLine(diff)}</p> : null}
      {FIGMA ? (
        <ol className="cy-steps" aria-label={RESULTS_COUNTY.steps}>
          <Step f={f} base={`${W}/Frame[1]`} n={f.at(`${W}/Frame[1]/step[0]`)} numKey={`${W}/Frame[1]/step[0]`}>
            <div className="cy-step-c" style={{ width: 347 }} {...key(f.k(`${W}/Frame[1]/Frame[0]`))}>
              <p className="t-body-small-strong" {...key(f.k(`${W}/Frame[1]/Frame[0]/${RESULTS_COUNTY.stepEngine}[0]`))}>{RESULTS_COUNTY.stepEngine}</p>
              <p className="t-label-caption cy-sec" {...key(f.at(`${W}/Frame[1]/Frame[0]`)?.key)}>{f.at(`${W}/Frame[1]/Frame[0]`)?.value}</p>
            </div>
          </Step>
          <Step f={f} base={`${W}/Frame[2]`} n={f.at(`${W}/Frame[2]/step[0]`)} numKey={`${W}/Frame[2]/step[0]`}>
            <div className="cy-step-c" style={{ width: 340 }} {...key(f.k(`${W}/Frame[2]/Frame[0]`))}>
              <p className="t-body-small-strong" {...key(f.k(`${W}/Frame[2]/Frame[0]/${RESULTS_COUNTY.stepInputs}[0]`))}>{RESULTS_COUNTY.stepInputs}</p>
              <div className="cy-top" {...key(f.k(BX))}>
                {frameInputs(f, BX, FRAME_COUNTY.topInputs, 0).map((r) => (
                  <div key={r.label} className="cy-top-row" {...key(f.k(r.p))}>
                    <div className="cy-top-t" {...key(f.k(`${r.p}/Frame[0]`))}>
                      <span className="t-label-default" {...key(f.k(`${r.p}/Frame[0]/${r.label}[0]`))}>{r.label}</span>
                      <span className="t-label-caption cy-ter" {...key(r.source !== null ? f.k(`${r.p}/Frame[0]/${r.source}[0]`) : f.at(`${r.p}/Frame[0]`)?.key)}>{r.source ?? f.at(`${r.p}/Frame[0]`)?.value}</span>
                    </div>
                    <InputStamp status={r.status} figmaKey={f.k(`${r.p}/Stamp[0]`)} />
                  </div>
                ))}
                {showAll ? (
                  <span className="cy-link" {...key(f.k(`${BX}/Frame[3]`))}>
                    <span {...key(showAll.key)}>{showAll.value}</span>
                    <IconArrowRight size={14} {...key(f.k(`${BX}/Frame[3]/Icon/arrow-right[0]`))} />
                  </span>
                ) : null}
              </div>
            </div>
          </Step>
          <Step f={f} base={`${W}/Frame[3]`} n={f.at(`${W}/Frame[3]/step[0]`)} numKey={`${W}/Frame[3]/step[0]`}>
            <div className="cy-step-c" style={{ width: 237 }} {...key(f.k(`${W}/Frame[3]/Frame[0]`))}>
              <p className="t-body-small-strong" {...key(f.k(`${W}/Frame[3]/Frame[0]/${RESULTS_COUNTY.stepRule}[0]`))}>{RESULTS_COUNTY.stepRule}</p>
              <div className="cy-rule" {...key(f.k(RB))}>
                <span className="t-mono-small cy-sec" {...key(ruleId?.key)}>{ruleId?.value}</span>
                <span className="t-label-default" {...key(ruleText?.key)}>{ruleText?.value}</span>
              </div>
            </div>
          </Step>
          <Step f={f} base={`${W}/Frame[4]`} n={f.at(`${W}/Frame[4]/step[0]`)} numKey={`${W}/Frame[4]/step[0]`}>
            <div className="cy-step-c" style={{ width: 340 }} {...key(f.k(`${W}/Frame[4]/Frame[0]`))}>
              <p className="t-body-small-strong" {...key(f.k(`${W}/Frame[4]/Frame[0]/${RESULTS_COUNTY.stepWords}[0]`))}>{RESULTS_COUNTY.stepWords}</p>
              <ClauseQuote figmaKey={f.k(CQ)} section={f.at(`${CQ}/Frame[0]/Frame[0]`)?.value ?? ""} source={f.at(`${CQ}/Frame[0]`)?.value ?? ""} quote={f.at(`${CQ}/Frame[1]`)?.value ?? ""} review={RESULTS_COUNTY.review} />
            </div>
          </Step>
        </ol>
      ) : null}
      <CannotCheck f={f} base={`${W}/Frame[5]`} headKey={`${W}/Frame[5]/Frame[0]`} lines={lines} icon />
      <div className="cy-sheet-foot" {...key(f.k(`${W}/Frame[7]`))}>
        <span className="t-mono-small cy-ter" {...key(hashV.key)}>{hashV.value}</span>
        <span className="cy-fill" aria-hidden="true" />
        {FIGMA ? (
          <span className="cy-link" {...key(f.k(`${W}/Frame[7]/Frame[1]`))}>
            <span {...key(f.k(`${W}/Frame[7]/Frame[1]/${RESULTS_COUNTY.getData}[0]`))}>{RESULTS_COUNTY.getData}</span>
            <IconDownload size={14} {...key(f.k(`${W}/Frame[7]/Frame[1]/Icon/download[0]`))} />
          </span>
        ) : null}
      </div>
    </aside>
  );
}

/** The today level card (D3, M5): overline, stamp (desktop), the sentence, the range bar and the D3 backtest mini (figma mode). */
function TodayCard({ f, base, today, phone }: { f: Frame; base: string; today: CountyFigure | undefined; phone: boolean }): React.JSX.Element | null {
  const text = pick(f, base, has(today) ? (phone ? RESULTS_COUNTY.todayPhone : RESULTS_COUNTY.today)(about(today.median), about(today.p10), about(today.p90)) : null, "range");
  if (!text) return null;
  const bar = FIGMA ? FRAME_RANGE : has(today) ? { min: Math.min(0, today.p10), p10: today.p10, median: today.median, p90: today.p90, max: Math.max(today.p90, 1) } : null;
  const BM = `${base}/Backtest mini[0]`;
  const [cap, foot] = f.kids(BM);
  return (
    <section className={`cy-card cy-today${phone ? " phone" : ""}`} aria-label={RESULTS_COUNTY.underToday} {...key(f.k(base))}>
      <h2 className="t-label-overline cy-ter" {...key(f.k(`${base}/${RESULTS_COUNTY.underToday}[0]`))}>{RESULTS_COUNTY.underToday}</h2>
      {!phone && FIGMA ? <Stamp kind="not-passed" figmaKey={f.k(`${base}/Stamp[0]`)}>{vocabLabel("stamp", "backtest_not_passed")}</Stamp> : null}
      {!phone && !FIGMA && today?.stamp ? <Stamp kind={STAMP_KIND[today.stamp]}>{vocabLabel("stamp", today.stamp)}</Stamp> : null}
      <p className={phone ? "t-heading-h3 cy-today-t phone" : "t-heading-h3 cy-today-t"} {...key(text.key)}>{text.value}</p>
      {bar ? <RangeBar {...bar} width={phone ? 312 : 360} height={phone ? 20.8 : 24} figmaKey={f.k(`${base}/Range bar[0]`)} /> : null}
      {FIGMA && !phone ? (
        <div className="cy-bt" {...key(f.k(BM))}>
          <p className="t-label-caption cy-sec" {...key(cap?.key)}>{cap?.value}</p>
          <ol className="cy-bt-cols" {...key(f.k(`${BM}/Frame[0]`))}>
            {FRAME_COUNTY.backtest.map((inRange, i) => {
              const P = `${BM}/Frame[0]/Frame[${i}]`;
              const year = f.at(P);
              const Icon = inRange ? IconCheckCircle : IconX;
              return (
                <li key={i} className={inRange ? "in" : "out"} {...key(f.k(P))}>
                  <span className="cy-bt-bar" aria-hidden="true" {...key(f.k(`${P}/Frame[0]`))}>
                    <i {...key(f.k(`${P}/Frame[0]/Rectangle[0]`))} />
                    <b {...key(f.k(`${P}/Frame[0]/Rectangle[1]`))} />
                  </span>
                  <span className="t-label-caption cy-ter" {...key(year?.key)}>{year?.value}</span>
                  <Icon size={12} {...key(f.k(`${P}/Icon/${inRange ? "check-circle" : "x"}[0]`))} />
                </li>
              );
            })}
          </ol>
          <p className="t-label-caption cy-ter cy-bt-foot" {...key(foot?.key)}>{foot?.value}</p>
        </div>
      ) : null}
    </section>
  );
}

/** "Inputs used" (D3 table, M5 list): the Vite mode figma only until V28 and V30 supply the inputs (no frame value outside it). */
function Inputs({ f, base, name, phone }: { f: Frame; base: string; name: string; phone: boolean }): React.JSX.Element | null {
  if (!FIGMA) return null;
  const title = phone ? { key: f.k(`${base}/Frame[0]/${RESULTS_COUNTY.inputsHere}[0]`), value: RESULTS_COUNTY.inputsHere } : (f.at(`${base}/Frame[0]`, "county") ?? { value: RESULTS_COUNTY.inputsFor(name) });
  const rows = frameInputs(f, base, phone ? FRAME_COUNTY.phoneInputs : FRAME_COUNTY.inputs);
  return (
    <section className={`cy-inputs${phone ? " phone" : ""}`} aria-label={title.value} {...key(f.k(base))}>
      <div className="cy-in-head" {...key(f.k(`${base}/Frame[0]`))}>
        {phone ? null : <IconDatabase size={18} {...key(f.k(`${base}/Frame[0]/Icon/database[0]`))} />}
        <h2 className="t-heading-h3" {...key(title.key)}>{title.value}</h2>
        {phone ? null : (
          <>
            <span className="cy-fill" aria-hidden="true" />
            <span className="cy-link" {...key(f.k(`${base}/Frame[0]/Frame[1]`))}>
              <span {...key(f.k(`${base}/Frame[0]/Frame[1]/${RESULTS_COUNTY.reportCorrection}[0]`))}>{RESULTS_COUNTY.reportCorrection}</span>
              <IconExternal size={14} {...key(f.k(`${base}/Frame[0]/Frame[1]/Icon/external[0]`))} />
            </span>
          </>
        )}
      </div>
      <ul className="cy-in-rows">
        {rows.map((r) => (
          <li key={r.label} className="cy-in-row" {...key(f.k(r.p))}>
            <span className={phone ? "t-body-small cy-in-l" : "t-body-small-strong cy-in-l"} {...key(f.k(`${r.p}/${r.label}[0]`))}>{r.label}</span>
            {phone ? null : <span className="t-body-small cy-sec cy-in-s" {...key(r.sourceV?.key)}>{r.sourceV?.value}</span>}
            <InputStamp status={r.status} figmaKey={f.k(`${r.p}/Stamp[0]`)} />
            {phone ? null : <span className="t-label-caption cy-ter cy-in-n" {...key(r.noteV?.key)}>{r.noteV?.value}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

type CountyProps = { result: PageResult<CountyUnits>; fips: string | null; params: RouteParams };

/** D3: the desktop county page with the why sheet open beside it. */
export function CountyDesk({ result, fips, params }: CountyProps): React.JSX.Element {
  const slug = FIGMA ? "d3" : "";
  const f = frameOf(slug);
  const [open, setOpen] = useState(true);
  const id = useId().replace(/:/g, "");
  useFocusOn(open, (o) => (o ? null : `[aria-controls="${id}-why"]`));
  const shellOf = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  return (
    <PublicDesktopShell figmaKey={slug || undefined} top={<DeskBar slug={slug} current="d2" params={params} shell={shellOf} />}>
      <PageState result={result}>
        {([shell, run, unit]) => {
          const { diff, today } = figuresOf(unit);
          const name = fips ? nameOf(shell, fips) : null;
          const M = "Body[0]/Main[0]";
          const H = `${M}/Frame[0]/Frame[0]`;
          const DF = `${M}/Frame[1]/Figure: ${vocabLabel("terms", "change_in_homes")}[0]`;
          const crumb = pick(f, "Breadcrumb[0]", name, "county");
          const h1 = pick(f, H, name, "county");
          const tier = diff ? tierOf(diff) : null;
          const chip = tier ? TIER_CHIP[tier] : null;
          const stamp = backtestStamp(f, `${H}/Frame[0]/Stamp[0]`, diff);
          const sentence = pick(f, `${DF}/Frame[0]`, has(diff) ? RESULTS_COUNTY.answer(change(diff.median), about(diff.p10), about(diff.p90)) : null, "range");
          const marker = f.at(`${DF}/Frame[0]/Source marker[0]`);
          return (
            <>
              <Breadcrumb f={f} params={params} run={run} last={crumb} scope={scopeName(shell.places)} />
              <div className="cy-body" {...key(f.k("Body[0]"))}>
                <main id="main" className="cy-main" {...key(f.k(M))}>
                  {!fips || !name || !diff ? (
                    <EmptyCounties />
                  ) : (
                    <>
                      <header className="cy-head" {...key(f.k(`${M}/Frame[0]`))}>
                        <div className="cy-head-l" {...key(f.k(H))}>
                          <p className="t-label-overline cy-acc" {...key(pick(f, H, RESULTS_COUNTY.overline(fips), "fips")?.key)}>{pick(f, H, RESULTS_COUNTY.overline(fips), "fips")?.value}</p>
                          <h1 className="t-display-l cy-h1" tabIndex={-1} {...key(h1?.key)}>{h1?.value}</h1>
                          <div className="cy-chips" {...key(f.k(`${H}/Frame[0]`))}>
                            {chip && tier ? <TierChip tier={chip} figmaKey={f.k(`${H}/Frame[0]/Tier chip[0]`)}>{tierLabel(tier)}</TierChip> : null}
                            {stamp ? <Stamp kind={stamp.kind} figmaKey={f.k(`${H}/Frame[0]/Stamp[0]`)}>{stamp.label}</Stamp> : null}
                          </div>
                        </div>
                        {FIGMA ? (
                          <span className="btn secondary m" {...key(f.k(`${M}/Frame[0]/Button[0]`))}><span {...key(f.k(`${M}/Frame[0]/Button[0]/Label[0]`))}>{RESULTS_COUNTY.downloadCsv}</span></span>
                        ) : (
                          // Session V28 (BN-5): the county unit's validated Figures as a client-side CSV (csv.ts), run_hash first.
                          <button type="button" className="btn secondary m" onClick={() => saveCsv(`county-${fips}-${run.run_hash.slice(0, 12)}.csv`, figuresCsv(name, unit.figures, run.run_hash))}>
                            {RESULTS_COUNTY.downloadCsv}
                          </button>
                        )}
                      </header>
                      <div className="cy-figs" {...key(f.k(`${M}/Frame[1]`))}>
                        <DifferenceFigure
                          layout="desk"
                          figmaKey={f.k(DF)}
                          headingId={`${id}-df`}
                          figure={diff}
                          overline={pick(f, DF, RESULTS_COUNTY.changesHere(billTitle(params.bill) ?? ""), "number") ?? { value: RESULTS_COUNTY.changesHere(billTitle(params.bill) ?? "") }}
                          stamp={diff.stamp ? { kind: STAMP_KIND[diff.stamp], label: vocabLabel("stamp", diff.stamp) } : null}
                          sentence={sentence}
                          chance={FIGMA ? null : chanceLine(diff, "county")}
                          marker={marker ? Number(marker.value) : undefined}
                          strip={FIGMA ? { columns: FRAME_COLUMNS, zeroLabel: f.at(`${DF}/Futures strip (20 dots)[0]`)?.value, bracketLabel: RESULTS.bracket, thresholdLabel: RESULTS.threshold } : null}
                          why={{ label: open ? RESULTS_COUNTY.showingWhy : RESULTS_COUNTY.why, expanded: open, onToggle: () => setOpen((o) => !o), controls: `${id}-why` }}
                        />
                        <TodayCard f={f} base={`${M}/Frame[1]/Figure: today level[0]`} today={today} phone={false} />
                      </div>
                      <Inputs f={f} base={`${M}/Inputs used here[0]`} name={name} phone={false} />
                      {FIGMA ? null : <CountyPlaces fips={fips} scenario={diff.scenario} countyName={name} />}
                    </>
                  )}
                </main>
                {open && name && diff ? <WhySheet f={f} diff={diff} name={name} run={run} onClose={() => setOpen(false)} id={`${id}-why`} /> : null}
              </div>
              <Provenance f={f} params={params} run={run} head={headlineOf(shell)} />
            </>
          );
        }}
      </PageState>
    </PublicDesktopShell>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------
// Phone: M5 (county page) and the "Why this number" view (M4, also opened from M5).

/** The phone why view: header with close, the summary line, the trace steps (figma mode until V30), the clause, could-not-check. */
export function WhyPhone({ summary, figure, params: route, shell, onClose }: { summary: Val | null; figure: { cannot_say: readonly string[]; p_gt0?: number | null } | undefined; params: RouteParams; shell: ShellUnit | null; onClose: () => void }): React.JSX.Element {
  // The bottom nav "More" link needs a project id; figma mode uses the frame's design project, as Phone.tsx does.
  const params = FIGMA ? { ...route, id: route.id ?? "design" } : route;
  const slug = FIGMA ? "m4" : "";
  const f = frameOf(slug);
  const S = "Scroll[0]";
  const steps: Array<[string | null, string | null]> = [
    [RESULTS_COUNTY.stepEngineShort, FRAME_COUNTY.m4Engine],
    [FRAME_COUNTY.m4Input, null],
    [null, null],
  ];
  return (
    <div className="rs-ph cy-ph">
      <PublicPhoneShell figmaKey={slug || undefined} scrollKey={f.k(S)} top={<PhoneBar slug={slug} shell={shell} current="d2" params={params} />} nav={<PhoneNav slug={slug} current="results" params={params} />}>
        <main id="main" className="cy-ph-main">
          <div className="cy-ph-whyhead" {...key(f.k(`${S}/Frame[0]`))}>
            <IconTrace size={20} {...key(f.k(`${S}/Frame[0]/Icon/trace[0]`))} />
            <h1 className="t-heading-h2" tabIndex={-1} {...key(f.k(`${S}/Frame[0]/${RESULTS_COUNTY.why}[0]`))}>{RESULTS_COUNTY.why}</h1>
            <span className="cy-fill" aria-hidden="true" />
            <button type="button" className="cy-ph-close" aria-label={RESULTS_COUNTY.close} onClick={onClose}>
              <IconX size={20} {...key(f.k(`${S}/Frame[0]/Icon/x[0]`))} />
            </button>
          </div>
          {summary ? <p className="t-body-small cy-sec" {...key(summary.key)}>{summary.value}</p> : null}
          {!FIGMA && figure && drillLine(figure) ? <p className="t-body-small cy-sec">{drillLine(figure)}</p> : null}
          {FIGMA ? (
            <>
              <ol className="cy-steps phone" aria-label={RESULTS_COUNTY.steps}>
                {steps.map(([title, body], i) => {
                  const P = `${S}/Frame[${i + 1}]`;
                  const later = f.kids(`${P}/Frame[1]`);
                  const t = title !== null ? { key: f.k(`${P}/Frame[1]/${title}[0]`), value: title } : later.shift();
                  const b = body !== null ? { key: f.k(`${P}/Frame[1]/${body}[0]`), value: body } : later.shift();
                  return (
                    <Step key={i} f={f} base={P} n={f.at(`${P}/Frame[0]`)} numKey={`${P}/Frame[0]`}>
                      <div className="cy-step-c phone" {...key(f.k(`${P}/Frame[1]`))}>
                        <p className="t-body-small-strong" {...key(t?.key)}>{t?.value}</p>
                        <p className="t-label-caption cy-sec" {...key(b?.key)}>{b?.value}</p>
                      </div>
                    </Step>
                  );
                })}
              </ol>
              <ClauseQuote figmaKey={f.k(`${S}/Clause quote[0]`)} section={f.at(`${S}/Clause quote[0]/Frame[0]/Frame[0]`)?.value ?? ""} source={f.at(`${S}/Clause quote[0]/Frame[0]`)?.value ?? ""} quote={f.at(`${S}/Clause quote[0]/Frame[1]`)?.value ?? ""} review={RESULTS_COUNTY.review} />
            </>
          ) : null}
          <CannotCheck f={f} base={`${S}/Frame[4]`} headKey={`${S}/Frame[4]`} lines={cannotSay("m4", figure)} icon={false} />
        </main>
      </PublicPhoneShell>
    </div>
  );
}

/** M5: the phone county page; "Why this number" opens the phone why view for the county. */
export function CountyPhone({ result, fips, params: route }: CountyProps): React.JSX.Element {
  const params = FIGMA ? { ...route, id: route.id ?? "design" } : route;
  const [why, setWhy] = useState(false);
  useFocusOn(why, (w) => (w ? ".cy-ph-whyhead h1" : ".cy-ph .df-why"));
  const slug = FIGMA ? "m5" : "";
  const f = frameOf(slug);
  const S = "Scroll[0]";
  const shellOf = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  if (why && result.status === "ok") {
    const [shell, , unit] = result.figure;
    const { diff } = figuresOf(unit);
    const name = fips ? nameOf(shell, fips) : null;
    const m4 = frameOf(FIGMA ? "m4" : "");
    const summary = pick(m4, "Scroll[0]", has(diff) && name ? RESULTS_COUNTY.whySummary(change(diff.median), name) : null, "number");
    return <WhyPhone summary={summary} figure={diff} params={params} shell={shell} onClose={() => setWhy(false)} />;
  }
  const back = linkTo("d2", params);
  const repro = linkTo("d7", params);
  return (
    <div className="rs-ph cy-ph">
      <PublicPhoneShell figmaKey={slug || undefined} scrollKey={f.k(S)} top={<PhoneBar slug={slug} shell={shellOf} current="d2" params={params} />} nav={<PhoneNav slug={slug} current="results" params={params} />}>
        <PageState result={result}>
          {([shell, , unit]) => {
            const { diff, today } = figuresOf(unit);
            const name = fips ? nameOf(shell, fips) : null;
            if (!fips || !name || !diff) return <main id="main" className="cy-ph-main"><EmptyCounties /></main>;
            const h1 = pick(f, S, name, "county");
            const tier = tierOf(diff);
            const chip = TIER_CHIP[tier];
            const stamp = backtestStamp(f, `${S}/Frame[1]/Stamp[0]`, diff);
            const DF = `${S}/Frame[2]`;
            return (
              <main id="main" className="cy-ph-main">
                {back ? (
                  <a className="cy-back" href={back} aria-label={scopeName(shell.places) ? `Back to the ${scopeName(shell.places)} results` : RESULTS_COUNTY.backLabel} {...key(f.k(`${S}/Frame[0]`))}>
                    <IconChevronRight size={16} {...key(f.k(`${S}/Frame[0]/Icon/chevron-right[0]`))} />
                    <span {...key(f.k(`${S}/Frame[0]/${RESULTS_COUNTY.backToFlorida}[0]`))}>{scopeName(shell.places) ?? RESULTS_COUNTY.backToFlorida}</span>
                  </a>
                ) : null}
                <h1 className="t-heading-h1 cy-ph-h1" tabIndex={-1} {...key(h1?.key)}>{h1?.value}</h1>
                <div className="cy-ph-chips" {...key(f.k(`${S}/Frame[1]`))}>
                  {chip ? <TierChip tier={chip} figmaKey={f.k(`${S}/Frame[1]/Tier chip[0]`)}>{tierLabel(tier)}</TierChip> : null}
                  {stamp ? <Stamp kind={stamp.kind} figmaKey={f.k(`${S}/Frame[1]/Stamp[0]`)}>{stamp.label}</Stamp> : null}
                </div>
                <DifferenceFigure
                  layout="phone"
                  figmaKey={f.k(DF)}
                  figure={diff}
                  overline={pick(f, DF, RESULTS_COUNTY.changesHere(billTitle(params.bill) ?? ""), "number") ?? { value: RESULTS_COUNTY.changesHere(billTitle(params.bill) ?? "") }}
                  stamp={diff.stamp ? { kind: STAMP_KIND[diff.stamp], label: diff.stamp === "builder_response_not_backtested" ? vocabLabel("terms", "not_backtested") : vocabLabel("stamp", diff.stamp) } : null}
                  sentence={pick(f, DF, has(diff) ? RESULTS_COUNTY.answerPhone(change(diff.median), about(diff.p10), about(diff.p90)) : null, "range")}
                  chance={FIGMA ? null : chanceLine(diff, "county")}
                  strip={FIGMA ? { columns: FRAME_COLUMNS, zeroLabel: f.at(`${DF}/Futures strip (20 dots)[0]`)?.value, bracketLabel: RESULTS.bracket, thresholdLabel: RESULTS.threshold, scale: 0.88 } : null}
                  why={{ label: RESULTS_COUNTY.why, expanded: false, onToggle: () => setWhy(true) }}
                />
                <TodayCard f={f} base={`${S}/Frame[3]`} today={today} phone />
                <Inputs f={f} base={`${S}/Frame[4]`} name={name} phone />
                {FIGMA || !fips || !name || !diff ? null : <CountyPlaces fips={fips} scenario={diff.scenario} countyName={name} />}
                {/* The D3 footer link (no phone frame draws it): in the tab order, drawn only while it has focus (WCAG 1.4.10 at 320 px; the
                    clip-until-focus pattern of Phone.tsx). */}
                {repro ? (
                  <nav className="rs-ph-links clip" aria-label={RESULTS.sheetLabel}>
                    <a className="rs-act" href={repro}>{RESULTS.reproduce}</a>
                  </nav>
                ) : null}
              </main>
            );
          }}
        </PageState>
      </PublicPhoneShell>
    </div>
  );
}

/** The statewide why view summary (M4 from M3): the headline Figure's median, or the frame line in the Vite mode figma. */
export function stateWhySummary(head: StateFigure | undefined): Val | null {
  const f = frameOf(FIGMA ? "m4" : "");
  return pick(f, "Scroll[0]", head && head.median !== null ? RESULTS_COUNTY.whySummaryState(change(head.median)) : null, "number");
}
