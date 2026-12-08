// The body of the home page (D1 desktop and M1 phone): hero, the question cards and the audience row, rendered only once the run's
// shell and run units passed the V09 validator (inside PageState). Session F2 made it (WP1). It is its own chunk, fetched while the data
// loads, so the first route ships only the shell (ARCH-18 budget). Figma-mode values come from the later fields (later.ts).
// Session V31-headings: M1Body carries a hidden h2 (HOME.questions) so the phone outline never skips from h1 to h3.
import { lazy, Suspense, useLayoutEffect } from "react";
import { vocabLabel } from "../../api/vocab";
import { scopeName } from "../../content/scope";
import type { StateFigure } from "../../api/figure";
import { FIGMA_ONLY, HOME, TEMPLATES } from "../../content/home";
import { backtestStampKind, backtestText, figuresBacktestState } from "../../data/backtest";
import { BENCHMARK_TITLES, isBenchmark } from "../../data/benchmarks";
import { DemandNote } from "../../data/demand";
import { partialPrefix } from "../../data/partial";
import type { RunUnit, ShellUnit } from "../../data/source";
import { Card } from "../../kit/Card";
import { FuturesStrip } from "../../kit/FuturesStrip";
import { IconArrowRight } from "../../kit/figma-icons/arrow-right";
import { IconCircleSlash } from "../../kit/figma-icons/circle-slash";
import { Seal } from "../../kit/Marks";
import { Stamp, type StampKind } from "../../kit/Stamp";
import { laterNodes } from "../../fixtures/laterField";
import { FRAME_BARS, FRAME_COLUMNS, frameTier } from "./figmaHome";
import { laterAt, type Later } from "./later";
import type { Dest } from "./links";
import { RangeBars, type BarRow } from "./RangeBars";

const FIGMA = import.meta.env.MODE === "figma";
// The map's outlines load only where the map renders (the Vite mode figma today): its own chunk, never in the first route.
const MiniMap = FIGMA ? lazy(() => import("./MiniMap")) : null;

/** "about" numbers: two significant figures from 100 up, grouped (the frame's 9,400 / 3,100 / 17,000 style). */
export function about(n: number): string {
  const a = Math.abs(n);
  if (a < 100) return Math.round(n).toLocaleString("en-US");
  const p = 10 ** (Math.floor(Math.log10(a)) - 1);
  return (Math.round(n / p) * p).toLocaleString("en-US");
}

/** The statewide sentence from the Figure (median and 8-in-10 range), or the vocab "No value" when the Figure has no median. */
export function statewideSentence(f: StateFigure): string {
  if (f.median === null || f.p10 === null || f.p90 === null) return `${vocabLabel("empty_value", "no_value")}: ${f.no_value_reason ?? vocabLabel("source_status", f.source_status)}`;
  return partialPrefix(f) + TEMPLATES.statewide(about(f.median), about(f.p10), about(f.p90));
}

const STAMP_KIND: Record<NonNullable<StateFigure["stamp"]>, StampKind> = {
  backtest_passed: "passed",
  backtest_not_passed: "not-passed",
  builder_response_not_backtested: "not-backtested",
  method_variant_not_backtested: "not-backtested",
};

/** The run's headline Figure: the first state Figure that is not a benchmark scenario. */
export function headline(shell: ShellUnit): StateFigure | undefined {
  // V30 (A2-M2): the default-methods difference Figure only, never a variant or the baseline level Figure.
  return shell.state.find((f) => !isBenchmark(f) && f.side === null && f.methods_ref === shell.methods_ref);
}

/** Benchmark rows from the state Figures (source_status benchmark) plus the bill's own headline, ranked by median (frame order). */
export function benchmarkRows(shell: ShellUnit): BarRow[] {
  const head = headline(shell);
  const rows = shell.state
    .filter((f) => isBenchmark(f) && f.side === null && f.methods_ref === shell.methods_ref && f.median !== null)
    .map((f): BarRow => ({ label: BENCHMARK_TITLES[f.scenario] ?? f.scenario, median: f.median as number, p10: f.p10, p90: f.p90 }));
  if (!rows.length) return [];
  if (head && head.median !== null) rows.push({ label: "This bill", median: head.median, p10: head.p10, p90: head.p90, bill: true });
  return rows.sort((a, b) => b.median - a.median);
}

