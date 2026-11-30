// The A1-2 key holder: the user's model choices and keys live in page-memory variables of this module, never in localStorage,
// sessionStorage, IndexedDB, cookies, the URL, a service worker or React state; a reload or a closed tab forgets them. Pages read only
// keyState() (the choices, which hosts hold a key and its last four characters, and each host's key check). Session V28b made it (WP1);
// team lead 2026-11-29: one key per model host (UF NaviGator, Claude, OpenAI, ...), checked once on Settings and then shared by every
// reader on that host, so each of the three readers can sit on any connected host.
import type { components } from "../api/types";
import type { ModelOut } from "../api/workbench";

type ProviderChoice = components["schemas"]["ProviderChoice"];

/** Reader 1 as picked on Settings: an allowlisted host or a local loopback model with a model id, or None (no AI). */
export type Choice = { id: string; label: string; host: string; base_url: string; model: string } | { id: "none" };
/** One host's key check: the host answered GET /models (with the user's key or the server's), or refused, or is being asked. */
export type HostCheck =
  | { state: "checking" }
  | { state: "ok"; models: ModelOut[]; by: "you" | "server" }
  | { state: "bad"; reason: string };
/** A local model server the user added on Settings (Ollama, LM Studio, llama.cpp, ...): a loopback base url and a name. */
export type LocalServer = { label: string; base_url: string };
/** hosts: the last four characters of each held key (by host name, or by base url for a local server); checks: each connection's
 * last key check (never a key); locals: the local model servers added in this tab. */
export type KeyState = { choice: Choice | null; hasKey: boolean; tail: string | null; hosts: Record<string, string>; checks: Record<string, HostCheck>; locals: LocalServer[] };
/** Step 6: reader 2 or 3 as set: a host and model, "none" (no such reader), or null (the server's default reader). */
export type Role = { label: string; base_url: string; model: string } | "none" | null;
export type Roles = { second: Role; tiebreak: Role };
/** What one compile sends: {} = the server default; provider and key = the user's choice; null = None (no compile). */
export type CompileAuth = {
  provider?: ProviderChoice;
  key?: string;
  roles?: { second?: ProviderChoice; tiebreak?: ProviderChoice; one_reader?: boolean; no_tiebreak?: boolean };
  roleKeys?: { second?: string; tiebreak?: string };
} | null;
export type RoleName = "second" | "tiebreak";

// The only copies of the keys in the page, one per host name. Not exported: every reader goes through compileAuth(), keyFor() or keyState().
let keys = new Map<string, string>();
let choice: Choice | null = null;
let roles: Roles = { second: null, tiebreak: null };
let checks: Record<string, HostCheck> = {};
let locals: LocalServer[] = [];
let snapshot: KeyState = { choice: null, hasKey: false, tail: null, hosts: {}, checks: {}, locals: [] };
const listeners = new Set<() => void>();

/** The host name of a base url ("https://api.anthropic.com/v1" gives "api.anthropic.com"). */
export function hostOf(baseUrl: string): string | null {
  return /^https?:\/\/([^/:]+)/.exec(baseUrl)?.[1] ?? null;
}

/** The held key for a base url: a local server's own key (by base url), else its host's key. */
function keyOfUrl(baseUrl: string): string | undefined {
  const h = hostOf(baseUrl);
  return keys.get(baseUrl) ?? (h === null ? undefined : keys.get(h));
}

function changed(): void {
  const k = choice !== null && "host" in choice ? (keyOfUrl(choice.base_url) ?? null) : null;
  const hosts: Record<string, string> = {};
  for (const [h, v] of keys) hosts[h] = v.slice(-4);
  snapshot = { choice, hasKey: k !== null, tail: k === null ? null : k.slice(-4), hosts, checks, locals };
  for (const l of listeners) l();
}

/** Picks reader 1 (null = the server default). Held keys are kept: the user forgets them on Settings. */
export function holdChoice(next: Choice | null): void {
  choice = next;
  changed();
}

