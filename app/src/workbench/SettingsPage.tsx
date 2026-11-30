// W8 Settings: AI provider (/workbench/settings, global, not per project): the provider picker of A1-2 over GET /llm/providers (UF
// NaviGator default, Anthropic Claude, an allowlisted OpenAI-compatible host, a local loopback model in local mode, None), the key field
// and "Where your key goes". The key moves at once into keyStore.ts (page memory only) and the input is cleared; the page keeps only
// whether a key is held and its last four characters. Session V28b made it (WP1); v3-c chose W8, so W8b is never built.
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { Link, useSearchParams } from "react-router";
import type { CompileLog, Project, Providers } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { designOr, FIGMA, keyer, useApi, useLoad } from "./client";
import { NAV, SETTINGS } from "./copy";
import { forgetProject, isGone, readLastProject } from "./Entry";
import { sideState, useProjectData } from "./ProjectPage";
import { providersOnce, Shell, trayFor, type SideState } from "./Shell";
import { ErrorBox, Pending } from "./states";
import { AiSetup } from "./AiSetup";
import { type Choice, forgetAllKeys, keyState, subscribe } from "./keyStore";
import { safeBack } from "./readers";
import "./workbench.css";

const FRAME = "w8";
const C = "Main[0]/Content[0]";
const L = `${C}/Frame[0]`;
const LIST = `${L}/Frame[0]`;
const KEYF = `${L}/Frame[1]`;
const PANEL = `${C}/Where your key goes[0]`;
/** The figma design project (pack placeholders: ":id" is "design"). */
const DESIGN_PROJECT = "design";

type Host = Providers["hosts"][number];
/** One picker row: an allowlisted host, the OpenAI-compatible group, the local model, or None. */
type Row = { id: string; label: string; sub: string; score: string; hosts: Host[]; needsKey: boolean; disabled: boolean; local: boolean };

const shortLabel = (label: string) => label.replace(/ \(default\)$/, "");

/** The compiler score line of a host and model: measured only for the recorded target (V05d compiler_score). */
export function scoreLine(p: Providers, host: string | null, model: string | null): string {
  if (host === null) return SETTINGS.notMeasured;
  const s = p.scores.find((x) => x.host === host && (model === null || x.model === model));
  if (!s) return model === null ? SETTINGS.notMeasured : SETTINGS.notMeasuredModel;
  return SETTINGS.score(s.precision, s.recall, s.gold);
}

/** The picker rows in frame order: the default host, Anthropic, the other OpenAI-compatible hosts, the local model, None. */
export function rows(p: Providers): Row[] {
  const nav = p.hosts.find((h) => h.adapter === "openai_chat" && p.default.kind === "navigator" && h.host === p.default.host) ?? p.hosts[0];
  const defModel = p.default.kind === "navigator" && p.default.host === nav?.host ? p.default.model : (p.scores.find((s) => s.host === nav?.host)?.model ?? null);
  const out: Row[] = [];
  if (nav) out.push({ id: nav.id, label: nav.label, sub: [nav.host, defModel ?? SETTINGS.yourModel].join(" · "), score: scoreLine(p, nav.host, defModel), hosts: [nav], needsKey: !p.default.server_key, disabled: false, local: false });
  for (const h of p.hosts.filter((x) => x !== nav && x.adapter === "anthropic_messages")) {
    out.push({ id: h.id, label: h.label, sub: `${h.host} · ${SETTINGS.yourKey}`, score: SETTINGS.notMeasuredModel, hosts: [h], needsKey: true, disabled: false, local: false });
  }
  const compat = p.hosts.filter((x) => x !== nav && x.adapter === "openai_chat");
  out.push({ id: "openai-compatible", label: SETTINGS.compatible, sub: SETTINGS.allowedList, score: SETTINGS.notMeasured, hosts: compat, needsKey: true, disabled: compat.length === 0, local: false });
  out.push({ id: "local", label: SETTINGS.local, sub: p.local_mode ? SETTINGS.localSub : SETTINGS.localOff, score: SETTINGS.notMeasured, hosts: [], needsKey: false, disabled: !p.local_mode, local: true });
  out.push({ id: "none", label: SETTINGS.none, sub: SETTINGS.noneSub, score: SETTINGS.noneNote, hosts: [], needsKey: false, disabled: false, local: false });
  return out;
}