/** px per unit so the longest bar or range end fits the drawn track (186 px, the frame's longest bar). */
function scaleFor(rows: BarRow[]): number {
  const top = Math.max(0, ...rows.map((r) => Math.max(r.median, r.p90 ?? 0)));
  return top > 0 ? 186 / top : 0;
}

/** Figma mode: the frame's bar lengths, each with the headline Figure's own 8-in-10 spread (p10 and p90 relative to the median). */
function frameRows(labels: string[], widths: number[], head: StateFigure | undefined, bill = -1): BarRow[] {
  const lo = head && head.median ? (head.p10 ?? head.median) / head.median : null;
  const hi = head && head.median ? (head.p90 ?? head.median) / head.median : null;
  return widths.map((w, i) => ({ label: labels[i] ?? "", median: w, p10: lo === null ? null : w * lo, p90: hi === null ? null : w * hi, bill: i === bill }));
}

/** "Open the answer" with its arrow: a link when the destination renders, plain text when the frame draws no link, else nothing. */
function OpenLink({ href, text, k, linkless }: { href: string | null; text: string; k?: string; linkless?: boolean }): React.JSX.Element | null {
  const inner = (
    <>
      <span {...(k ? { "data-figma-key": `${k}/${text}[0]` } : {})}>{text}</span>
      <IconArrowRight size={14} {...(k ? { "data-figma-key": `${k}/Icon/arrow-right[0]` } : {})} />
    </>
  );
  if (href) return <a className="hm-open" href={href} {...(k ? { "data-figma-key": k } : {})}>{inner}</a>;
  if (linkless && FIGMA) return <span className="hm-open" {...(k ? { "data-figma-key": k } : {})}>{inner}</span>;
  return null;
}

/** ARCH-18 focus to the h1 once this body mounts (inline, not PageState's useFocusH1: importing that module from this lazy chunk
 *  makes rolldown split the first route's PageState, Card and Panel into extra chunks, +625 B gz over the ARCH-18 cap). */
function useFocusTitle(): void {
  useLayoutEffect(() => document.querySelector<HTMLHeadingElement>("h1")?.focus(), []);
}

function Txt({ as: Tag = "p", cls, k, children, id }: { as?: "p" | "h1" | "h2" | "h3" | "span" | "div"; cls: string; k?: string; children: React.ReactNode; id?: string }): React.JSX.Element {
  return <Tag className={cls} id={id} {...(k ? { "data-figma-key": k } : {})} {...(Tag === "h1" ? { tabIndex: -1 } : {})}>{children}</Tag>;
}

export type BodyProps = { shell: ShellUnit; info: RunUnit; nodes: Later[]; k: (p: string) => string | undefined; to: (d: Dest) => string | null; fixture: boolean };

function BuilderCard({ head, href }: { head: StateFigure | undefined; href: string | null }): React.JSX.Element | null {
  if (!FIGMA || !document.documentElement.hasAttribute("data-study-active") || !head?.stamp || !href) return null;
  return (
    <section className="study-builder card" aria-labelledby="study-builder-heading">
      <h2 id="study-builder-heading" className="t-heading-h3">Builder response</h2>
      <Stamp kind={STAMP_KIND[head.stamp]}>{vocabLabel("stamp", head.stamp)}</Stamp>
      <OpenLink href={href} text={HOME.openAnswerMap} />
    </section>
  );
}

