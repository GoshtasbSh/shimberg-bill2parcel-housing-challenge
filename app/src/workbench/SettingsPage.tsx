// W8 Settings: AI provider (/workbench/settings, global, not per project): the provider picker of A1-2 over GET /llm/providers (UF
// NaviGator default, Anthropic Claude, an allowlisted OpenAI-compatible host, a local loopback model in local mode, None), the key field
// and "Where your key goes". The key moves at once into keyStore.ts (page memory only) and the input is cleared; the page keeps only
// whether a key is held and its last four characters. Session V28b made it (WP1); v3-c chose W8, so W8b is never built.
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { Link, useSearchParams } from "react-router";
import type { CompileLog, ModelOut, Project, Providers } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { designOr, FIGMA, keyer, useApi, useLoad } from "./client";
import { NAV, SETTINGS } from "./copy";
import { readLastProject } from "./Entry";
import { sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor, type SideState } from "./Shell";
import { ErrorBox, Pending } from "./states";
import { AiRoles } from "./AiRoles";
import { type Choice, forgetKey, holdChoice, holdKey, keyState, listKey, subscribe } from "./keyStore";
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
  return id ? <WithProject id={id} /> : <SettingsShell project={null} side={{}} log={null} />;
}

function WithProject({ id }: { id: string }): React.JSX.Element {
  const load = useProjectData(id);
  if (load.state !== "ready") return <SettingsShell project={null} side={{}} log={null} />;
  return <SettingsShell project={load.data.project} side={sideState(load.data)} log={load.data.log} jobs={load.data.jobs} />;
}

function SettingsShell({ project, side, log, jobs = null }: { project: Project | null; side: SideState; log: CompileLog | null; jobs?: Parameters<typeof trayFor>[0] }): React.JSX.Element {
  const api = useApi();
  const providers = useLoad<Providers>(() => api.listProviders(), [api]);
  return (
    <Shell frame={FRAME} active="settings" project={project} side={side} title={NAV.settings} tray={trayFor(jobs)} contentClass="wb-settings">
      {providers.state === "pending" ? <Pending /> : providers.state === "error" ? <ErrorBox error={providers.error} /> : <Picker p={providers.data} log={log} />}
    </Shell>
  );
}

/** The held choice's picker row id: null (the server default) is the default host's row. */
function heldRow(choice: Choice | null, list: Row[]): string {
  if (choice === null) return list[0]?.id ?? "none";
  if (!("host" in choice)) return "none";
  return list.find((r) => r.id === choice.id || r.hosts.some((h) => h.host === choice.host))?.id ?? (choice.host === "127.0.0.1" || choice.host === "localhost" ? "local" : list[0].id);
}

