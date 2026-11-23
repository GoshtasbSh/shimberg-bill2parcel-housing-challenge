// W4 Data and methods, Layers tab only (/workbench/projects/:id/data?tab=layers): every data layer from GET /api/layers with its source
// (the source_url host, never an invented publisher), version (the snapshot date), the steps that use it and the registry's own status
// word with its problem and known limits. The switches show state only: variant runs exist (CLI and API, V25b), with no button here.
// Session V28b made it (WP2a; lead Q5 and W4-1 to W4-4, 2026-11-22); figma mode draws the frame's texts, rows and the pending variant
// card from the design fixture, and live mode never shows a Create variant run or Add a layer button.
import { useId, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import type { LayerOut } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { Stamp, type StampKind } from "../kit/Stamp";
import { designTexts, FIGMA, keyer, useApi, useLoad } from "./client";
import { DATA, DATA_FIGMA, NAV, PARCEL } from "./copy";
import { sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor } from "./Shell";
import { ErrorBox, ErrorState, Pending } from "./states";
import "./workbench.css";

const FRAME = "w4";
const C = "Main[0]/Content[0]";
const HEAD = `${C}/Frame[0]/Frame[0]`;
const TABS = `${HEAD}/Frame[0]/Tabs[0]`;
const TABLE = `${C}/Frame[0]/Frame[1]`;
const SIDE = `${C}/Frame[1]`;
type K = (p?: string) => string | undefined;

// The frame's stamp words and the registry statuses (registry.py Status), each drawn with one of the kit's stamp kinds.
const FIGMA_KIND: Record<string, StampKind> = { found: "passed", [PARCEL.proxy]: "proxy", estimate: "estimate", [DATA_FIGMA.notComputed]: "not-backtested" };
const LIVE_KIND: Record<string, StampKind> = {
  connected: "passed",
  partial: "estimate",
  stale: "estimate",
  proposed: "not-backtested",
  missing: "not-passed",
  invalid: "not-passed",
};
const ACTIVE = new Set(["connected", "partial", "stale"]);

type Text = { value: string; key?: string };
type Row = { id: string; key?: string; on: boolean; name: Text; source: Text; version: Text; usedBy: Text; status: string; kind: StampKind; problem: string | null; limits: string[] };

function host(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).host || null;
  } catch {
    return null;
  }
}
const stepName = (s: string) => {
  const t = s.replace(/[_-]/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

function liveRow(l: LayerOut): Row {
  return {
    id: l.id,
    on: ACTIVE.has(l.status) && l.has_data,
    name: { value: l.name },
    source: { value: host(l.source_url) ?? DATA.noSource },
    version: { value: l.snapshot ? DATA.fetched(l.snapshot.date) : DATA.notFetched },
    usedBy: { value: l.steps.map(stepName).join(", ") },
    status: l.status,
    kind: LIVE_KIND[l.status] ?? "not-passed",
    problem: l.problem ?? null,
    limits: l.known_limits,
  };
}

/** The frame's nine rows (Frame[1] to Frame[9] of the table): literal cells from DATA_FIGMA keyed by their text, null cells from the
 *  design fixture's data texts of that row in node order (figma mode only). */
function figmaRows(): Row[] {
  return DATA_FIGMA.rows.map((cells, i) => {
    const key = `${TABLE}/Frame[${i + 1}]`;
    const data = designTexts(FRAME, key);
    let next = 0;
    const t = (value: string | null): Text => (value === null ? (data[next++] ?? { value: "" }) : { value, key: `${key}/${value}[0]` });
    const [name, source, version, usedBy, label] = cells;
    return {
      id: String(i + 1),
      key,
      on: label !== DATA_FIGMA.notComputed,
      name: t(name),
      source: t(source),
      version: t(version),
      usedBy: t(usedBy),
      status: label,
      kind: FIGMA_KIND[label] ?? "passed",
      problem: null,
      limits: [],
    };
  });
}

export default function DataPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const load = useProjectData(id);
  const k = keyer(FRAME);
  if (load.state !== "ready") {
    return (
      <Shell frame={FRAME} active="data" project={null} side={{}} title={NAV.data} tray={trayFor(null)}>
        {load.state === "pending" ? <Pending /> : <ErrorState error={load.error} />}
      </Shell>
    );
  }
  const d = load.data;
  return (
    <Shell frame={FRAME} active="data" project={d.project} side={sideState(d)} title={NAV.data} tray={trayFor(d.jobs)} contentClass="wb-data">
      <Data k={k} />
    </Shell>
  );
}

function Data({ k }: { k: K }): React.JSX.Element {
  const [params, setParams] = useSearchParams();
  const tab = !FIGMA && params.get("tab") === "methods" ? "methods" : "layers";
  const base = useId();
  const pick = (t: "layers" | "methods") => setParams((p) => { p.set("tab", t); return p; }, { replace: true });
  const intro = `${HEAD}/Frame[0]`;
  const title: Text = { value: DATA.title, key: `${intro}/${DATA.title}[0]` };
  const lede: Text = { value: DATA.lede, key: `${intro}/${DATA.lede}[0]` };
  const tabText = (i: number, label: string): Text => ({ value: label, key: `${TABS}/Frame[${i}]/${label}[0]` });
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = tab === "layers" ? "methods" : "layers";
    pick(next);
    document.getElementById(`${base}-${next}`)?.focus();
  };
  const tabs: Array<["layers" | "methods", Text]> = [["layers", tabText(0, DATA.layers)], ["methods", tabText(1, DATA.methods)]];
  return (
    <>
      <div className="wdl-main" {...fk(k(`${C}/Frame[0]`))}>
        <div className="wdl-head" {...fk(k(HEAD))}>
          <div className="wdl-intro" {...fk(k(`${HEAD}/Frame[0]`))}>
            <h1 className="wb-h1" {...fk(k(title.key))}>{title.value}</h1>
            <p className="wdl-lede" {...fk(k(lede.key))}>{lede.value}</p>
            <div className="wdl-tabs" role="tablist" aria-label={DATA.tabs} {...fk(k(TABS))}>
              {tabs.map(([t, text], i) => (
                <button
                  key={t}
                  id={`${base}-${t}`}
                  type="button"
                  role="tab"
                  className={`wdl-tab${tab === t ? " on" : ""}`}
                  aria-selected={tab === t}
                  aria-controls={`${base}-panel`}
                  tabIndex={tab === t ? 0 : -1}
                  onClick={() => pick(t)}
                  onKeyDown={onKey}
                  {...fk(k(`${TABS}/Frame[${i}]`))}
                >
                  <span {...fk(k(text.key))}>{text.value}</span>
                </button>
              ))}
            </div>
          </div>
          {FIGMA ? (
            <span className="wdl-add" {...fk(k(`${HEAD}/Button[0]`))}><span {...fk(k(`${HEAD}/Button[0]/Label[0]`))}>{DATA_FIGMA.add}</span></span>
          ) : null}
        </div>
        <div id={`${base}-panel`} role="tabpanel" aria-labelledby={`${base}-${tab}`} className="wdl-panel">
          {tab === "methods" ? <p className="wdl-later" role="note">{DATA.methodsLater}</p> : <Layers k={k} />}
        </div>
      </div>
      <aside className="wdl-side" aria-label={DATA.licence} {...fk(k(SIDE))}>
        {FIGMA ? <FigmaVariant k={k} /> : null}
        <Licence k={k} />
      </aside>
    </>
  );
}