export function D1Body({ shell, info, nodes, k, to, fixture }: BodyProps): React.JSX.Element {
  // Session V28 (BN-1, ARCH-18): the home h1 renders in this lazy body, after PageState settled, so focus moves here.
  useFocusTitle();
  const head = headline(shell);
  const scope = scopeName(shell.places); // V23 (lead decision 5): a one-county run names its county, never "statewide"
  const at = (parent: string, field?: string) => laterAt(nodes, `d1/${parent}`, field);
  const stampKind = head?.stamp ? STAMP_KIND[head.stamp] : null;
  const stampText = head?.stamp ? vocabLabel("stamp", head.stamp) : null;
  // V30 (LEAD DECISION 2026-11-16): "not passed" only for a backtest that ran; pooled false with no result reads "not run yet".
  const bt = figuresBacktestState(shell.state);
  const baseline = backtestText(bt);
  const H = "Hero[0]/Frame[0]";
  const A = "Hero[0]/This run's answer[0]";
  const Q = "Questions[0]/Frame[1]";
  const overline = at(H, "number");
  const sealOver = at(`${A}/Seal (run check)[0]/Frame[1]`, "run_id");
  const sealDetail = at(`${A}/Seal (run check)[0]/Frame[1]`, "number");
  const answer = at(A, "range");
  const zero = at(`${A}/Futures strip (20 dots)[0]`, "number");
  const runLine = at("Questions[0]/Frame[0]", "run_id");
  const SealIcon = (p: { size?: number }) => <IconCircleSlash {...p} {...(FIGMA ? { "data-figma-key": `d1/${A}/Seal (run check)[0]/Frame[0]/Icon/circle-slash[0]` } : {})} />;
  return (
    <main className="hm-main" id="main">
      <section className="hm-hero" {...(k("Hero[0]") ? { "data-figma-key": k("Hero[0]") } : {})}>
        <div className="hm-hero-text" {...(k(H) ? { "data-figma-key": k(H) } : {})}>
          {overline ? <Txt cls="t-label-overline hm-over" k={overline.key}>{overline.value}</Txt> : null}
          <Txt as="h1" cls="t-display-xl hm-title" k={k(`${H}/${HOME.title}[0]`)}>{HOME.title}</Txt>
          <Txt cls="t-body-lead hm-lead" k={k(`${H}/${HOME.lead}[0]`)}>{HOME.lead}</Txt>
          <div className="hm-stamps" {...(k(`${H}/Frame[0]`) ? { "data-figma-key": k(`${H}/Frame[0]`) } : {})}>
            <Stamp kind={FIGMA ? "not-passed" : backtestStampKind(bt)} figmaKey={k(`${H}/Frame[0]/Stamp[0]`)}>{FIGMA ? vocabLabel("stamp", "backtest_not_passed") : baseline}</Stamp>
            {FIGMA && fixture ? <Stamp kind="illustrative" figmaKey={k(`${H}/Frame[0]/Stamp[1]`)}>{FIGMA_ONLY.illustrative}</Stamp> : null}
            {FIGMA || bt === "not_passed" ? <OpenLink href={null} linkless text={HOME.whyFailed} k={k(`${H}/Frame[0]/Frame[0]`)} /> : null}
          </div>
        </div>
        <section className="hm-answer" aria-labelledby="hm-answer-h" {...(k(A) ? { "data-figma-key": k(A) } : {})}>
          <Seal
            figmaKey={k(`${A}/Seal (run check)[0]`)}
            icon={SealIcon}
            overline={sealOver?.value ?? TEMPLATES.seal(info.run_id)}
            status={FIGMA ? vocabLabel("stamp", "backtest_not_passed") : baseline}
            detail={sealDetail?.value}
          />
          <Txt as="h2" id="hm-answer-h" cls="t-label-overline hm-over" k={k(`${A}/${HOME.answerOverline}[0]`)}>{scope ? `This run's answer · ${scope}` : HOME.answerOverline}</Txt>
          {stampKind && stampText ? <Stamp kind={stampKind} figmaKey={k(`${A}/Stamp[0]`)}>{stampText}</Stamp> : null}
          {answer ? <Txt cls="t-heading-h3 hm-answer-text" k={answer.key}>{answer.value}</Txt> : head ? <p className="t-heading-h3 hm-answer-text">{statewideSentence(head)}</p> : null}
          {!FIGMA && head ? <DemandNote figure={head} /> : null}
          {FIGMA ? <FuturesStrip figmaBoxes figmaKey={k(`${A}/Futures strip (20 dots)[0]`)} columns={FRAME_COLUMNS} zeroLabel={zero?.value} bracketLabel={HOME.bracket} thresholdLabel={HOME.threshold} /> : null}
          <OpenLink href={to("d2")} text={HOME.openAnswerMap} k={k(`${A}/Frame[0]`)} />
        </section>
      </section>

      <BuilderCard head={head} href={to("d2")} />
      <section className="hm-questions" aria-labelledby="hm-q-h" {...(k("Questions[0]") ? { "data-figma-key": k("Questions[0]") } : {})}>
        <div className="hm-q-head" {...(k("Questions[0]/Frame[0]") ? { "data-figma-key": k("Questions[0]/Frame[0]") } : {})}>
          <Txt as="h2" id="hm-q-h" cls="t-heading-h2" k={k(`Questions[0]/Frame[0]/${HOME.questions}[0]`)}>{HOME.questions}</Txt>
          <span className="hm-q-line" aria-hidden="true" />
          {runLine ? <Txt cls="t-mono-small hm-runline" k={runLine.key}>{runLine.value}</Txt> : head ? <p className="t-mono-small hm-runline">{TEMPLATES.futures(info.run_id, head.n_draws.toLocaleString("en-US"))}</p> : null}
        </div>
        <div className="hm-grid" {...(k(Q) ? { "data-figma-key": k(Q) } : {})}>
          <QCard id="statewide" k={k(`${Q}/Card · Statewide[0]`)} overline={scope ?? HOME.cards.statewide.overline} question={at(`${Q}/Card · Statewide[0]`, "number")}
            visual={FIGMA ? <FuturesStrip figmaBoxes scale={0.72} figmaKey={k(`${Q}/Card · Statewide[0]/visual[0]/Futures strip (20 dots)[0]`)} columns={FRAME_COLUMNS} zeroLabel={at(`${Q}/Card · Statewide[0]/visual[0]/Futures strip (20 dots)[0]`, "number")?.value} bracketLabel={HOME.bracket} thresholdLabel={HOME.threshold} /> : null}
            stamp={stampKind && stampText ? { kind: stampKind, text: stampText } : null}
            body={at(`${Q}/Card · Statewide[0]`, "range") ?? (head ? { text: statewideSentence(head) } : null)}
            href={to("d2")} />
          <QCard id="counties" k={k(`${Q}/Card · Counties[0]`)} overline={HOME.cards.counties.overline} question={{ text: HOME.cards.counties.question }}
            visual={FIGMA && MiniMap ? (
              <Suspense fallback={<span aria-busy="true" />}>
                <MiniMap tierOf={frameTier} label={HOME.cards.counties.question} figmaKey={k(`${Q}/Card · Counties[0]/visual[0]/Map/Florida counties[0]`)} />
              </Suspense>
            ) : null}
            stamp={at(`${Q}/Card · Counties[0]/Stamp[0]`, "number") ? { kind: "not-passed", text: (at(`${Q}/Card · Counties[0]/Stamp[0]`, "number") as Later).value } : null}
            body={HOME.cards.counties.body ? { text: HOME.cards.counties.body } : null} href={to("d2b")} />
          <QCard id="rules" k={k(`${Q}/Card · Rules[0]`)} overline={HOME.cards.rules.overline} question={{ text: HOME.cards.rules.question }}
            visual={FIGMA ? <RangeBars rows={frameRows([...FIGMA_ONLY.rules], FRAME_BARS.rules, head)} scale={1} label={HOME.cards.rules.question} figmaKey={k(`${Q}/Card · Rules[0]/visual[0]`)} /> : null}
            stamp={stampKind && stampText ? { kind: stampKind, text: stampText } : null}
            body={FIGMA ? { text: FIGMA_ONLY.rulesBody } : null}
            empty={!FIGMA}
            href={to("d5")} />
          <BenchmarksCard k={k} shell={shell} head={head} at={at} stamp={stampKind && stampText ? { kind: stampKind, text: stampText } : null} href={to("d4")} />
          <QCard id="districts" k={k(`${Q}/Card · Districts[0]`)} overline={HOME.cards.districts.overline} question={{ text: HOME.cards.districts.question }}
            stamp={FIGMA ? { kind: "estimate", text: FIGMA_ONLY.districtsPending } : null}
            body={{ text: HOME.cards.districts.body }} href={null} linkless />
          <QCard id="fees" k={k(`${Q}/Card · Fees[0]`)} overline={HOME.cards.fees.overline} question={{ text: HOME.cards.fees.question }}
            stamp={{ kind: "estimate", text: vocabLabel("source_status", "not_computed") }}
            body={{ text: HOME.cards.fees.body }} href={null} linkless />
          {/* V30 fresh e2e F15: outside the Vite mode figma the card shows only with its link to the note (never an empty card). */}
          {FIGMA || to("d8") ? (
            <QCard id="who" k={k(`${Q}/Card · Who benefits[0]`)} overline={HOME.cards.who.overline} question={{ text: HOME.cards.who.question }}
              visual={FIGMA ? <WhoVisual quote={at(`${Q}/Card · Who benefits[0]/visual[0]`, "clause_text")} cite={at(`${Q}/Card · Who benefits[0]/visual[0]`, "number")} /> : null}
              stamp={FIGMA ? { kind: "estimate", text: FIGMA_ONLY.whoNotModeled } : null}
              body={at(`${Q}/Card · Who benefits[0]`, "clause_text") ?? null} href={to("d8")} />
          ) : null}
          <ReproduceCard k={k(`${Q}/Card · Reproduce[0]`)} cmd={at(`${Q}/Card · Reproduce[0]/Frame[0]`, "number")} lock={at(`${Q}/Card · Reproduce[0]`, "number")} href={to("d7")} />
        </div>
      </section>

      <section className="hm-who" aria-label={HOME.audience[0].overline} {...(k("Who this is for[0]") ? { "data-figma-key": k("Who this is for[0]") } : {})}>
        {HOME.audience.map((a, i) => {
          const fk2 = k(`Who this is for[0]/Frame[${i}]`);
          return (
            <div key={a.overline} className={`hm-aud${i === 2 ? " warn" : ""}`} {...(fk2 ? { "data-figma-key": fk2 } : {})}>
              <Txt as="h3" cls="t-label-overline hm-over" k={fk2 && `${fk2}/${a.overline}[0]`}>{a.overline}</Txt>
              <Txt cls="t-body-small" k={fk2 && `${fk2}/${a.body}[0]`}>{a.body}</Txt>
            </div>
          );
        })}
      </section>
    </main>
  );
}

