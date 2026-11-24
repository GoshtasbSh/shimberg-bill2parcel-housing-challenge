// The AI roles on Settings: the second reader and the tie-breaker of a pieces compile. Each shows the server's default, or a host and
// one of its live models (GET /llm/models), measured ones first with their reader score over the answer-key bills. The pick is held in
// page memory (keyStore) and sent with the next compile; a host other than the server's NaviGator needs the key held above. Made by
// the lead for step 6 of the extraction proof plan (2026-11-24).
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { ApiError, type ModelOut, type Providers } from "../api/workbench";
import { useApi } from "./client";
import { currentRoles, holdRoles, keyState, listKey, type Role, type Roles, subscribe } from "./keyStore";

type Which = "second" | "tiebreak";
const NAMES: Record<Which, string> = { second: "Second reader", tiebreak: "Tie-breaker" };
const WHAT: Record<Which, string> = {
  second: "Reads every piece too; a rule on a field the model uses is kept when both readers agree.",
  tiebreak: "Reads only the pieces where the two readers disagree; a rule two of three give is kept. The rest go to review.",
};
const NAVIGATOR = "api.ai.it.ufl.edu";

function scoreText(m: ModelOut): string {
  const s = m.score;
  return s ? `${m.id} (measured: ${s.exact} of ${s.model_rules} exact, ${s.wrong} wrong)` : `${m.id} (not measured)`;
}

function RolePicker({ which, providers, roles }: { which: Which; providers: Providers; roles: Roles }): React.JSX.Element {
  const api = useApi();
  const hostId = useId();
  const modelId = useId();
  const role = roles[which];
  const fallback = providers.roles?.[which] ?? null;
  const [host, setHost] = useState<string>(role === null ? "default" : role === "none" ? "none" : (providers.hosts.find((h) => role.base_url.includes(h.host))?.id ?? "default"));
  const [list, setList] = useState<ModelOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { hasKey } = useSyncExternalStore(subscribe, keyState, keyState);
  const chosen = providers.hosts.find((h) => h.id === host) ?? null;
  const needsKey = chosen !== null && chosen.host !== NAVIGATOR && !hasKey;

  useEffect(() => {
    setList(null);
    setError(null);
    if (chosen === null || needsKey) return;
    let live = true;
    api
      .listModels(chosen.id, chosen.host === NAVIGATOR ? undefined : listKey())
      .then((r) => live && setList(r.models))
      .catch((e: unknown) => live && setError(e instanceof ApiError ? e.reason : String(e)));
    return () => {
      live = false;
    };
  }, [api, chosen, needsKey]);

  const set = (next: Role): void => holdRoles({ ...currentRoles(), [which]: next });
  const onHost = (value: string): void => {
    setHost(value);
    if (value === "default") set(null);
    else if (value === "none") set("none");
  };
  const onModel = (model: string): void => {
    if (chosen && model) set({ label: chosen.label, base_url: chosen.base_url, model });
  };
  const picked = role !== null && role !== "none" ? role.model : "";
  return (
    <fieldset className="wbs-role" role="group" aria-label={NAMES[which]}>
      <legend>{NAMES[which]}</legend>
      <p className="wbs-rolewhat">{WHAT[which]}</p>
      <label htmlFor={hostId}>Host</label>
      <select id={hostId} value={host} onChange={(e) => onHost(e.target.value)}>
        <option value="default">{fallback ? `Server default: ${fallback} on UF NaviGator` : "Server default (none)"}</option>
        {which === "second" ? <option value="none">None: one reader only</option> : null}
        {providers.hosts.map((h) => <option key={h.id} value={h.id}>{h.label}</option>)}
      </select>
      {needsKey && chosen ? <p className="wb-why">{`Hold your ${chosen.label} key above first; it is used only for the requests that need it.`}</p> : null}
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

export function AiRoles({ providers }: { providers: Providers }): React.JSX.Element {
  const headId = useId();
  const roles = useSyncExternalStore(subscribe, currentRoles, currentRoles);
  return (
    <section className="wbs-roles" aria-labelledby={headId}>
      <h2 id={headId}>AI roles</h2>
      <p>
        The provider above is the first reader. Models are listed live from each host; measured ones come first with their score on the
        answer-key bills. Choices are held in this tab only.
      </p>
      <RolePicker which="second" providers={providers} roles={roles} />
      <RolePicker which="tiebreak" providers={providers} roles={roles} />
    </section>
  );
}