export default function SettingsPage(): React.JSX.Element {
  const id = FIGMA ? DESIGN_PROJECT : readLastProject();
  if (!id) return <SettingsShell project={null} side={{}} log={null} />;
  return FIGMA ? <WithProject id={id} /> : <Remembered id={id} />;
}

/** Live test 2026-11-30 BUG-5: the remembered id is asked for only when GET /projects lists it, and dropped when it is absent.
 *  Round 2 perf: the page and its providers load at once; only the sidebar waits for the list, then for the project. */
function Remembered({ id }: { id: string }): React.JSX.Element {
  const api = useApi();
  const list = useLoad(() => api.listProjects(), [api]);
  const [data, setData] = useState<ProjectBundle | null>(null);
  const listed = list.state === "ready" && list.data.some((p) => p.id === id);
  const gone = list.state === "ready" && !listed;
  useEffect(() => {
    if (gone) forgetProject();
  }, [gone]);
  return (
    <>
      {listed ? <ProjectLoader id={id} onData={setData} /> : null}
      {data && listed ? <SettingsShell project={data.project} side={sideState(data)} log={data.log} jobs={data.jobs} /> : <SettingsShell project={null} side={{}} log={null} />}
    </>
  );
}

type ProjectBundle = Extract<ReturnType<typeof useProjectData>, { state: "ready" }>["data"];

/** Loads the project of a listed id and hands it up; a 404 (it vanished since the list) drops the remembered id. */
function ProjectLoader({ id, onData }: { id: string; onData: (d: ProjectBundle) => void }): null {
  const load = useProjectData(id);
  const missing = load.state === "error" && isGone(load.error);
  useEffect(() => {
    if (missing) forgetProject();
  }, [missing]);
  const data = load.state === "ready" ? load.data : null;
  useEffect(() => {
    if (data) onData(data);
  }, [data, onData]);
  return null;
}

function WithProject({ id }: { id: string }): React.JSX.Element {
  const load = useProjectData(id);
  if (load.state !== "ready") return <SettingsShell project={null} side={{}} log={null} />;
  return <SettingsShell project={load.data.project} side={sideState(load.data)} log={load.data.log} jobs={load.data.jobs} />;
}

function SettingsShell({ project, side, log, jobs = null }: { project: Project | null; side: SideState; log: CompileLog | null; jobs?: Parameters<typeof trayFor>[0] }): React.JSX.Element {
  const api = useApi();
  const providers = useLoad<Providers>(async () => (await providersOnce(api)) ?? api.listProviders(), [api]);
  return (
    <Shell frame={FRAME} active="settings" project={project} side={side} title={NAV.settings} tray={trayFor(jobs)} contentClass="wb-settings">
      {providers.state === "pending" ? <Pending /> : providers.state === "error" ? <ErrorBox error={providers.error} /> : FIGMA ? <Picker p={providers.data} /> : <Live p={providers.data} log={log} />}
    </Shell>
  );
}

/** The held choice's picker row id: null (the server default) is the default host's row. */
function heldRow(choice: Choice | null, list: Row[]): string {
  if (choice === null) return list[0]?.id ?? "none";
  if (!("host" in choice)) return "none";
  return list.find((r) => r.id === choice.id || r.hosts.some((h) => h.host === choice.host))?.id ?? (choice.host === "127.0.0.1" || choice.host === "localhost" ? "local" : list[0].id);
}