type QCardProps = {
  id: string;
  k?: string;
  overline: string;
  question: { text?: string; value?: string; key?: string } | undefined;
  visual?: React.ReactNode;
  stamp?: { kind: StampKind; text: string } | null;
  body: { text?: string; value?: string; key?: string } | null | undefined;
  href: string | null;
  linkless?: boolean;
  empty?: boolean;
  short?: boolean;
};

const textOf = (t: { text?: string; value?: string }) => t.value ?? t.text ?? "";

/** One question card: overline, question, an optional visual, stamp and sentence, and the "Open the answer" link. */
function QCard({ id, k, overline, question, visual, stamp, body, href, linkless, empty, short }: QCardProps): React.JSX.Element {
  const qText = question ? textOf(question) : "";
  const qKey = question?.key ?? (k && qText ? `${k}/${qText}[0]` : undefined);
  const bText = body ? textOf(body) : "";
  const bKey = body?.key ?? (k && bText ? `${k}/${bText}[0]` : undefined);
  const district = FIGMA && (id === "districts" || id === "p-districts");
  return (
    <Card as="article" className={`hm-card q-${id}${short ? " short" : ""}`} figmaKey={k}>
      <Txt as="h3" cls="t-label-overline hm-over" k={k && `${k}/${overline}[0]`} id={`hm-${id}`}>{overline}</Txt>
      {qText ? <Txt cls="t-heading-h3" k={qKey}>{qText}</Txt> : null}
      {visual && short ? visual : null}
      {visual && !short ? <div className={`hm-visual v-${id}`} {...(k ? { "data-figma-key": `${k}/visual[0]` } : {})}>{visual}</div> : null}
      {empty ? <Stamp kind="estimate">{vocabLabel("source_status", "not_computed")}</Stamp> : null}
      {stamp ? <Stamp kind={stamp.kind} figmaKey={k && `${k}/Stamp[0]`} data-study-answer={district ? "T4:not_computed" : undefined}>{stamp.text}</Stamp> : null}
      {bText ? <Txt cls="t-body-small hm-body" k={bKey}>{bText}</Txt> : null}
      <OpenLink href={href} linkless={linkless} text={HOME.openAnswer} k={k && `${k}/Frame[0]`} />
    </Card>
  );
}