/** Holds a key for one host (a blank one forgets it). Every reader on that host uses it. */
export function holdHostKey(host: string, key: string): void {
  const k = key.trim();
  const next = new Map(keys);
  if (k === "") next.delete(host);
  else next.set(host, k);
  keys = next;
  if (k === "" && checks[host]?.state === "ok" && (checks[host] as { by: string }).by === "you") setCheckQuiet(host, null);
  changed();
}

export function forgetHostKey(host: string): void {
  holdHostKey(host, "");
}

/** Forgets every held key at once (None on Settings, or "Forget all keys"). */
export function forgetAllKeys(): void {
  keys = new Map();
  const next: Record<string, HostCheck> = {};
  for (const [h, c] of Object.entries(checks)) if (!(c.state === "ok" && c.by === "you")) next[h] = c;
  checks = next;
  changed();
}

/** The held key for one request that lists a host's models (the key check); never stored elsewhere. */
export function keyFor(host: string): string | undefined {
  return keys.get(host);
}

function setCheckQuiet(host: string, c: HostCheck | null): void {
  const next = { ...checks };
  if (c === null) delete next[host];
  else next[host] = c;
  checks = next;
}

/** Records one host's key check (null clears it). */
export function setCheck(host: string, c: HostCheck | null): void {
  setCheckQuiet(host, c);
  changed();
}

/** Adds (or renames) a local model server; the same base url is kept once. */
export function addLocal(server: LocalServer): void {
  locals = [...locals.filter((l) => l.base_url !== server.base_url), server];
  changed();
}

/** Removes a local model server with its key and check. */
export function removeLocal(baseUrl: string): void {
  locals = locals.filter((l) => l.base_url !== baseUrl);
  const next = new Map(keys);
  next.delete(baseUrl);
  keys = next;
  setCheckQuiet(baseUrl, null);
  changed();
}

export function holdRoles(next: Roles): void {
  roles = next;
  changed();
}

export function currentRoles(): Roles {
  return roles;
}

export function currentChoice(): Choice | null {
  return choice;
}

/** The current state for the pages: never a key. A stable object between changes (useSyncExternalStore). */
export function keyState(): KeyState {
  return snapshot;
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** What the next compile sends: each reader's own host key, never a key for a host no reader uses. */
export function compileAuth(): CompileAuth {
  const c = choice;
  const r = roleBody();
  const rk = roleKeyBody();
  if (c === null) return r ? { roles: r, ...rk } : {};
  if (!("host" in c)) return null;
  const provider = { base_url: c.base_url, model: c.model };
  const key = keyOfUrl(c.base_url);
  const auth = key === undefined ? { provider } : { provider, key };
  return r ? { ...auth, roles: r, ...rk } : auth;
}

/** Readers 2 and 3 carry the key held for their own host, if one is held. */
function roleKeyBody(): { roleKeys?: { second?: string; tiebreak?: string } } {
  const out: { second?: string; tiebreak?: string } = {};
  for (const which of ["second", "tiebreak"] as const) {
    const r = roles[which];
    if (r === null || r === "none") continue;
    const k = keyOfUrl(r.base_url);
    if (k !== undefined) out[which] = k;
  }
  return Object.keys(out).length ? { roleKeys: out } : {};
}

/** The roles part of a compile body: nothing when both are the server default. */
function roleBody(): { second?: ProviderChoice; tiebreak?: ProviderChoice; one_reader?: boolean; no_tiebreak?: boolean } | undefined {
  const { second, tiebreak } = roles;
  if (second === null && tiebreak === null) return undefined;
  if (second === "none") return { one_reader: true };
  const out: { second?: ProviderChoice; tiebreak?: ProviderChoice; one_reader?: boolean; no_tiebreak?: boolean } = {};
  if (second !== null) out.second = { base_url: second.base_url, model: second.model };
  if (tiebreak !== null && tiebreak !== "none") out.tiebreak = { base_url: tiebreak.base_url, model: tiebreak.model };
  if (tiebreak === "none") out.no_tiebreak = true;
  return out;
}