/** The figma frame w8 drawn as designed (the design-parity check); live Settings is Live below. */
function Picker({ p }: { p: Providers }): React.JSX.Element {
  const k = keyer(FRAME);
  const state = useSyncExternalStore(subscribe, keyState);
  const list = rows(p);
  const [picked, setPicked] = useState<string>(() => heldRow(state.choice, list));
  const row = list.find((r) => r.id === picked) ?? list[0];
  const [typed, setTyped] = useState<string>("");
  const [shown, setShown] = useState(false);
  const keyId = useId();
  const helpId = useId();
  const groupName = useId();
  const KeyIcon = FIGMA_ICONS.key;

  const host = row.local ? null : (row.hosts[0] ?? null);
  const keyLabel = SETTINGS.keyLabel(shortLabel(row.label));
  const sentTo = row.id === "none" ? SETTINGS.nothingSent : SETTINGS.sentTo(host?.host ?? SETTINGS.localHost);
  const heldHere = state.hasKey && heldRow(state.choice, list) === row.id;
  // The frame is a drawing: its buttons change nothing (live Settings does the work).
  const use = (): void => setTyped("");

  const scoreText = (r: Row, i: number) => (i === 0 ? designOr(FRAME, `${LIST}/Frame[0]`, r.score) : r.score);
  // Figma mode draws the frame's held key (its masked text); live, the held key's last four characters only.
  const masked = FIGMA ? designOr(FRAME, `${KEYF}/Frame[0]`, "") : `${"•".repeat(22)}${state.tail ?? ""}`;
  const tail = FIGMA ? masked.slice(-4) : (state.tail ?? "");
  const helper = FIGMA || heldHere ? SETTINGS.held(tail) : row.needsKey ? SETTINGS.enterKey : SETTINGS.keyOptional;
  const showHeld = FIGMA || heldHere;

  return (
    <>
      <div className="wb-col wbs-col" {...fk(k(L))}>
        <h1 className="wb-h1"><span {...fk(k(`${L}/${SETTINGS.title}[0]`))}>{SETTINGS.title}</span></h1>
        <p className="wbs-lead" {...fk(k(`${L}/${SETTINGS.lead}[0]`))}>{SETTINGS.lead}</p>
        <fieldset className="wbs-list" aria-label={SETTINGS.legend} {...fk(k(LIST))}>
          {list.map((r, i) => {
            const rk = `${LIST}/Frame[${i}]`;
            const score = scoreText(r, i);
            return (
              <label key={r.id} className={`wbs-row${r.id === row.id ? " on" : ""}${r.disabled ? " off" : ""}`} {...fk(k(rk))}>
                <input type="radio" className="wbs-radio" name={groupName} value={r.id} checked={r.id === row.id} disabled={r.disabled} onChange={() => setPicked(r.id)} {...fk(k(`${rk}/Ellipse[0]`))} />
                <span className="wbs-text" {...fk(k(`${rk}/Frame[0]`))}>
                  <span className="wbs-name" {...fk(k(`${rk}/Frame[0]/${r.label}[0]`))}>{r.label}</span>
                  <span className="wbs-sub" {...fk(k(`${rk}/Frame[0]/${r.sub}[0]`))}>{r.sub}</span>
                </span>
                <span className="wb-fill" aria-hidden="true" {...fk(k(`${rk}/Frame[1]`))} />
                <span className={r.id === "none" ? "wbs-note" : "wbs-score"} {...fk(k(`${rk}/${score}[0]`))}>{score}</span>
              </label>
            );
          })}
        </fieldset>
        {row.id !== "none" ? (
          <div className="wbs-key" {...fk(k(KEYF))}>
            <label className="wbs-klabel" htmlFor={keyId} {...fk(k(`${KEYF}/${keyLabel}[0]`))}>{keyLabel}</label>
            <div className="wbs-field" {...fk(k(`${KEYF}/Frame[0]`))}>
              <KeyIcon size={16} {...fk(k(`${KEYF}/Frame[0]/Icon/key[0]`))} />
              {showHeld && !typed ? (
                <span className="wbs-masked" aria-hidden="true" {...fk(k(`${KEYF}/Frame[0]/${masked}[0]`))}>{masked}</span>
              ) : null}
              <input
                id={keyId}
                className={`wbs-input${showHeld && !typed ? " over" : ""}`}
                type={shown ? "text" : "password"}
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                autoCapitalize="off"
                autoCorrect="off"
                aria-describedby={helpId}
                disabled={row.disabled}
              />
              <span className="wb-fill" aria-hidden="true" {...fk(k(`${KEYF}/Frame[0]/Frame[0]`))} />
              <button type="button" className="wbs-show" aria-pressed={shown} onClick={() => setShown((v) => !v)} disabled={!typed && !FIGMA} {...fk(k(`${KEYF}/Frame[0]/${SETTINGS.show}[0]`))}>{shown ? SETTINGS.hide : SETTINGS.show}</button>
            </div>
            <p id={helpId} className={`wbs-help${showHeld ? " ok" : ""}`} {...fk(k(`${KEYF}/${helper}[0]`))}>{helper}</p>
          </div>
        ) : null}
        <div className="wbs-actions" {...fk(k(`${L}/Frame[2]`))}>
          <Button kind="primary" onClick={use} disabled={row.disabled} figmaKey={k(`${L}/Frame[2]/Button[0]`)}><span {...fk(k(`${L}/Frame[2]/Button[0]/Label[0]`))}>{SETTINGS.use}</span></Button>
          <Button kind="secondary" onClick={forgetAllKeys} disabled={!state.hasKey && !FIGMA} figmaKey={k(`${L}/Frame[2]/Button[1]`)}><span {...fk(k(`${L}/Frame[2]/Button[1]/Label[0]`))}>{SETTINGS.forget}</span></Button>
        </div>
      </div>
      <WherePanel k={k} groupName={groupName} sentTo={sentTo} />
    </>
  );
}