function BenchmarksCard({ k, shell, head, at, stamp, href }: { k: (p: string) => string | undefined; shell: ShellUnit; head: StateFigure | undefined; at: (parent: string, field?: string) => Later | undefined; stamp: { kind: StampKind; text: string } | null; href: string | null }): React.JSX.Element {
  const Q = "Questions[0]/Frame[1]/Card · Benchmarks[0]";
  let visual: React.ReactNode = null;
  let empty = false;
  if (FIGMA) {
    const l2 = at(`${Q}/visual[0]/Frame[2]`, "number");
    const l3 = at(`${Q}/visual[0]/Frame[3]`, "number");
    const rows = frameRows([...FIGMA_ONLY.benchmarks, l2?.value ?? "", l3?.value ?? ""], FRAME_BARS.benchmarks, head, 2);
    visual = <RangeBars rows={rows} scale={1} label={HOME.cards.benchmarks.question} figmaKey={k(`${Q}/visual[0]`)} labelKeys={[undefined, undefined, l2?.key, l3?.key]} />;
  } else {
    const rows = benchmarkRows(shell);
    if (rows.length) visual = <RangeBars rows={rows} scale={scaleFor(rows)} label={HOME.cards.benchmarks.question} />;
    else empty = true;
  }
  return (
    <QCard id="benchmarks" k={k(Q)} overline={HOME.cards.benchmarks.overline} question={{ text: HOME.cards.benchmarks.question }}
      visual={visual} empty={empty} stamp={visual ? stamp : null} body={visual ? { text: HOME.cards.benchmarks.body } : null} href={href} />
  );
}

