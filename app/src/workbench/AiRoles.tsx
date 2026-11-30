// The three AI readers on Settings (team lead decision 6, 2026-11-23; picker 2026-11-29): reader 1 is the provider chosen above,
// readers 2 and 3 (the tie-breaker) are picked here: a host from the allowed list and one of its live models (GET /llm/models),
// measured ones first with their reader score. A reader on another host than reader 1 holds its own key, in page memory only (keyStore).
// ReadersSummary shows the three as the next draft will use them; Draft rules shows the same list before a draft starts.
// Made by the lead for step 6 of the extraction proof plan (2026-11-24).
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { ApiError, type ModelOut, type Providers } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { useApi } from "./client";
import { currentRoles, holdRoleKey, holdRoles, keyState, roleListKey, type Role, type RoleName, type Roles, subscribe } from "./keyStore";
import { readerLines } from "./readers";

const NAMES: Record<RoleName, string> = { second: "Reader 2", tiebreak: "Reader 3 (tie-breaker)" };
const WHAT: Record<RoleName, string> = {
  second: "Reads every piece too; a rule on a field the model uses is kept when both readers agree.",
  tiebreak: "Reads only the pieces where readers 1 and 2 disagree; a rule two of three give is kept. The rest go to review.",
};
const NAVIGATOR = "api.ai.it.ufl.edu";

function scoreText(m: ModelOut): string {
  const s = m.score;
  return s ? `${m.id} (measured: ${s.exact} of ${s.model_rules} exact, ${s.wrong} wrong)` : `${m.id} (not measured)`;
}

/** The three readers the next draft uses, with a warning on any reader that still needs a key. */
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

function RolePicker({ which, providers, roles }: { which: RoleName; providers: Providers; roles: Roles }): React.JSX.Element {
  const api = useApi();
  const hostId = useId();
  const modelId = useId();
  const keyId = useId();
  const role = roles[which];
  const fallback = providers.roles?.[which] ?? null;
  const [host, setHost] = useState<string>(role === null ? "default" : role === "none" ? "none" : (providers.hosts.find((h) => role.base_url.includes(h.host))?.id ?? "default"));
  const [list, setList] = useState<ModelOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const state = useSyncExternalStore(subscribe, keyState, keyState);
  const chosen = providers.hosts.find((h) => h.id === host) ?? null;
  const ownTail = state.roleTails[which];
  const listKey = chosen ? roleListKey(which, chosen.host) : undefined;
  const needsKey = chosen !== null && chosen.host !== NAVIGATOR && listKey === undefined;

  useEffect(() => {
    setList(null);
    setError(null);
    if (chosen === null || needsKey) return;
    let live = true;
    api
      .listModels(chosen.id, chosen.host === NAVIGATOR ? undefined : listKey)
      .then((r) => live && setList(r.models))
      .catch((e: unknown) => live && setError(e instanceof ApiError ? e.reason : String(e)));
    return () => {
      live = false;
    };
    // listKey changes only when a key is held or forgotten (keyStore), never per keystroke.
  }, [api, chosen, needsKey, listKey]);

  const set = (next: Role): void => holdRoles({ ...currentRoles(), [which]: next });
  const onHost = (value: string): void => {
    setHost(value);
    if (value === "default") set(null);
    else if (value === "none") set("none");
  };
  const onModel = (model: string): void => {
    if (chosen && model) set({ label: chosen.label, base_url: chosen.base_url, model });
  };
  const holdKey = (): void => {
    holdRoleKey(which, typed);
    setTyped("");
  };
  const picked = role !== null && role !== "none" ? role.model : "";
  const label = chosen?.label.replace(/ \(default\)$/, "") ?? "";
  return (
    <fieldset className="wbs-role" role="group" aria-label={NAMES[which]}>
      <legend>{NAMES[which]}</legend>
      <p className="wbs-rolewhat">{WHAT[which]}</p>
      <label htmlFor={hostId}>Host</label>
      <select id={hostId} value={host} onChange={(e) => onHost(e.target.value)}>
        <option value="default">{fallback ? `Server default: ${fallback} on UF NaviGator` : "Server default (none)"}</option>
        <option value="none">{which === "second" ? "None: reader 1 reads alone" : "None: no tie-breaker"}</option>
        {providers.hosts.map((h) => <option key={h.id} value={h.id}>{h.label}</option>)}
      </select>
      {chosen && chosen.host !== NAVIGATOR ? (
        <div className="wbs-rolekey">
          <label htmlFor={keyId}>{`Your ${label} key for ${NAMES[which].toLowerCase()}`}</label>
          <div className="wbs-rolekeyrow">
            <input id={keyId} type="password" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} autoCapitalize="off" autoCorrect="off" placeholder={ownTail ? `held: ••••${ownTail}` : listKey ? "uses reader 1's key (same host)" : "paste the key"} />
            <button type="button" className="btn secondary m" disabled={!typed.trim()} onClick={holdKey}>Hold key</button>
            {ownTail ? <button type="button" className="btn ghost m" onClick={() => holdRoleKey(which, "")}>Forget</button> : null}
          </div>
          <p className="wb-why">Held in this tab only and sent only with this reader&apos;s requests; a reload forgets it.</p>
        </div>
      ) : null}
      {needsKey && chosen ? <p className="wb-why">{`Hold your ${label} key first; the model list comes from ${chosen.host} with it.`}</p> : null}
      {error ? <p className="wb-why bad">{error}</p> : null}
      {list ? (
        <>
          <label htmlFor={modelId}>Model</label>
          <select id={modelId} value={picked} onChange={(e) => onModel(e.target.value)}>
            <option value="">Pick a model</option>
            {list.map((m) => <option key={m.id} value={m.id}>{scoreText(m)}</option>)}
          </select>
        </>
      ) : null}
    </fieldset>
  );
}

export function AiRoles({ providers, back }: { providers: Providers; back?: React.ReactNode }): React.JSX.Element {
  const headId = useId();
  const roles = useSyncExternalStore(subscribe, currentRoles, currentRoles);
  return (
    <section className="wbs-roles" aria-labelledby={headId}>
      <h2 id={headId}>The three AI readers</h2>
      <p>
        Three AI models read the bill. Reader 1 is the provider chosen above; pick readers 2 and 3 here from any allowed host (UF NaviGator,
        Claude, OpenAI, ...). Models are listed live from each host; measured ones come first with their score on the answer-key bills.
        Choices and keys are held in this tab only.
      </p>
      <ReadersSummary providers={providers} />
      <RolePicker which="second" providers={providers} roles={roles} />
      <RolePicker which="tiebreak" providers={providers} roles={roles} />
      {back}
    </section>
  );
}