function Layers({ k }: { k: K }): React.JSX.Element {
  const api = useApi();
  const live = useLoad(async () => (FIGMA ? [] : (await api.listLayers()).map(liveRow)), [api]);
  if (!FIGMA && live.state === "pending") return <Pending />;
  if (!FIGMA && live.state === "error") return <ErrorBox error={live.error} />;
  const rows = FIGMA ? figmaRows() : live.state === "ready" ? live.data : [];
  const hd = (name: string, label: string): Text => ({ value: label, key: `${TABLE}/Frame[0]/${name}[0]` });
  const cols: Array<[string, string]> = [["Layer", DATA.layer], ["Source", DATA.source], ["Version", DATA.version], ["Used by", DATA.usedBy], ["Status", DATA.status]];
  return (
    <>
      <div className="wdl-scroll" role="region" aria-label={DATA.caption} tabIndex={0}>
      <table className="wdl-table" {...fk(k(TABLE))}>
        <caption className="sr">{DATA.caption}</caption>
        <thead>
          <tr {...fk(k(`${TABLE}/Frame[0]`))}>
            <th scope="col"><span className="sr">{DATA.switchCol}</span>{FIGMA ? <span className="wdl-blank" aria-hidden="true" {...fk(k(`${TABLE}/Frame[0]/Text[0]`))}>{"\u00a0"}</span> : null}</th>
            {cols.map(([name, text]) => {
              const t = hd(name, text);
              return <th scope="col" key={name}><span {...fk(k(t.key))}>{t.value}</span></th>;
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} {...fk(k(r.key))}>
              <td>
                <span className={`wdl-switch${r.on ? " on" : ""}`} role="img" aria-label={r.on ? DATA.inUse : DATA.notInUse} {...fk(k(r.key ? `${r.key}/Frame[0]` : undefined))}>
                  <span />
                </span>
              </td>
              <th scope="row" className="wdl-name">
                <span {...fk(k(r.name.key))}>{r.name.value}</span>
                {r.limits.length ? (
                  <Limits items={r.limits} />
                ) : null}
              </th>
              <td className="wdl-src"><span {...fk(k(r.source.key))}>{r.source.value}</span></td>
              <td className="wdl-ver"><span {...fk(k(r.version.key))}>{r.version.value}</span></td>
              <td className="wdl-use"><span {...fk(k(r.usedBy.key))}>{r.usedBy.value}</span></td>
              <td className="wdl-st">
                <Stamp kind={r.kind} figmaKey={k(r.key ? `${r.key}/Stamp[0]` : undefined)}>{r.status}</Stamp>
                {r.problem ? <span className="wdl-problem">{r.problem}</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      {!FIGMA && !rows.length ? <p className="wdl-later" role="status">{DATA.none}</p> : null}
      {!FIGMA ? <p className="wdl-later" role="note">{DATA.variantLater}</p> : null}
    </>
  );
}

/** A layer's known limits. The list is rendered only while the details are open: Chromium keeps a closed details element's content
 *  laid out (content-visibility: hidden), so hidden boxes would stack on one spot (V31 a, WCAG 1.4.12 overlap check). */
function Limits({ items }: { items: string[] }): React.JSX.Element {
  const [open, setOpen] = useState(false);
  return (
    <details className="wdl-limits" onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary>{DATA.limits(items.length)}</summary>
      {open ? <ul>{items.map((x) => <li key={x}>{x}</li>)}</ul> : null}
    </details>
  );
}

/** The frame's pending variant card (figma mode only; W4 has no variant button in live mode, W4-3 and lead 2026-11-22). */
function FigmaVariant({ k }: { k: K }): React.JSX.Element {
  const card = `${SIDE}/Frame[0]`;
  const key = (text: string) => k(`${card}/${text}[0]`);
  return (
    <div className="wb-next wdl-variant" {...fk(k(card))}>
      <span className="wb-over" {...fk(key(DATA_FIGMA.variantOver))}>{DATA_FIGMA.variantOver}</span>
      <h2 className="wdl-vtitle" {...fk(key(DATA_FIGMA.variantTitle))}>{DATA_FIGMA.variantTitle}</h2>
      {designTexts(FRAME, card).map((x) => <p key={x.key} {...fk(k(x.key))}>{x.value}</p>)}
      <Button kind="primary" size="m" figmaKey={k(`${card}/Button[0]`)}><span {...fk(k(`${card}/Button[0]/Label[0]`))}>{DATA_FIGMA.variantButton}</span></Button>
    </div>
  );
}

function Licence({ k }: { k: K }): React.JSX.Element {
  const card = `${SIDE}/Frame[1]`;
  const title: Text = { value: DATA.licence, key: `${card}/Frame[0]/${DATA.licence}[0]` };
  const text: Text = { value: DATA.licenceText, key: `${card}/${DATA.licenceText}[0]` };
  const Info = FIGMA_ICONS.info;
  return (
    <section className="wdl-licence" aria-labelledby="wdl-licence-h" {...fk(k(card))}>
      <h2 id="wdl-licence-h" className="wdl-lh" {...fk(k(`${card}/Frame[0]`))}>
        <Info size={16} {...fk(k(`${card}/Frame[0]/Icon/info[0]`))} />
        <span {...fk(k(title.key))}>{title.value}</span>
      </h2>
      <p className="wdl-ltext" {...fk(k(text.key))}>{text.value}</p>
    </section>
  );
}