function WhoVisual({ quote, cite }: { quote?: Later; cite?: Later }): React.JSX.Element {
  return (
    <figure className="hm-quote">
      {quote ? <blockquote className="t-body-small" {...(quote.key ? { "data-figma-key": quote.key } : {})}>{quote.value}</blockquote> : null}
      {cite ? <figcaption className="t-label-caption" {...(cite.key ? { "data-figma-key": cite.key } : {})}>{cite.value}</figcaption> : null}
    </figure>
  );
}

function ReproduceCard({ k, cmd, lock, href }: { k?: string; cmd?: Later; lock?: Later; href: string | null }): React.JSX.Element {
  const c = HOME.cards.reproduce;
  const body = (
    <>
      <Txt as="h3" cls="t-label-overline hm-over" k={k && `${k}/${c.overline}[0]`}>{c.overline}</Txt>
      {c.question ? <Txt cls="t-heading-h3" k={k && `${k}/${c.question}[0]`}>{c.question}</Txt> : null}
      {!FIGMA && !c.question ? <p className="t-body-small">{c.lead}</p> : null}
      {cmd ? (
        <div className="hm-cmd" {...(k ? { "data-figma-key": `${k}/Frame[0]` } : {})}>
          <code className="t-mono-default" {...(cmd.key ? { "data-figma-key": cmd.key } : {})}>{cmd.value}</code>
        </div>
      ) : null}
      {lock ? <Txt cls="t-body-small" k={lock.key}>{lock.value}</Txt> : null}
    </>
  );
  // The whole card is the drawn link to D7 (links.json source "Card · Reproduce").
  return href ? (
    <a className="hm-repro" href={href} {...(k ? { "data-figma-key": k } : {})}>{body}</a>
  ) : (
    <article className="hm-repro" {...(k ? { "data-figma-key": k } : {})}>{body}</article>
  );
}

export function M1Body({ shell, nodes, k, to, fixture }: BodyProps): React.JSX.Element {
  // Session V28 (BN-1, ARCH-18): the home h1 renders in this lazy body, after PageState settled, so focus moves here.
  useFocusTitle();
  const head = headline(shell);
  const at = (parent: string, field?: string) => laterAt(nodes, `m1/${parent}`, field);
  const S = "Scroll[0]";
  const overline = at(S, "number");
  return (
    <main className="hm-pmain" id="main">
      {overline ? <Txt cls="t-label-overline hm-over" k={overline.key}>{overline.value}</Txt> : null}
      <Txt as="h1" cls="t-display-l hm-ptitle" k={k(`${S}/${HOME.phone.title}[0]`)}>{scopeName(shell.places) ? `What would this bill change for homes in ${scopeName(shell.places)}?` : HOME.phone.title}</Txt>
      <div className="hm-pstamps" {...(k(`${S}/Frame[0]`) ? { "data-figma-key": k(`${S}/Frame[0]`) } : {})}>
        <Stamp kind={FIGMA ? "not-passed" : backtestStampKind(figuresBacktestState(shell.state))} figmaKey={k(`${S}/Frame[0]/Stamp[0]`)}>{FIGMA ? FIGMA_ONLY.baselineShort : backtestText(figuresBacktestState(shell.state))}</Stamp>
        {FIGMA && fixture ? <Stamp kind="illustrative" figmaKey={k(`${S}/Frame[0]/Stamp[1]`)}>{FIGMA_ONLY.illustrativeShort}</Stamp> : null}
      </div>
      {/* V31-headings: M1 has no visible "Questions" heading, so a hidden h2 keeps the outline h1 > h2 > h3 (WCAG 1.3.1) like D1. */}
      <h2 className="sr">{HOME.questions}</h2>
      <QCard id="p-statewide" short k={k(`${S}/Frame[1]`)} overline={scopeName(shell.places) ?? HOME.cards.statewide.overline} question={at(`${S}/Frame[1]`, "number")}
        visual={FIGMA ? <FuturesStrip figmaBoxes scale={0.86} figmaKey={k(`${S}/Frame[1]/Futures strip (20 dots)[0]`)} columns={FRAME_COLUMNS} zeroLabel={at(`${S}/Frame[1]/Futures strip (20 dots)[0]`, "number")?.value} bracketLabel={HOME.bracket} thresholdLabel={HOME.threshold} /> : null}
        body={at(`${S}/Frame[1]`, "range") ?? (head ? { text: statewideSentence(head) } : null)} href={to("m3")} />
      <QCard id="p-counties" short k={k(`${S}/Frame[2]`)} overline={HOME.cards.counties.overline} question={{ text: HOME.cards.counties.question }}
        body={HOME.phone.countiesBody ? { text: HOME.phone.countiesBody } : null} href={to("m3")} />
      <QCard id="p-rules" short k={k(`${S}/Frame[3]`)} overline={HOME.cards.rules.overline} question={{ text: HOME.cards.rules.question }}
        body={FIGMA ? { text: FIGMA_ONLY.rulesBodyShort } : null} empty={!FIGMA} href={to("m3")} />
      <BuilderCard head={head} href={to("d2")} />
      <M1Rest shell={shell} head={head} to={to} />
    </main>
  );
}


