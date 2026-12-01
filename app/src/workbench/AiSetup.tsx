// The live AI setup on Settings (team lead 2026-11-29): step 1 connects each model host (UF NaviGator, Claude, OpenAI, ...) with one
// key that is checked at once against the host's model list (GET /llm/models), step 2 picks a host and a live model for each of the
// three readers from the connected hosts only; ReadersSummary shows the three as the next draft will use them (Draft rules dialog).
// Keys stay in page memory only (keyStore, A1-2): the input is cleared after the check and only the last four characters are shown.
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { ApiError, type ModelOut, type Providers } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { useApi } from "./client";
import {
  addLocal,
  type Choice,
  currentRoles,
  forgetAllKeys,
  forgetHostKey,
  holdChoice,
  holdHostKey,
  holdPending,
  holdRoles,
  hostOf,
  removeLocal,
  keyState,
  type KeyState,
  type Role,
  type RoleName,
  setCheck,
  subscribe,
} from "./keyStore";
import { readerLines } from "./readers";

type Host = Providers["hosts"][number];
const MAIN_HOSTS = new Set(["navigator", "anthropic", "openai"]);
const short = (label: string) => label.replace(/ \(default\)$/, "");

/** ModelOut as GET /llm/models sends it; `measured` is new on the API and absent from the generated types until they are regenerated. */
type ListedModel = ModelOut & { measured?: boolean };
/** True when the model has a measured reader score (the API's `measured`, else a held score). */
const isMeasured = (m: ListedModel): boolean => m.measured ?? Boolean(m.score);
// Client-side guard, same families as the server's NON_CHAT_NAME (engine/b2p/compiler/provider.py is_chat_model): non-chat ids never show.
const NON_CHAT_NAME = /embed|whisper|kokoro|flux|dall-e|gpt-image|imagen|stable-diffusion|sdxl|moderation|transcribe|rerank|(?:^|[-_./:])tts(?:[-_./:0-9]|$)/;
const chatModels = (list: ModelOut[]): ListedModel[] => list.filter((m) => !NON_CHAT_NAME.test(m.id.toLowerCase()));
/** What exact and wrong mean on the answer-key bills (one line, shown with any measured score). */
const SCORE_DEFINITION = "Measured: exact = answer-key model rules the model found exactly; wrong = model rules it wrote that do not match the key.";
const SEEN_NOTE = "Both bills were seen while the format was built; this is not held-out accuracy.";

/** The model line in a picker: the id, and its measured reader score when there is one, else "not measured". */
function modelText(m: ListedModel): string {
  const s = m.score;
  return s && isMeasured(m) ? `${m.id} (measured: ${s.exact} of ${s.model_rules} exact, ${s.wrong} wrong)` : `${m.id} (not measured)`;
}

/** A key check refusal in plain words: a 401 or 403 means the host did not accept the key. */
export function refusalText(reason: string, name: string): string {
  if (/HTTP 40[13]\b/.test(reason)) return `${name} did not accept this key (${/HTTP 40[13]/.exec(reason)?.[0]}). Check that you copied the whole key and that it is active.`;
  return reason;
}

/** True when the server holds its own key for this host (the env file's NaviGator). */
function serverKeyed(p: Providers, h: Host): boolean {
  return p.default.kind === "navigator" && p.default.host === h.host && p.default.server_key;
}

/** The models a connected host lists, or null while it is not connected. */
function connected(state: KeyState, host: string): ModelOut[] | null {
  const c = state.checks[host];
  return c?.state === "ok" ? c.models : null;
}