function Picker({ p, log }: { p: Providers; log: CompileLog | null }): React.JSX.Element {
  const k = keyer(FRAME);
  const api = useApi();
  // Team lead 2026-11-29: the Draft rules popup sends the user here with ?back=<draft page>; one click returns there.
  const [params] = useSearchParams();
  const back = FIGMA ? null : safeBack(params.get("back"));
  const state = useSyncExternalStore(subscribe, keyState);
  const list = rows(p);
  const [picked, setPicked] = useState<string>(() => heldRow(state.choice, list));
  const row = list.find((r) => r.id === picked) ?? list[0];
  const [compatHost, setCompatHost] = useState<string>(row.id === "openai-compatible" ? (row.hosts[0]?.host ?? "") : (list.find((r) => r.id === "openai-compatible")?.hosts[0]?.host ?? ""));
  const [model, setModel] = useState<string>("");
  const [localUrl, setLocalUrl] = useState<string>("");
  const [typed, setTyped] = useState<string>("");
  const [shown, setShown] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const keyId = useId();
  const helpId = useId();
  const modelId = useId();
  const groupName = useId();
  const KeyIcon = FIGMA_ICONS.key;
  const Shield = FIGMA_ICONS["shield-check"];
  const Check = FIGMA_ICONS.check;

  const host = row.local ? null : row.id === "openai-compatible" ? (row.hosts.find((h) => h.host === compatHost) ?? row.hosts[0] ?? null) : (row.hosts[0] ?? null);
  const defaultModel = row === list[0] && p.default.kind === "navigator" ? p.default.model : null;
  const needsModel = row.id !== "none";
  const keyLabel = SETTINGS.keyLabel(shortLabel(row.label));
  const sentTo = row.id === "none" ? SETTINGS.nothingSent : SETTINGS.sentTo(host?.host ?? SETTINGS.localHost);
  const heldHere = state.hasKey && heldRow(state.choice, list) === row.id;
  // Team lead 2026-11-29: reader 1's model comes from the host's live list (GET /llm/models) once the host can be asked: the server's
  // NaviGator with the server key, any other host with the key held for it; a host that cannot list keeps the typed field.
  const [models, setModels] = useState<ModelOut[] | null>(null);
  const navRow = row === list[0] && p.default.kind === "navigator" && p.default.server_key;
  const canList = !FIGMA && host !== null && (navRow || heldHere);
  useEffect(() => {
    setModels(null);
    if (!canList || host === null) return;
    let live = true;
    api.listModels(host.id, navRow ? undefined : listKey()).then((r) => live && setModels(r.models), () => live && setModels(null));
    return () => {
      live = false;
    };
  }, [api, canList, host, navRow]);

  const use = (): void => {
    setProblem(null);
    setSaved(null);
    if (row.id === "none") {
      holdChoice({ id: "none" });
      forgetKey();
      setSaved(SETTINGS.savedNone);
      return;
    }
    const key = typed.trim();
    setTyped("");
    setShown(false);
    const chosenModel = (model.trim() || defaultModel || "").trim();
    if (row === list[0] && p.default.kind === "navigator" && !key && !heldHere) {
      // The server's own key: its default model, or (team lead 2026-11-29) another model the same host lists.
      if (chosenModel && chosenModel !== defaultModel && host) {
        holdChoice({ id: host.id, label: host.label, host: host.host, base_url: host.base_url, model: chosenModel });
        setSaved(SETTINGS.saved(shortLabel(row.label), chosenModel));
        return;
      }
      holdChoice(null); // the server's own settings and key
      setSaved(SETTINGS.savedDefault(shortLabel(row.label)));
      return;
    }
    if (!chosenModel) return setProblem(SETTINGS.needModel);
    if (row.needsKey && !key && !heldHere) return setProblem(SETTINGS.needKey);
    const base_url = row.local ? localUrl.trim() : (host?.base_url ?? "");
    if (!base_url) return setProblem(row.local ? SETTINGS.needLocalUrl : SETTINGS.needHost);
    const hostName = row.local ? (/^https?:\/\/([^/:]+)/.exec(base_url)?.[1] ?? "") : (host?.host ?? "");
    holdChoice({ id: row.local ? "local" : (host?.id ?? row.id), label: row.local ? SETTINGS.local : (host?.label ?? row.label), host: hostName, base_url, model: chosenModel });
    if (key) holdKey(key);
    setSaved(SETTINGS.saved(shortLabel(row.label), chosenModel));
  };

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
        {!FIGMA ? <p className="wbs-r1">This provider and model is reader 1 of the three AI readers; readers 2 and 3 are below.</p> : null}
        {back ? <p className="wbs-from" role="note">You came from Draft rules: choose reader 1 here and readers 2 and 3 below, then use “Back to Draft rules” at the end of the page.</p> : null}
        <fieldset className="wbs-list" aria-label={SETTINGS.legend} {...fk(k(LIST))}>
          {list.map((r, i) => {
            const rk = `${LIST}/Frame[${i}]`;
            const score = scoreText(r, i);
            return (
              <label key={r.id} className={`wbs-row${r.id === row.id ? " on" : ""}${r.disabled ? " off" : ""}`} {...fk(k(rk))}>
                <input type="radio" className="wbs-radio" name={groupName} value={r.id} checked={r.id === row.id} disabled={r.disabled} onChange={() => { setPicked(r.id); setSaved(null); setProblem(null); }} {...fk(k(`${rk}/Ellipse[0]`))} />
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
            {!FIGMA && needsModel ? (
              <div className="wbs-extra">
                {row.id === "openai-compatible" && row.hosts.length > 1 ? (
                  <label className="wbs-klabel">{SETTINGS.hostLabel}
                    <select className="wbs-select" value={compatHost} onChange={(e) => setCompatHost(e.target.value)}>
                      {row.hosts.map((h) => <option key={h.host} value={h.host}>{h.label} ({h.host})</option>)}
                    </select>
                  </label>
                ) : null}
                {row.local ? (
                  <label className="wbs-klabel">{SETTINGS.localUrlLabel}
                    <input className="wbs-plain" value={localUrl} onChange={(e) => setLocalUrl(e.target.value)} placeholder={SETTINGS.localUrlHint} autoComplete="off" spellCheck={false} />
                  </label>
                ) : null}
                <label className="wbs-klabel" htmlFor={modelId}>{SETTINGS.modelLabel}</label>
                {models ? (
                  <select id={modelId} className="wbs-select" value={model || defaultModel || ""} onChange={(e) => setModel(e.target.value)}>
                    {!(model || defaultModel) ? <option value="">Pick a model</option> : null}
                    {models.map((m) => <option key={m.id} value={m.id}>{m.score ? `${m.id} (measured: ${m.score.exact} of ${m.score.model_rules} exact, ${m.score.wrong} wrong)` : m.id}{m.id === defaultModel ? " · server default" : ""}</option>)}
                  </select>
                ) : (
                  <input id={modelId} className="wbs-plain" value={model} onChange={(e) => setModel(e.target.value)} placeholder={defaultModel ?? SETTINGS.modelHint} autoComplete="off" spellCheck={false} />
                )}
                {!models && !navRow && !heldHere ? <p className="wbs-help">Hold your key with Use this provider and the host's live model list appears here.</p> : null}
              </div>
            ) : null}
          </div>
        ) : null}
        <div className="wbs-actions" {...fk(k(`${L}/Frame[2]`))}>
          <Button kind="primary" onClick={use} disabled={row.disabled} figmaKey={k(`${L}/Frame[2]/Button[0]`)}><span {...fk(k(`${L}/Frame[2]/Button[0]/Label[0]`))}>{SETTINGS.use}</span></Button>
          <Button kind="secondary" onClick={() => { forgetKey(); setSaved(SETTINGS.forgotten); }} disabled={!state.hasKey && !FIGMA} figmaKey={k(`${L}/Frame[2]/Button[1]`)}><span {...fk(k(`${L}/Frame[2]/Button[1]/Label[0]`))}>{SETTINGS.forget}</span></Button>
        </div>
        {!FIGMA ? (
          <div className="wbs-status">
            <p role="status">{saved ?? ""}</p>
            {problem ? <p role="alert" className="wbs-problem">{problem}</p> : null}
            {log ? <p className="wbs-last">{SETTINGS.lastDraft(log.host ?? null, log.model, scoreLine(p, log.host ?? null, log.model))}</p> : null}
          </div>
        ) : null}
        {/* Step 6 of the extraction proof plan: the second reader and tie-breaker (live only; the figma frame draws none). */}
        {!FIGMA ? <AiRoles providers={p} back={back ? <p className="wbs-back"><Link className="btn primary m" to={back}>Back to Draft rules with these readers</Link></p> : undefined} /> : null}
      </div>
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
    </>
  );
}