/** Session F2r (WCAG 1.4.10, no loss of content at 320 px): the D1 content the M1 frame does not draw, below its three cards and so
 *  below the fold of the M1 scroll region (the frame's viewport shows none of it): the "Open the answer and the map" link, the
 *  Benchmarks, Districts, Fees and Who benefits cards and the Reproduce card, with D1's text, links and accessible names. In the Vite
 *  mode figma the values are D1's later fields with their keys removed, so no M1 layer gains an element the frame does not draw. */
function M1Rest({ shell, head, to }: { shell: ShellUnit; head: StateFigure | undefined; to: (d: Dest) => string | null }): React.JSX.Element {
  const d1 = FIGMA ? laterNodes("d1") : [];
  const at = (parent: string, field?: string): Later | undefined => {
    const l = laterAt(d1, `d1/${parent}`, field);
    return l ? { ...l, key: "" } : undefined;
  };
  const Q = "Questions[0]/Frame[1]";
  const stampKind = head?.stamp ? STAMP_KIND[head.stamp] : null;
  const stampText = head?.stamp ? vocabLabel("stamp", head.stamp) : null;
  const stamp = stampKind && stampText ? { kind: stampKind, text: stampText } : null;
  const bench = FIGMA || benchmarkRows(shell).length > 0;
  return (
    <>
      <p className="hm-pmore"><OpenLink href={to("d2")} text={HOME.openAnswerMap} /></p>
      <QCard id="p-benchmarks" short overline={HOME.cards.benchmarks.overline} question={{ text: HOME.cards.benchmarks.question }}
        empty={!bench} stamp={bench ? stamp : null} body={bench ? { text: HOME.cards.benchmarks.body } : null} href={to("d4")} />
      <QCard id="p-districts" short overline={HOME.cards.districts.overline} question={{ text: HOME.cards.districts.question }}
        stamp={FIGMA ? { kind: "estimate", text: FIGMA_ONLY.districtsPending } : null} body={{ text: HOME.cards.districts.body }} href={null} linkless />
      <QCard id="p-fees" short overline={HOME.cards.fees.overline} question={{ text: HOME.cards.fees.question }}
        stamp={{ kind: "estimate", text: vocabLabel("source_status", "not_computed") }} body={{ text: HOME.cards.fees.body }} href={null} linkless />
      <QCard id="p-who" short overline={HOME.cards.who.overline} question={{ text: HOME.cards.who.question }}
        stamp={FIGMA ? { kind: "estimate", text: FIGMA_ONLY.whoNotModeled } : null} body={at(`${Q}/Card · Who benefits[0]`, "clause_text") ?? null} href={to("d8")} />
      <ReproduceCard cmd={at(`${Q}/Card · Reproduce[0]/Frame[0]`, "number")} lock={at(`${Q}/Card · Reproduce[0]`, "number")} href={to("d7")} />
    </>
  );
}
