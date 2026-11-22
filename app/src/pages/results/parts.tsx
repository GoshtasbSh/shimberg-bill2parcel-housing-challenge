// Shared parts of the Florida results pages (desktop D2 family and phone M2 family): the frame-value helper, the copy/cite/share
// actions with their one polite status region, the sortable county table (D2b, M9), the tier legend and the provenance line.
// Session F3 made it (WP1). In the Vite mode figma every part takes the frame's own values (later fields by node key) and keys; in
// every other build it renders only from validated Figures and leaves out what no Figure carries.
import { useCallback, useRef, useState } from "react";
import { RESULTS, RESULTS_TEMPLATES, tierLabel } from "../../content/results";
import { laterNodes } from "../../fixtures/laterField";
import { IconBook } from "../../kit/figma-icons/book";
import { IconCopy } from "../../kit/figma-icons/copy";
import { IconShare } from "../../kit/figma-icons/share";
import { IconTrace } from "../../kit/figma-icons/trace";
import { TierChip, type Tier } from "../../kit/Marks";
import { isChild, key } from "../public/T";
import { aboutCount, shareOf, sortRows, type Row, type Sort, type SortKey } from "./data";
import { FRAME_RANGE, frameRowTier as frameTierOf } from "./figmaResults";

export const FIGMA = import.meta.env.MODE === "figma";

export type Val = { key?: string; value: string };

/** A frame's keys and later-field values (figma mode only; outside it k() is undefined and every lookup is empty). */
export type Frame = {
  slug: string;
  k: (p: string) => string | undefined;
  /** The later field whose node sits directly under parent (optionally of one field kind). */
  at: (parent: string, field?: string) => Val | undefined;
  /** Every later field directly under parent, in frame order. */
  kids: (parent: string) => Val[];
};

export function frameOf(slug: string): Frame {
  const nodes = FIGMA && slug ? laterNodes(slug) : [];
  const under = (parent: string) => nodes.filter((n) => isChild(n.key, parent ? `${slug}/${parent}` : slug));
  return {
    slug,
    k: (p) => (FIGMA && slug ? `${slug}/${p}` : undefined),
    at: (parent, field) => {
      const n = under(parent).find((x) => field === undefined || x.field === field);
      return n ? { key: n.key, value: n.value } : undefined;
    },
    kids: (parent) => under(parent).map((n) => ({ key: n.key, value: n.value })),
  };
}

/** The text a frame draws at parent (a later field) or the real value, keyed only in figma mode. */
export const pick = (f: Frame, parent: string, real: string | null, field?: string): Val | null => (FIGMA ? (f.at(parent, field) ?? null) : real === null ? null : { value: real });

// -------------------------------------------------------------------------------------------------------------------------------
// Copy sentence, Cite this, Share (RUNBOOK-v3 section 5.0 Actions): client-side only, navigator.clipboard, no backend, no new numbers.

export type ActionKind = "copy" | "cite" | "share" | "why";
/** F3 run 10: a "why" action with no link but an onClick (the phone sheet) is a button that opens the why view (WCAG 1.4.10, 2.1.1). */
type ActionSpec = { kind: ActionKind; href?: string | null; onClick?: () => void };