/** The three readers the next draft uses, with a warning on any reader that cannot run yet. */
export function ReadersSummary({ providers, compact = false }: { providers: Providers; compact?: boolean }): React.JSX.Element {
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const roles = useSyncExternalStore(subscribe, currentRoles, currentRoles);
  const Engine = FIGMA_ICONS.engine;
  const Alert = FIGMA_ICONS.alert;
  return (
    <ol className={`wbs-readers${compact ? " compact" : ""}`} aria-label="The three AI readers of the next draft">
      {readerLines(providers, state, roles).map((r) => (
        <li key={r.n} className={r.problem ? "bad" : r.host ? undefined : "off"}>
          <span className="wbs-rn" aria-hidden="true">{r.n}</span>
          <span className="wbs-rtext">
            <strong>{r.title}</strong>
            <span className="wbs-rname">
              {r.host ? <Engine size={12} aria-hidden="true" /> : null}
              {r.name}
              {r.byDefault && r.host ? <em> (server default)</em> : null}
            </span>
            {compact ? null : <span className="wbs-rwhat">{r.what}</span>}
            {r.problem ? <span className="wbs-rproblem"><Alert size={12} aria-hidden="true" /> {r.problem}</span> : null}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** Step 1, one host: its connection state, a key field and Check key (the key is held only once the host accepts it). */
function Connection({ p, h }: { p: Providers; h: Host }): React.JSX.Element {
  const api = useApi();
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const [typed, setTyped] = useState("");
  const [shown, setShown] = useState(false);
  const keyId = useId();
  const helpId = useId();
  const check = state.checks[h.host];
  const tail = state.hosts[h.host] ?? null;
  const server = serverKeyed(p, h);
  const name = short(h.label);
  const Check = FIGMA_ICONS["check-circle"];
  const Alert = FIGMA_ICONS.alert;
  const Dashed = FIGMA_ICONS["circle-dashed"];
  const KeyIcon = FIGMA_ICONS.key;

  const run = (key: string | undefined): void => {
    setCheck(h.host, { state: "checking" });
    api.listModels(h.id, key).then(
      (r) => {
        if (key !== undefined) holdHostKey(h.host, key);
        setCheck(h.host, { state: "ok", models: r.models, by: key !== undefined ? "you" : "server" });
      },
      (e: unknown) => setCheck(h.host, { state: "bad", reason: refusalText(e instanceof ApiError ? e.reason : String(e), name) }),
    );
  };
  // The server's own NaviGator key needs no typing: its access is checked once when Settings opens.
  useEffect(() => {
    if (server && tail === null && keyState().checks[h.host] === undefined) run(undefined);
    // run once per host on mount; later checks come from the buttons
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [server, h.host]);

  const onCheck = (): void => {
    const key = typed.trim();
    if (!key) return;
    setTyped("");
    setShown(false);
    run(key);
  };
  const forget = (): void => {
    forgetHostKey(h.host);
    if (server) run(undefined);
  };

  const status =
    check?.state === "checking"
      ? { cls: "wait", icon: <Dashed size={14} aria-hidden="true" />, text: "Checking access…" }
      : check?.state === "ok"
        ? { cls: "good", icon: <Check size={14} aria-hidden="true" />, text: `Connected · ${check.models.length} models` }
        : check?.state === "bad"
          ? { cls: "bad", icon: <Alert size={14} aria-hidden="true" />, text: "No access" }
          : { cls: "idle", icon: <Dashed size={14} aria-hidden="true" />, text: "Not connected" };
  const who =
    check?.state === "ok" && check.by === "you" && tail
      ? `Your key ending …${tail}, held in this tab only.`
      : check?.state === "ok" && check.by === "server"
        ? "Uses the UF server's own key; paste yours to use your own quota."
        : server
          ? "The server holds a key for this host."
          : `Paste your ${name} API key and check it; the model list appears when the host accepts it.`;

  return (
    <li className={`wbs-conn ${status.cls}`} aria-label={`${name}: ${status.text}`}>
      <div className="wbs-chead">
        <span className="wbs-clogo" aria-hidden="true">{name.slice(0, 1)}</span>
        <span className="wbs-cname">
          <strong>{name}</strong>
          <span className="wbs-chost">{h.host}</span>
        </span>
        <span className={`wbs-badge ${status.cls}`} role="status">{status.icon}{status.text}</span>
      </div>
      <p className="wbs-cwho">{who}</p>
      <div className="wbs-crow">
        <label className="wbs-sr" htmlFor={keyId}>{`Your ${name} API key`}</label>
        <div className="wbs-cfield">
          <KeyIcon size={15} aria-hidden="true" />
          <input
            id={keyId}
            type={shown ? "text" : "password"}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onCheck();
            }}
            placeholder={tail ? `held: ••••${tail} (paste to replace)` : `Paste your ${name} API key`}
            autoComplete="off"
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            aria-describedby={helpId}
          />
          <button type="button" className="wbs-show" aria-pressed={shown} onClick={() => setShown((v) => !v)} disabled={!typed}>{shown ? "Hide" : "Show"}</button>
        </div>
        <button type="button" className="btn primary m" onClick={onCheck} disabled={!typed.trim() || check?.state === "checking"}>Check key</button>
        {tail ? <button type="button" className="btn ghost m" onClick={forget}>Forget key</button> : null}
      </div>
      {check?.state === "bad" ? <p className="wbs-cerr" role="alert" id={helpId}>{check.reason}</p> : <p className="wbs-sr" id={helpId}>The key is checked against {h.host} at once and kept in this tab only.</p>}
    </li>
  );
}

/** Anything a reader can sit on: an allowlisted host, or a local model server added in this tab (checked by its base url). */
type Target = { id: string; label: string; host: string; base_url: string; check: string; local: boolean };
function targets(p: Providers, state: KeyState): Target[] {
  return [
    ...p.hosts.map((h) => ({ id: h.id, label: short(h.label), host: h.host, base_url: h.base_url, check: h.host, local: false })),
    ...state.locals.map((l) => ({ id: `local:${l.base_url}`, label: l.label, host: hostOf(l.base_url) ?? "127.0.0.1", base_url: l.base_url, check: l.base_url, local: true })),
  ];
}
/** The target a held base url sits on: a local server by its exact base url, an allowlisted host by its host name. */
function targetOf(all: Target[], baseUrl: string): Target | undefined {
  return all.find((t) => t.local && t.base_url === baseUrl) ?? all.find((t) => !t.local && t.host === hostOf(baseUrl));
}

/** The common local model servers and their usual OpenAI-compatible base urls (each tool's documented default port). */
export const LOCAL_PRESETS: { label: string; base_url: string }[] = [
  { label: "Ollama", base_url: "http://127.0.0.1:11434/v1" },
  { label: "LM Studio", base_url: "http://127.0.0.1:1234/v1" },
  { label: "llama.cpp server", base_url: "http://127.0.0.1:8080/v1" },
];

/** Step 1, local models: the servers added in this tab (each with its connection state) and a form to add one by base url. */
function LocalModels({ p }: { p: Providers }): React.JSX.Element {
  const api = useApi();
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const [name, setName] = useState("Ollama");
  const [url, setUrl] = useState(LOCAL_PRESETS[0].base_url);
  const [typed, setTyped] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nameId = useId();
  const urlId = useId();
  const keyId = useId();
  const Check = FIGMA_ICONS["check-circle"];
  const Alert = FIGMA_ICONS.alert;
  const Terminal = FIGMA_ICONS.terminal;

  const check = (label: string, base_url: string, key: string | undefined): void => {
    setProblem(null);
    setBusy(true);
    setCheck(base_url, { state: "checking" });
    api.listLocalModels(base_url, key).then(
      (r) => {
        addLocal({ label, base_url });
        if (key !== undefined) holdHostKey(base_url, key);
        setCheck(base_url, { state: "ok", models: r.models, by: key !== undefined ? "you" : "server" });
        setBusy(false);
        setTyped("");
      },
      (e: unknown) => {
        const reason = e instanceof ApiError ? e.reason : String(e);
        setCheck(base_url, null);
        setProblem(/refused|unreachable|connect|timed out/i.test(reason) ? `${reason} Is ${label} running on this computer?` : reason);
        setBusy(false);
      },
    );
  };
  const add = (): void => {
    const base = url.trim();
    if (!/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/|$)/.test(base)) return setProblem("A local model runs on this computer: its base url starts with http://127.0.0.1 or http://localhost.");
    check(name.trim() || "Local model", base, typed.trim() || undefined);
  };

  if (!p.local_mode) {
    return (
      <li className="wbs-conn idle" aria-label="Local models: local mode is off">
        <div className="wbs-chead">
          <span className="wbs-clogo" aria-hidden="true"><Terminal size={16} /></span>
          <span className="wbs-cname"><strong>Local models on this computer</strong><span className="wbs-chost">Ollama, LM Studio, llama.cpp, vLLM, ...</span></span>
          <span className="wbs-badge idle" role="status">Local mode is off</span>
        </div>
        <p className="wbs-cwho">To use a model running on this computer, restart the Bill2Parcel API with local mode on:</p>
        <code className="wbs-code">B2P_LOCAL_MODE=1 uv run python -m b2p_api.app serve</code>
      </li>
    );
  }
  return (
    <>
      {state.locals.map((l) => {
        const c = state.checks[l.base_url];
        const ok = c?.state === "ok";
        return (
          <li key={l.base_url} className={`wbs-conn ${ok ? "good" : "idle"}`} aria-label={`${l.label}: ${ok ? `Connected · ${c.models.length} models` : "Not connected"}`}>
            <div className="wbs-chead">
              <span className="wbs-clogo" aria-hidden="true"><Terminal size={16} /></span>
              <span className="wbs-cname"><strong>{l.label}</strong><span className="wbs-chost">{l.base_url} · local</span></span>
              <span className={`wbs-badge ${ok ? "good" : "idle"}`} role="status">{ok ? <Check size={14} aria-hidden="true" /> : null}{ok ? `Connected · ${c.models.length} models` : "Not connected"}</span>
            </div>
            <div className="wbs-crow">
              <button type="button" className="btn secondary m" onClick={() => check(l.label, l.base_url, undefined)}>Check again</button>
              <button type="button" className="btn ghost m" onClick={() => removeLocal(l.base_url)}>{`Remove ${l.label}`}</button>
            </div>
          </li>
        );
      })}
      <li className="wbs-conn wbs-add" aria-label="Add a local model">
        <div className="wbs-chead">
          <span className="wbs-clogo" aria-hidden="true"><Terminal size={16} /></span>
          <span className="wbs-cname"><strong>Add a local model</strong><span className="wbs-chost">a model server running on this computer</span></span>
        </div>
        <div className="wbs-presets" role="group" aria-label="Common local servers">
          {LOCAL_PRESETS.map((pr) => (
            <button key={pr.label} type="button" className={`wbs-chip${url === pr.base_url ? " on" : ""}`} aria-pressed={url === pr.base_url} onClick={() => { setName(pr.label); setUrl(pr.base_url); setProblem(null); }}>{pr.label}</button>
          ))}
        </div>
        <div className="wbs-addgrid">
          <label htmlFor={nameId}>Name</label>
          <input id={nameId} value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" spellCheck={false} />
          <label htmlFor={urlId}>Base url</label>
          <input id={urlId} value={url} onChange={(e) => setUrl(e.target.value)} autoComplete="off" spellCheck={false} placeholder="http://127.0.0.1:11434/v1" />
          <label htmlFor={keyId}>Key (optional)</label>
          <input id={keyId} type="password" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} placeholder="most local servers need none" />
        </div>
        <div className="wbs-crow">
          <button type="button" className="btn primary m" onClick={add} disabled={busy || !url.trim()}>{busy ? "Checking…" : "Check and add"}</button>
        </div>
        {problem ? <p className="wbs-cerr" role="alert"><Alert size={13} aria-hidden="true" /> {problem}</p> : null}
      </li>
    </>
  );
}

type Slot = 1 | 2 | 3;
const TITLES: Record<Slot, string> = { 1: "Reader 1", 2: "Reader 2", 3: "Reader 3 (tie-breaker)" };
const WHAT: Record<Slot, string> = {
  1: "Reads every piece of the bill and answers every question.",
  2: "Reads every piece too; a rule both readers give is kept as agreed.",
  3: "Reads only the pieces where readers 1 and 2 disagree.",
};

/** Step 2, one reader: a connected host (or the server default, or None) and one of that host's live models. */
function ReaderPick({ p, slot }: { p: Providers; slot: Slot }): React.JSX.Element {
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const roles = useSyncExternalStore(subscribe, currentRoles, currentRoles);
  const hostId = useId();
  const modelId = useId();
  const which: RoleName | null = slot === 1 ? null : slot === 2 ? "second" : "tiebreak";
  const nav = p.hosts.find((h) => serverKeyed(p, h)) ?? null;
  const fallback = slot === 1 ? (nav ? p.default.model : null) : which ? (p.roles?.[which] ?? null) : null;

  // The current pick as a target id ("default", "none" or a target id) and a model.
  const all = targets(p, state);
  let current: { host: string; model: string };
  if (slot === 1) {
    const c = state.choice;
    current = c === null ? { host: "default", model: "" } : !("host" in c) ? { host: "none", model: "" } : { host: targetOf(all, c.base_url)?.id ?? "default", model: c.model };
  } else {
    const r: Role = roles[which as RoleName];
    current = r === null ? { host: "default", model: "" } : r === "none" ? { host: "none", model: "" } : { host: targetOf(all, r.base_url)?.id ?? "default", model: r.model };
  }
  // A host picked with no measured model waits here until the user chooses one: nothing is picked silently.
  const pendUrl = state.pending?.[slot];
  const pend = pendUrl === undefined ? null : (targetOf(all, pendUrl)?.id ?? null);
  const [why, setWhy] = useState(false);
  if (pend !== null) current = { host: pend, model: "" };
  const chosen = all.find((t) => t.id === current.host) ?? null;
  const navTarget = nav ? (all.find((t) => t.id === nav.id) ?? null) : null;
  // The server default reader shows its NaviGator model in the same list; picking another model there makes the choice explicit.
  const shown = chosen ?? (current.host === "default" && fallback ? navTarget : null);
  const shownModel = chosen ? current.model : (fallback ?? "");
  const models = shown ? (connected(state, shown.check) ? chatModels(connected(state, shown.check) as ModelOut[]) : null) : null;
  const selected = models?.find((m) => m.id === shownModel);
  const line = readerLines(p, state, roles)[slot - 1];
  const waiting = pend !== null;
  const off = !waiting && !line.problem && line.host === null;

  const setTo = (id: string, model: string): void => {
    const t = all.find((x) => x.id === id);
    if (slot === 1) {
      if (id === "default") return holdChoice(null);
      if (id === "none") return holdChoice({ id: "none" });
      if (t && model) holdChoice({ id: t.local ? "local" : t.id, label: t.label, host: t.host, base_url: t.base_url, model } satisfies Choice);
      return;
    }
    const next = (): Role => {
      if (id === "default") return null;
      if (id === "none") return "none";
      return t && model ? { label: t.label, base_url: t.base_url, model } : null;
    };
    holdRoles({ ...currentRoles(), [which as RoleName]: next() });
  };
  const onModel = (model: string): void => {
    setWhy(false);
    if (current.host === "default" && nav) return model === fallback ? setTo("default", "") : setTo(nav.id, model);
    setTo(current.host, model);
  };
  const onHost = (value: string): void => {
    const t = all.find((x) => x.id === value);
    const raw = t ? connected(keyState(), t.check) : null;
    const first = raw ? chatModels(raw).find(isMeasured) : undefined;
    // Only a measured model may be preselected (measured models come first), and the page says why. Otherwise the user must choose.
    holdPending(slot, null);
    if (first) {
      setWhy(true);
      return setTo(value, first.id);
    }
    setWhy(false);
    if (t && raw) return holdPending(slot, t.base_url);
    setTo(value, "");
  };

  const Check = FIGMA_ICONS["check-circle"];
  const Alert = FIGMA_ICONS.alert;
  return (
    <li className={`wbs-pick${line.problem || waiting ? " bad" : ""}${off ? " off" : ""}`}>
      <span className="wbs-rn" aria-hidden="true">{slot}</span>
      <div className="wbs-ptext">
        <strong id={`${hostId}-t`}>{TITLES[slot]}</strong>
        <span className="wbs-rwhat">{WHAT[slot]}</span>
      </div>
      <div className="wbs-pctl" role="group" aria-labelledby={`${hostId}-t`}>
        <label htmlFor={hostId}>AI host</label>
        <select id={hostId} value={current.host} onChange={(e) => onHost(e.target.value)}>
          <option value="default">{fallback && nav ? `Server default (${short(nav.label)})` : "Server default (none set)"}</option>
          {all.map((t) => {
            const ok = connected(state, t.check) !== null;
            const name = t.local ? `${t.label} (local)` : t.label;
            return <option key={t.id} value={t.id} disabled={!ok}>{ok ? name : `${name} (connect it in step 1)`}</option>;
          })}
          <option value="none">{slot === 1 ? "None: no AI drafting" : slot === 2 ? "None: reader 1 reads alone" : "None: no tie-breaker"}</option>
        </select>
        <label htmlFor={modelId}>Model</label>
        {shown && models ? (
          <select id={modelId} value={shownModel} onChange={(e) => onModel(e.target.value)}>
            {!shownModel ? <option value="">Pick a model</option> : null}
            {models.map((m) => <option key={m.id} value={m.id}>{modelText(m)}{m.id === fallback && current.host === "default" ? " · server default" : ""}</option>)}
          </select>
        ) : shown ? (
          <select id={modelId} value={shownModel} disabled>
            <option value={shownModel}>{shownModel || `Connect ${shown.label} in step 1 to list its models`}</option>
          </select>
        ) : (
          <select id={modelId} value="" disabled>
            <option value="">{current.host === "none" ? "No model: this reader is off" : "No model"}</option>
          </select>
        )}
      </div>
      <span className={`wbs-badge ${line.problem || waiting ? "bad" : line.host ? "good" : "idle"}`}>
        {line.problem || waiting ? <Alert size={14} aria-hidden="true" /> : line.host ? <Check size={14} aria-hidden="true" /> : null}
        {line.problem || waiting ? "Not ready" : line.host ? "Ready" : "Off"}
      </span>
      {waiting ? <p className="wbs-cerr wbs-pprob">Pick a model for this reader: this host has no measured model, so none is chosen for you.</p> : null}
      {!waiting && line.problem ? <p className="wbs-cerr wbs-pprob">{line.problem}</p> : null}
      {why && !waiting && selected && isMeasured(selected) ? <p className="wbs-rwhat wbs-pprob">Preselected: the first measured model on this host. You can pick another.</p> : null}
      {selected?.score && isMeasured(selected) ? <p className="wbs-rwhat wbs-pprob">{SCORE_DEFINITION} {selected.score.note || SEEN_NOTE}</p> : selected ? <p className="wbs-rwhat wbs-pprob">Not measured: no score on the answer-key bills.</p> : null}
    </li>
  );
}

/** Settings, live: connect hosts, then pick the three readers, then the summary the draft will use. */
export function AiSetup({ providers, back }: { providers: Providers; back?: React.ReactNode }): React.JSX.Element {
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const s1 = useId();
  const s2 = useId();
  const anyKey = Object.keys(state.hosts).length > 0;
  // The default host, Claude and OpenAI first; the other allowlisted hosts fold away until one is used.
  const main = providers.hosts.filter((h) => MAIN_HOSTS.has(h.id) || serverKeyed(providers, h));
  const more = providers.hosts.filter((h) => !main.includes(h));
  const moreOpen = more.some((h) => state.checks[h.host] !== undefined || h.host in state.hosts);
  return (
    <div className="wbs-setup">
      <section className="wbs-step" aria-labelledby={s1}>
        <h2 id={s1}><span className="wbs-snum" aria-hidden="true">1</span>Connect your AI hosts</h2>
        <p className="wbs-sintro">Paste an API key for each host you want to use and press Check key, or add a model running on this computer. Each key is tried at once against the host's model list; only a key the host accepts is kept, in this tab's memory.</p>
        <ul className="wbs-conns">
          {main.map((h) => <Connection key={h.id} p={providers} h={h} />)}
          <LocalModels p={providers} />
        </ul>
        {more.length ? (
          <details className="wbs-more" open={moreOpen || undefined}>
            <summary>{`More AI hosts (${more.length}): ${more.map((h) => short(h.label)).join(", ")}`}</summary>
            <ul className="wbs-conns">
              {more.map((h) => <Connection key={h.id} p={providers} h={h} />)}
            </ul>
          </details>
        ) : null}
        {anyKey ? <p className="wbs-forgetall"><button type="button" className="btn secondary m" onClick={forgetAllKeys}>Forget all keys now</button></p> : null}
      </section>
      <section className="wbs-step" aria-labelledby={s2}>
        <h2 id={s2}><span className="wbs-snum" aria-hidden="true">2</span>Choose a model for each reader</h2>
        <p className="wbs-sintro">Each reader can use any connected host and any model it lists; measured models come first with their score on the answer-key bills. Choices apply at once.</p>
        <ol className="wbs-picks">
          {([1, 2, 3] as const).map((n) => <ReaderPick key={n} p={providers} slot={n} />)}
        </ol>
        {back}
      </section>
    </div>
  );
}
