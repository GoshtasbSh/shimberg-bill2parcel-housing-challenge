// The "why this result" page "/fl/:bill/:run/why" (D9 desktop; phones get the same blocks in one column, no phone frame): the clause
// ledger, "what this model cannot tell you", the DC-16 methods line, and in the Vite mode figma the DC-15 method checks and DC-10 local
// codes as the frame draws them. Session F3 made it (WP3). Data only through the DataSource: the headline Figure's cannot_say, the run's
// methods map (answers.json, figure.v1.json AnswersFile.methods) and the run unit. The ledger rows are fixture rows (later fields) in
// figma mode only; V30 and V28 WP3 wire the real ledger, method checks and local codes, so outside figma mode the ledger is the
// not-computed card and the other two blocks are not rendered. Every value cell names its source in data-src (the walk tests read it).
import { useMemo } from "react";
import { vocabLabel } from "../../api/vocab";
import { RESULTS_WHY, RESULTS_WHY_TEMPLATES } from "../../content/results";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { combine, PageState, useFocusH1, useUnit, type PageResult } from "../../data/PageState";
import type { LedgerUnit, MethodsUnit, RunUnit, ShellUnit } from "../../data/source";
import { laterNodes } from "../../fixtures/laterField";
import { Stamp } from "../../kit/Stamp";
import { PublicDesktopShell, PublicShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import type { RouteParams } from "../home/links";
import { DeskBar, PhoneBar, PhoneNav } from "../public/chrome";
import { key } from "../public/T";
import { cannotSay } from "./County";
import { headlineOf } from "./data";
import { Breadcrumb, useRouteParams } from "./Desk";
import { scopeName } from "../../content/scope";
import { FRAME_WHY, type StatusKind } from "./figmaWhy";
import { clauseCount, ledgerEntries, statusKind, type LedgerEntry } from "./ledger";
import { FIGMA, frameOf, type Frame, type Val } from "./parts";
import "./results-page.css";
import "./why-page.css";

type WhyUnits = readonly [ShellUnit, RunUnit, MethodsUnit];

/** The shell, run and methods units of the route's run (?run_hash=), as one PageState result. */
function useWhy(): { result: PageResult<WhyUnits>; ledger: PageResult<LedgerUnit>; run_hash: string } {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const shell = useUnit(() => src.shell(run_hash), [src, run_hash]);
  const run = useUnit(() => src.run(run_hash), [src, run_hash]);
  const methods = useUnit(() => src.methods(run_hash), [src, run_hash]);
  const result = useMemo(() => combine<WhyUnits>(shell, run, methods), [shell, run, methods]);
  // V30 (A2-1): the clause ledger loads on its own, so a run without one still shows the page (the ledger card says not computed).
  const ledger = useUnit(() => src.ledger(run_hash), [src, run_hash]);
  return { result, ledger, run_hash };
}

/** DC-16 slot order ("option_rule, demand_ceiling, beta_source"), then any other slot of the run's methods map in map order. */
const DC16_ORDER = ["option_rule", "demand_ceiling", "beta_source"];
export function methodPairs(methods: Readonly<Record<string, string>>): string {
  const slots = [...DC16_ORDER.filter((s) => s in methods), ...Object.keys(methods).filter((s) => !DC16_ORDER.includes(s))];
  return slots.map((s) => `${s} ${methods[s]}`).join(", ");
}

/** A value cell: the text with its key and source (later:<field>, figure:<Def.prop>, copy or placeholder). */
type Cell = { key?: string; value: string; src: string };
const later = (v: Val | undefined, field: string): Cell | null => (v ? { key: v.key, value: v.value, src: `later:${field}` } : null);

const L = "Frame[0]/Frame[1]/Clause ledger (DC-4)[0]";
const A = "Frame[0]/Frame[1]/Frame[0]";
const CANNOT = `${A}/What this model cannot tell you[0]`;
const MC = "Frame[0]/Method checks (DC-15)[0]";
const J = "Frame[0]/Jurisdiction change table (DC-10)[0]";

const LEDGER_COLS = [RESULTS_WHY.colClause, RESULTS_WHY.colCitation, RESULTS_WHY.colProposed, RESULTS_WHY.colVerifier, RESULTS_WHY.colApproved, RESULTS_WHY.colEdited, RESULTS_WHY.colReviewer, RESULTS_WHY.colStatus];
const LOCAL_COLS = [RESULTS_WHY.colJurisdiction, RESULTS_WHY.colZoning, RESULTS_WHY.colField, RESULTS_WHY.colToday, RESULTS_WHY.colBill, RESULTS_WHY.colParcels];

type LedgerRow = { row: number; cells: Cell[]; status: { kind: StatusKind; cell: Cell } | null };

/** The figma-mode ledger rows: each drawn row whose later fields exist (clause, citation, the "0" counts, a modelled status), with the
 *  placeholder letters of the frame between them. A row with no later field renders nothing (no invented row). */
function ledgerRows(f: Frame, byKey: ReadonlyMap<string, { key: string; field: string; value: string }>): LedgerRow[] {
  return FRAME_WHY.ledger.flatMap((r) => {
    const base = `${L}/Frame[${r.row}]`;
    const kids = f.kids(base);
    const [clause, citation] = kids;
    if (!clause || !citation) return [];
    const seen: Record<string, number> = {};
    const counts = r.counts.flatMap((name): Cell[] => {
      const i = (seen[name] = (seen[name] ?? -1) + 1);
      const k = f.k(`${base}/${name}[${i}]`) ?? "";
      const n = byKey.get(k);
      if (n) return [{ key: n.key, value: n.value, src: `later:${n.field}` }];
      return /^[a-z]$/.test(name) ? [{ key: k, value: name, src: "placeholder" }] : [];
    });
    if (counts.length !== r.counts.length) return [];
    const chipKey = f.k(`${base}/Frame[0]`);
    let status: LedgerRow["status"] = null;
    if (r.status === "good") {
      const v = f.at(`${base}/Frame[0]`);
      status = v ? { kind: "good", cell: { key: v.key, value: v.value, src: `later:${byKey.get(v.key ?? "")?.field ?? "number"}` } } : null;
    } else {
      const text = r.status === "warn" ? RESULTS_WHY.humanCheck : RESULTS_WHY.notModelled;
      status = { kind: r.status, cell: { key: chipKey ? `${chipKey}/${text}[0]` : undefined, value: text, src: "copy" } };
    }
    const field = (v: Val) => byKey.get(v.key ?? "")?.field ?? "number";
    return [{ row: r.row, cells: [{ ...clause, src: `later:${field(clause)}` }, { ...citation, src: `later:${field(citation)}` }, ...counts], status }];
  });
}

const CELL_CLS = ["wy-c1", "wy-c2", "wy-c3", "wy-c4", "wy-c5", "wy-c6", "wy-c7", "wy-c8"];

function Ledger({ f, rows }: { f: Frame; rows: LedgerRow[] }): React.JSX.Element {
  const H = `${L}/Frame[1]`;
  return (
    <div className="wy-scroll" role="region" aria-label={RESULTS_WHY.ledgerLabel} tabIndex={0}>
      <div className="wy-table" role="table" aria-label={RESULTS_WHY.ledger}>
        <div role="rowgroup">
          <div className="wy-tr wy-th" role="row" {...key(f.k(H))}>
            {LEDGER_COLS.map((c, i) => (
              <span key={c} className={`${CELL_CLS[i]} t-label-overline wy-ter`} role="columnheader">
                <span {...key(f.k(`${H}/${c}[0]`))}>{c}</span>
              </span>
            ))}
          </div>
        </div>
        <div role="rowgroup">
          {rows.map((r) => {
            const base = `${L}/Frame[${r.row}]`;
            return (
              <div key={r.row} className="wy-tr" role="row" data-row="" {...key(f.k(base))}>
                {r.cells.map((c, i) => (
                  <span key={i} className={`${CELL_CLS[i]}${i === 1 ? " wy-cite t-label-default" : " t-mono-small"}${i === 0 ? " wy-pri" : i > 1 ? " wy-sec" : ""}`} role="cell">
                    <span data-src={c.src} data-study-answer={FIGMA && i === 1 ? "T3:synthetic" : undefined} {...key(c.key)}>{c.value}</span>
                  </span>
                ))}
                <span className={CELL_CLS[7]} role="cell">
                  {r.status ? (
                    <span className={`wy-chip t-label-caption ${r.status.kind === "stamp" ? "gray" : r.status.kind}`} {...key(f.k(`${base}/Frame[0]`))}>
                      <span data-src={r.status.cell.src} {...key(r.status.cell.key)}>{r.status.cell.value}</span>
                    </span>
                  ) : null}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

/** The runtime ledger rows (V30, A2-1): clause, citation, the five counts and the status chip, each cell from the ledger unit. */
function entryRows(entries: readonly LedgerEntry[]): LedgerRow[] {
  const cell = (value: string | number, col: string): Cell => ({ value: String(value), src: `ledger:${col}` });
  return entries.map((e, i) => ({
    row: i + 2,
    cells: [cell(e.clause_id, "clause_id"), cell(e.citation, "citation"), cell(e.rules_proposed, "rules_proposed"), cell(e.rejected_by_verifier, "rejected_by_verifier"), cell(e.approved, "approved"), cell(e.edited, "edited"), cell(e.rejected_by_reviewer, "rejected_by_reviewer")],
    status: { kind: statusKind(e.status), cell: cell(e.status, "status") },
  }));
}

function LedgerCard({ f, rows, count, failed }: { f: Frame; rows: LedgerRow[]; count?: string | null; failed?: boolean }): React.JSX.Element {
  const head = `${L}/Frame[0]/Frame[0]`;
  const foot = `${L}/Frame[10]`;
  return (
    <section className="wy-card wy-ledger" aria-labelledby="wy-ledger-h" {...key(f.k(L))}>
      <div className="wy-lhead">
        <h2 id="wy-ledger-h" className="t-heading-h2 wy-pri" {...key(f.k(`${head}/${RESULTS_WHY.ledger}[0]`))}>{RESULTS_WHY.ledger}</h2>
        {FIGMA ? <p className="t-number-m wy-acc" data-src="placeholder" {...key(f.k(`${head}/${FRAME_WHY.text.xOfN}[0]`))}>{FRAME_WHY.text.xOfN}</p> : count ? <p className="t-number-m wy-acc" data-src="ledger:count">{count}</p> : null}
        {rows.length ? <p className="t-body-small wy-sec" {...key(f.k(`${head}/${RESULTS_WHY.ledgerNote}[0]`))}>{RESULTS_WHY.ledgerNote}</p> : null}
      </div>
      {rows.length ? (
        <>
          <Ledger f={f} rows={rows} />
          {FIGMA ? (
            <div className="wy-lfoot" {...key(f.k(foot))}>
              <p className="t-label-caption wy-ter" {...key(f.k(`${foot}/${FRAME_WHY.text.ledgerFoot}[0]`))}>{FRAME_WHY.text.ledgerFoot}</p>
            </div>
          ) : null}
        </>
      ) : failed ? (
        <p className="t-body-small wy-empty" data-page-state="refused">{RESULTS_WHY_TEMPLATES.ledgerFailed()}</p>
      ) : (
        <p className="t-body-small wy-empty" data-page-state="empty">{RESULTS_WHY_TEMPLATES.ledgerEmpty()}</p>
      )}
    </section>
  );
}

/** "What this model cannot tell you": the headline Figure's cannot_say lines (the design fixture's in figma mode), never template text. */
function CannotTell({ f, lines }: { f: Frame; lines: Val[] }): React.JSX.Element | null {
  if (!lines.length) return null;
  return (
    <section className="wy-cannot" aria-labelledby="wy-cannot-h" {...key(f.k(CANNOT))}>
      <h2 id="wy-cannot-h" className="t-heading-h3" {...key(f.k(`${CANNOT}/${RESULTS_WHY.cannotTell}[0]`))}>{RESULTS_WHY.cannotTell}</h2>
      {lines.map((l, i) => (
        <p key={i} className={/^R-\S+ · /.test(l.value) ? "t-mono-small" : "t-body-small"} data-src="figure:StateFigure.cannot_say" {...key(l.key)}>{l.value}</p>
      ))}
    </section>
  );
}

/** The methods card: "Methods" and the DC-16 line over the run's methods map (the frame's placeholder line in figma mode). */
function Methods({ f, methods }: { f: Frame; methods: MethodsUnit }): React.JSX.Element {
  const M = `${A}/Frame[0]`;
  const line = FIGMA ? FRAME_WHY.text.methodsLine : RESULTS_WHY_TEMPLATES.methodsLine(methodPairs(methods.methods));
  return (
    <section className="wy-card wy-methods" aria-labelledby="wy-methods-h" {...key(f.k(M))}>
      <h2 id="wy-methods-h" className="t-label-overline wy-ter" data-methods-label="" {...key(f.k(`${M}/${RESULTS_WHY.methods}[0]`))}>{RESULTS_WHY.methods}</h2>
      <p className="t-mono-small wy-pri" data-src={FIGMA ? "placeholder" : "figure:AnswersFile.methods"} {...key(f.k(`${M}/${line}[0]`))}>{line}</p>
      <p className="t-label-caption wy-sec" {...key(f.k(`${M}/${RESULTS_WHY.methodsNote}[0]`))}>{RESULTS_WHY.methodsNote}</p>
    </section>
  );
}

/** DC-15 "Method checks" as the frame draws them (figma mode only; V30 builds the real cards from measured runs). */
function Checks({ f }: { f: Frame }): React.JSX.Element | null {
  if (!FIGMA || !FRAME_WHY.checks.length) return null;
  const head = `${MC}/Frame[0]`;
  return (
    <section className="wy-checks" aria-labelledby="wy-checks-h">
      <div className="wy-checks-head">
        <h2 id="wy-checks-h" className="t-heading-h2 wy-pri" {...key(f.k(`${head}/${RESULTS_WHY.checks}[0]`))}>{RESULTS_WHY.checks}</h2>
        <p className="t-body-small wy-sec" {...key(f.k(`${head}/${RESULTS_WHY.checksGloss}[0]`))}>{RESULTS_WHY.checksGloss}</p>
      </div>
      <div className="wy-checks-row">
        {FRAME_WHY.checks.map((c, i) => {
          const C = `${MC}/Frame[1]/Frame[${i}]`;
          const chip = vocabLabel("terms", "method_sensitivity");
          return (
            <article key={i} className="wy-card wy-check" {...key(f.k(C))}>
              <span className="wy-chip t-label-caption acc" {...key(f.k(`${C}/Frame[0]/Frame[0]`))}>
                <span {...key(f.k(`${C}/Frame[0]/Frame[0]/${chip}[0]`))}>{chip}</span>
              </span>
              <Stamp kind="not-backtested" figmaKey={f.k(`${C}/Stamp[0]`)}>{vocabLabel("stamp", "method_variant_not_backtested")}</Stamp>
              <p className="t-mono-default wy-pri" data-src="placeholder" {...key(f.k(`${C}/${c.swap}[0]`))}>{c.swap}</p>
              <p className="t-body-default wy-pri" data-src="placeholder" {...key(f.k(`${C}/${c.sentence}[0]`))}>{c.sentence}</p>
              <p className="t-label-caption wy-sec" data-src="placeholder" {...key(f.k(`${C}/${c.gloss}[0]`))}>{c.gloss}</p>
              <p className="t-label-caption wy-ter" data-src="placeholder" {...key(f.k(`${C}/${c.limit}[0]`))}>{c.limit}</p>
            </article>
          );
        })}
      </div>
    </section>
  );
}

/** DC-10 "What changes in opened local codes" as the frame draws it (figma mode only; V28 WP3 and V30 wire the real rows). */
function LocalCodes({ f }: { f: Frame }): React.JSX.Element | null {
  if (!FIGMA || !FRAME_WHY.local.length) return null;
  const head = `${J}/Frame[0]`;
  const H = `${J}/Frame[1]`;
  const foot = `${J}/Frame[5]`;
  const rows = FRAME_WHY.local.flatMap((r) => {
    const base = `${J}/Frame[${r.row}]`;
    const [zoning, bill] = f.kids(base);
    if (!zoning || !bill) return [];
    const ph = (v: string): Cell => ({ key: f.k(`${base}/${v}[0]`), value: v, src: "placeholder" });
    return [{ base, cells: [ph(r.jurisdiction), later(zoning, "number") as Cell, ph(r.field), ph(r.today), later(bill, "number") as Cell, ph(r.parcels)] }];
  });
  return (
    <section className="wy-card wy-local" aria-labelledby="wy-local-h" {...key(f.k(J))}>
      <div className="wy-local-head">
        <h2 id="wy-local-h" className="t-heading-h3 wy-pri" {...key(f.k(`${head}/${RESULTS_WHY.local}[0]`))}>{RESULTS_WHY.local}</h2>
        <span className="wy-chip t-label-caption gray" {...key(f.k(`${head}/Frame[0]`))}>
          <span {...key(f.k(`${head}/Frame[0]/${RESULTS_WHY.localChip}[0]`))}>{RESULTS_WHY.localChip}</span>
        </span>
      </div>
      <div className="wy-scroll" role="region" aria-label={RESULTS_WHY.localLabel} tabIndex={0}>
        <div className="wy-table wide" role="table" aria-label={RESULTS_WHY.local}>
          <div role="rowgroup">
            <div className="wy-tr wy-th j" role="row" {...key(f.k(H))}>
              {LOCAL_COLS.map((c, i) => (
                <span key={c} className={`wy-j${i + 1} t-label-overline wy-ter`} role="columnheader">
                  <span {...key(f.k(`${H}/${c}[0]`))}>{c}</span>
                </span>
              ))}
            </div>
          </div>
          <div role="rowgroup">
            {rows.map((r) => (
              <div key={r.base} className="wy-tr j" role="row" data-row="" {...key(f.k(r.base))}>
                {r.cells.map((c, i) => (
                  <span key={i} className={`wy-j${i + 1} ${i === 0 ? "t-body-small-strong" : "t-body-small"} ${i === 4 ? "wy-acc" : "wy-pri"}`} role="cell">
                    <span data-src={c.src} {...key(c.key)}>{c.value}</span>
                  </span>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="wy-lfoot j" {...key(f.k(foot))}>
        <p className="t-label-caption wy-ter" {...key(f.k(`${foot}/${FRAME_WHY.text.localFoot.replace(/ {2,}/g, " ")}[0]`))}>{FRAME_WHY.text.localFoot}</p>
      </div>
    </section>
  );
}

/** The page body under the top bar (desktop and phone): breadcrumb, then the D9 blocks in flow layout. */
function Body({ f, params, result, ledger }: { f: Frame; params: RouteParams; result: PageResult<WhyUnits>; ledger: PageResult<LedgerUnit> }): React.JSX.Element {
  const byKey = useMemo(() => new Map((FIGMA && f.slug ? laterNodes(f.slug) : []).map((n) => [n.key, n] as const)), [f.slug]);
  return (
    <PageState result={result}>
      {([shell, run, methods]) => {
        const entries = !FIGMA && (ledger.status === "ok" || ledger.status === "superseded") ? ledgerEntries(ledger.figure.entries) : null;
        const rows = FIGMA ? ledgerRows(f, byKey) : entries ? entryRows(entries) : [];
        const tally = entries && entries.length ? clauseCount(entries) : null;
        const count = tally ? RESULTS_WHY_TEMPLATES.clausesModelled(tally.modelled, tally.n) : null;
        const overline = later(f.at("Frame[0]/Frame[0]", "number"), "number");
        const lines = cannotSay(f.slug, headlineOf(shell));
        return (
          <>
            <Breadcrumb f={f} params={params} run={run} scope={scopeName(shell.places)} last={{ key: f.k(`Breadcrumb[0]/${RESULTS_WHY.crumb}[0]`), value: RESULTS_WHY.crumb }} />
            <main id="main" className="wy-main">
              <header className="wy-head">
                {overline ? <p className="t-label-overline wy-acc" data-src={overline.src} {...key(overline.key)}>{overline.value}</p> : null}
                <h1 className="t-heading-h1 wy-h1" tabIndex={-1} {...key(f.k(`Frame[0]/Frame[0]/${RESULTS_WHY.title}[0]`))}>{RESULTS_WHY.title}</h1>
              </header>
              <div className="wy-row">
                <LedgerCard f={f} rows={rows} count={count} failed={!FIGMA && ledger.status === "refused" && !ledger.absent} />
                <div className="wy-aside">
                  <CannotTell f={f} lines={lines} />
                  <Methods f={f} methods={methods} />
                </div>
              </div>
              <Checks f={f} />
              <LocalCodes f={f} />
            </main>
          </>
        );
      }}
    </PageState>
  );
}

function shellOf(result: PageResult<WhyUnits>): ShellUnit | null {
  return result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
}

function Desk(): React.JSX.Element {
  const { result, ledger, run_hash } = useWhy();
  const params = useRouteParams(run_hash);
  const slug = FIGMA ? "d9" : "";
  const f = frameOf(slug);
  useFocusH1(undefined, result.status);
  return (
    <PublicDesktopShell figmaKey={slug || undefined} top={<DeskBar slug={slug} current="d2" params={params} shell={shellOf(result)} />}>
      <div className="wy-page">
        <Body f={f} params={params} result={result} ledger={ledger} />
      </div>
    </PublicDesktopShell>
  );
}

/** Phones (480 px or less): no D9 phone frame, so the same blocks in one column under the phone bar (reflow only, WCAG 1.4.10); in
 *  figma mode the same D9 fixture rows, so every control the 1280 px page has is reachable here too. */
function Phone(): React.JSX.Element {
  const { result, ledger, run_hash } = useWhy();
  const params = useRouteParams(run_hash);
  useFocusH1(undefined, result.status);
  return (
    <PublicPhoneShell flow top={<PhoneBar slug="" shell={shellOf(result)} current="d2" params={params} />} nav={<PhoneNav slug="" current="results" params={params} />}>
      <div className="wy-page phone">
        <Body f={frameOf(FIGMA ? "d9" : "")} params={params} result={result} ledger={ledger} />
      </div>
    </PublicPhoneShell>
  );
}

export default function WhyPage(): React.JSX.Element {
  return <PublicShell desktop={() => <Desk />} phone={() => <Phone />} />;
}