/** One polite live region per page; announce() sets its text once per click (WCAG 4.1.3), focus stays on the control. */
export function useAnnounce(): { status: React.JSX.Element; announce: (t: string) => void } {
  const [msg, setMsg] = useState("");
  const n = useRef(0);
  const announce = useCallback((t: string) => {
    n.current += 1;
    // A trailing zero-width-free toggle: the same words twice still change the node, so it is read again.
    setMsg(n.current % 2 ? t : `${t}.`);
  }, []);
  return { status: <p role="status" aria-live="polite" className="rs-sr">{msg}</p>, announce };
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

const ICONS = { copy: IconCopy, cite: IconBook, share: IconShare, why: IconTrace } as const;
const ICON_LAYER = { copy: "copy", cite: "book", share: "share", why: "trace" } as const;
const LABEL = { copy: RESULTS.copySentence, cite: RESULTS.citeThis, share: RESULTS.share, why: RESULTS.whyShort } as const;

/** The action row under "What you can say" (and the M2/M10 sheet row): sentence, citation and link copy; "why" is a link. */
export function Actions({ items, base, f, sayRef, cite, announce, className, labels, iconSize = 15 }: { items: ActionSpec[]; base: string; f: Frame; sayRef: React.RefObject<HTMLElement | null>; cite: () => string; announce: (t: string) => void; className?: string; /** Phone frames: another drawn label per action (add-only). */ labels?: Partial<Record<ActionKind, string>>; /** Phone frames draw 16 px icons (add-only). */ iconSize?: number }): React.JSX.Element {
  const run = async (kind: ActionKind): Promise<void> => {
    const text = kind === "copy" ? (sayRef.current?.textContent ?? "") : kind === "cite" ? cite() : window.location.href;
    announce((await copyText(text)) ? RESULTS.copied : RESULTS.copyFailed);
  };
  return (
    <div className={`rs-actions${className ? ` ${className}` : ""}`} {...key(f.k(base))}>
      {items.map((it, i) => {
        const Icon = ICONS[it.kind];
        const p = `${base}/Frame[${i}]`;
        const inner = (
          <>
            <Icon size={iconSize} {...key(f.k(`${p}/Icon/${ICON_LAYER[it.kind]}[0]`))} />
            <span {...key(f.k(`${p}/${labels?.[it.kind] ?? LABEL[it.kind]}[0]`))}>{labels?.[it.kind] ?? LABEL[it.kind]}</span>
          </>
        );
        if (it.kind === "why") {
          // F3 run 10: the phone sheet's why opens the why view; its name holds the visible label (WCAG 2.5.3).
          if (!it.href && it.onClick) return <button key={it.kind} type="button" className="rs-act" aria-label={RESULTS.why} onClick={it.onClick} {...key(f.k(p))}>{inner}</button>;
          if (!it.href && !FIGMA) return null;
          return it.href ? <a key={it.kind} className="rs-act" href={it.href} {...key(f.k(p))}>{inner}</a> : <span key={it.kind} className="rs-act" {...key(f.k(p))}>{inner}</span>;
        }
        return (
          <button key={it.kind} type="button" className="rs-act" onClick={() => void run(it.kind)} {...key(f.k(p))}>
            {inner}
          </button>
        );
      })}
    </div>
  );
}

/** Cite this: a citation built only from fields already on the page. */
export function citation(bill: string, run: string, runHash: string, engine: string, lock: string | null): string {
  return RESULTS_TEMPLATES.cite(bill, run, runHash, engine, lock, typeof window === "undefined" ? "" : window.location.href);
}

// -------------------------------------------------------------------------------------------------------------------------------
// The county table (D2b desktop, M9 phone): a real table, sortable by any column header (client-side, keyboard operable through the
// header buttons, aria-sort on the sorted header), in its own labelled, focusable scroll region (WCAG 1.4.10 exception).

const TIER_CHIP: Record<Row["tier"], Tier | null> = { tier_1: "1", tier_2: "2", tier_3: "3", excluded: "excluded", not_computed: null };

type FrameRow = { name: Val; backtest?: Val; median?: Val; range?: Val; share?: Val; excl?: Val; noValue?: string };

/** Figma mode: the table rows as the frame draws them (later fields under County table[0]/Frame[i]). */
function frameRows(f: Frame, base: string): FrameRow[] {
  const out: FrameRow[] = [];
  for (let i = 1; i < 40; i++) {
    const p = `${base}/Frame[${i}]`;
    const name = f.at(p, "county");
    if (!name) break;
    const own = f.kids(p).filter((v) => v !== name);
    const pct = own.filter((v) => /%$/.test(v.value));
    out.push({
      name,
      backtest: f.at(`${p}/Frame[1]`),
      median: f.at(`${p}/Frame[2]/Median and range[0]`, "number"),
      range: f.at(`${p}/Frame[2]/Median and range[0]`, "range"),
      share: pct.length > 1 ? pct[0] : undefined,
      excl: pct[pct.length - 1],
    });
  }
  return out;
}

const COLS: Array<{ key: SortKey | null; label: string; sub?: string }> = [
  { key: "county", label: RESULTS.cols.county },
  { key: "tier", label: RESULTS.cols.tier },
  { key: "backtest", label: RESULTS.cols.backtest },
  { key: "change", label: RESULTS.cols.change, sub: RESULTS.cols.changeSub },
];

export type TableCopy = { noValue: (r: Row) => string; none: string; notRun: string };

/** The county table. figma: the frame rows (and its six columns); else the Figure rows (four columns: no Figure has a share). */
export function CountyTable({ f, base, rows, copy, phone, tableKey, sort: liftedSort, onSort }: { f: Frame; base: string; rows: Row[]; copy: TableCopy; phone?: boolean; /** V29 LOW 3: a lifted sort (the map listbox follows it); without onSort the table keeps its own. */ sort?: Sort | null; onSort?: (s: Sort | null) => void; /** M9 (add-only): the frame key of the 820 px table itself. */ tableKey?: string }): React.JSX.Element {
  const [ownSort, setOwnSort] = useState<Sort | null>(null);
  const sort = onSort ? (liftedSort ?? null) : ownSort;
  const fr = FIGMA ? frameRows(f, base) : [];
  const shown = sort ? sortRows(rows, sort) : rows;
  // Real data: "% of today" joins only when the run carries today's county Figures (V29 WP3b, D-3.4/D-3.16 amendment).
  const hasShare = !FIGMA && rows.some((r) => r.today != null);
  const cols = FIGMA ? [...COLS, { key: null, label: RESULTS.cols.share }, { key: null, label: RESULTS.cols.excl }] : hasShare ? [...COLS, { key: null, label: RESULTS.cols.share }] : COLS;
  const next = (s: Sort | null, k: SortKey): Sort => (s?.key === k ? { key: k, dir: s.dir === "ascending" ? "descending" : "ascending" } : { key: k, dir: "ascending" });
  const toggle = (k: SortKey): void => (onSort ? onSort(next(sort, k)) : setOwnSort((s) => next(s, k)));
  const H = `${base}/Frame[0]`;
  const n = FIGMA ? fr.length : shown.length;
  return (
    <div className={`rs-table-wrap${phone ? " phone" : ""}`} role="region" aria-label={RESULTS.tableLabel} tabIndex={0}>
      <table className="rs-table" {...key(tableKey)}>
        <thead>
          <tr {...key(f.k(H))}>
            {cols.map((c, i) => {
              const label = c.sub ? `${c.label} ${c.sub}` : c.label;
              const lk = f.k(`${H}/${label}[0]`);
              const aria = sort && c.key === sort.key ? sort.dir : undefined;
              return (
                <th key={c.label} scope="col" className={`c${i}`} aria-sort={aria}>
                  {c.key ? (
                    <button type="button" className="rs-sort" onClick={() => toggle(c.key as SortKey)} aria-label={`${RESULTS.sortHint} ${label}`}>
                      <span {...key(lk)}>{label}</span>
                    </button>
                  ) : (
                    <span {...key(lk)}>{label}</span>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {FIGMA
            ? fr.map((r, i) => <FigmaRow key={r.name.value} f={f} p={`${base}/Frame[${i + 1}]`} r={r} row={rows[i]} copy={copy} last={i === fr.length - 1} phone={phone} />)
            : shown.map((r) => <RealRow key={r.fips} r={r} copy={copy} share={hasShare} />)}
        </tbody>
      </table>
      <span className="rs-sr">{RESULTS_TEMPLATES.showing(n, n)}</span>
    </div>
  );
}

type Bar = { min: number; p10: number; median: number; p90: number; max: number };

/** The Figma Range bar (96 x 6.4): the kit .rb styles, p10 to p90 band and the median tick; one SVG, its label says the range. */
function RangeBar({ min, p10, median, p90, max, figmaKey }: Bar & { figmaKey?: string }): React.JSX.Element {
  const span = max - min || 1;
  const pct = (v: number) => Math.min(100, Math.max(0, ((v - min) / span) * 100));
  const k = (layer?: string) => key(figmaKey ? (layer ? `${figmaKey}/${layer}` : figmaKey) : undefined);
  return (
    <svg className="rb" width={96} height={6.4} aria-hidden="true" {...k()}>
      <rect className="rb-track" x="0" y="2" width="96" height="2.4" {...k("Rectangle[0]")} />
      <rect className="rb-bar" x={(pct(p10) * 96) / 100} y="2" width={((pct(p90) - pct(p10)) * 96) / 100} height="2.4" {...k("p10 to p90[0]")} />
      <rect className="rb-med" x={(pct(median) * 96) / 100} y="0" width="1" height="6.4" {...k("median[0]")} />
    </svg>
  );
}

function ChangeCell({ median, range, figmaKey, bar }: { median: Val; range: Val | null; figmaKey?: string; bar: Bar | null }): React.JSX.Element {
  return (
    <div className="rs-change" {...key(figmaKey)}>
      {bar ? <RangeBar {...bar} figmaKey={figmaKey ? `${figmaKey}/Range bar[0]` : undefined} /> : null}
      <span className="rs-mr" {...key(figmaKey ? `${figmaKey}/Median and range[0]` : undefined)}>
        <span className="rs-med" {...key(median.key)}>{median.value}</span>
        {range ? <span className="rs-rng" {...key(range.key)}>{range.value}</span> : null}
      </span>
    </div>
  );
}

function FigmaRow({ f, p, r, copy, last, phone, row }: { f: Frame; p: string; r: FrameRow; copy: TableCopy; last: boolean; phone?: boolean; row?: Row }): React.JSX.Element {
  const tier = frameTierOf(r.name.value);
  const excluded = tier === "excluded";
  return (
    <tr className={last ? "last" : undefined} data-stamp={row ? tierLabel(row.tier) : undefined} {...key(f.k(p))}>
      <th scope="row" className="c0"><span {...key(r.name.key)}>{r.name.value}</span></th>
      <td className="c1"><span className="rs-chipbox" {...key(f.k(`${p}/Frame[0]`))}><TierChip tier={tier} figmaKey={f.k(`${p}/Frame[0]/Tier chip[0]`)}>{tierLabel(TIER_ID[tier])}</TierChip></span></td>
      <td className="c2"><span className="rs-bt" {...key(f.k(`${p}/Frame[1]`))}><span {...key(r.backtest?.key ?? f.k(`${p}/Frame[1]/${copy.notRun}[0]`))}>{r.backtest?.value ?? copy.notRun}</span></span></td>
      <td className="c3">
        {excluded || !r.median ? (
          <div className="rs-change" {...key(f.k(`${p}/Frame[2]`))}><span className="rs-nov" {...key(f.k(`${p}/Frame[2]/${copy.noValue(row ?? NOVALUE_ROW)}[0]`))}>{copy.noValue(row ?? NOVALUE_ROW)}</span></div>
        ) : (
          <ChangeCell median={r.median} range={r.range ?? null} figmaKey={f.k(`${p}/Frame[2]`)} bar={FRAME_RANGE} />
        )}
      </td>
      {phone ? null : <td className="c4"><span {...key(r.share?.key ?? f.k(`${p}/${copy.none}[0]`))}>{r.share?.value ?? copy.none}</span></td>}
      {phone ? null : <td className="c5"><span className="rs-mono" {...key(r.excl?.key)}>{r.excl?.value}</span></td>}
    </tr>
  );
}

const NOVALUE_ROW: Row = { fips: "", name: "", tier: "excluded", backtest: null, median: null, p10: null, p90: null, noValue: null, residential: null, proxy: null };
const TIER_ID: Record<Tier, Row["tier"]> = { "1": "tier_1", "2": "tier_2", "3": "tier_3", excluded: "excluded" };


function RealRow({ r, copy, share }: { r: Row; copy: TableCopy; share?: boolean }): React.JSX.Element {
  const sc = r.scope ?? "difference";
  const chip = TIER_CHIP[r.tier];
  const has = r.median !== null && r.p10 !== null && r.p90 !== null;
  const lo = Math.min(0, r.p10 ?? 0);
  const hi = Math.max(r.p90 ?? 0, 1);
  return (
    <tr data-fips={r.fips} data-stamp={tierLabel(r.tier)}>
      <th scope="row" className="c0"><span>{r.name}</span></th>
      <td className="c1">{chip ? <TierChip tier={chip}>{tierLabel(r.tier)}</TierChip> : <span>{tierLabel(r.tier)}</span>}</td>
      <td className="c2"><span className="rs-bt">{RESULTS_TEMPLATES.backtest(r.backtest)}</span></td>
      <td className="c3">
        {has ? (
          <ChangeCell
            median={{ value: aboutCount(r.median as number, sc) }}
            range={{ value: RESULTS_TEMPLATES.range(aboutCount(r.p10 as number, sc).replace(/^about /, ""), aboutCount(r.p90 as number, sc).replace(/^about /, "")) }}
            bar={{ min: lo, p10: r.p10 as number, median: r.median as number, p90: r.p90 as number, max: hi }}
          />
        ) : (
          <span className="rs-nov">{copy.noValue(r)}</span>
        )}
      </td>
      {share ? <td className="c4"><span>{shareOf(r) ?? copy.noValue(r)}</span></td> : null}
    </tr>
  );
}

// -------------------------------------------------------------------------------------------------------------------------------

/** "Why this number" link row (D2 answer panel). */
export function WhyLink({ f, base, href }: { f: Frame; base: string; href: string | null }): React.JSX.Element | null {
  if (!href && !FIGMA) return null;
  const inner = (
    <>
      <IconTrace size={16} {...key(f.k(`${base}/Frame[0]/Icon/trace[0]`))} />
      <span {...key(f.k(`${base}/Frame[0]/${RESULTS.why}[0]`))}>{RESULTS.why}</span>
    </>
  );
  return (
    <div className="rs-why" {...key(f.k(base))}>
      {href ? <a className="rs-why-in" href={href} {...key(f.k(`${base}/Frame[0]`))}>{inner}</a> : <span className="rs-why-in" {...key(f.k(`${base}/Frame[0]`))}>{inner}</span>}
    </div>
  );
}