/** "Where your key goes": the dark side panel of frame w8, shared by the figma frame and live Settings. */
function WherePanel({ k, groupName, sentTo }: { k: ReturnType<typeof keyer>; groupName: string; sentTo: string }): React.JSX.Element {
  const Shield = FIGMA_ICONS["shield-check"];
  const Check = FIGMA_ICONS.check;
  return (
    <aside className="wbs-panel" aria-labelledby={`${groupName}-where`} {...fk(k(PANEL))}>
      <h2 className="wbs-ptitle" id={`${groupName}-where`} {...fk(k(`${PANEL}/Frame[0]`))}>
        <Shield size={18} {...fk(k(`${PANEL}/Frame[0]/Icon/shield-check[0]`))} />
        <span {...fk(k(`${PANEL}/Frame[0]/${SETTINGS.where}[0]`))}>{SETTINGS.where}</span>
      </h2>
      <ul className="wbs-plist">
        {[SETTINGS.kept, SETTINGS.notSaved, SETTINGS.reload, sentTo, SETTINGS.neverWritten].map((t, i) => (
          <li key={i} {...fk(k(`${PANEL}/Frame[${i + 1}]`))}>
            <Check size={14} {...fk(k(`${PANEL}/Frame[${i + 1}]/Icon/check[0]`))} />
            <span {...fk(k(`${PANEL}/Frame[${i + 1}]/${t}[0]`))}>{t}</span>
          </li>
        ))}
      </ul>
    </aside>
  );
}

/** Live Settings (team lead 2026-11-29): connect each host with a checked key, then pick a host and model for each of the 3 readers. */
function Live({ p, log }: { p: Providers; log: CompileLog | null }): React.JSX.Element {
  const k = keyer(FRAME);
  const groupName = useId();
  // The Draft rules popup sends the user here with ?back=<draft page>; one click returns there.
  const [params] = useSearchParams();
  const back = safeBack(params.get("back"));
  const state = useSyncExternalStore(subscribe, keyState);
  const used = Object.keys(state.hosts);
  const sentTo = used.length ? `Each key is sent only to its own host (${used.join(", ")}) through the local Bill2Parcel API, for drafting rules.` : SETTINGS.sentTo(p.default.host ?? SETTINGS.localHost);
  return (
    <>
      <div className="wb-col wbs-col">
        <h1 className="wb-h1">{SETTINGS.title}</h1>
        <p className="wbs-lead">Three AI models read each bill. Connect the hosts you want to use, then choose a host and model for each reader.</p>
        {back ? <p className="wbs-from" role="note">You came from Draft rules: set the three readers here, then use “Back to Draft rules” at the end of the page.</p> : null}
        <AiSetup providers={p} back={back ? <p className="wbs-back"><Link className="btn primary m" to={back}>Back to Draft rules with these readers</Link></p> : undefined} />
        {log ? <p className="wbs-last">{SETTINGS.lastDraft(log.host ?? null, log.model, scoreLine(p, log.host ?? null, log.model))}</p> : null}
      </div>
      <WherePanel k={k} groupName={groupName} sentTo={sentTo} />
    </>
  );
}
