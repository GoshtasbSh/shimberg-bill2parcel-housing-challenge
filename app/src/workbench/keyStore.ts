// The A1-2 key holder: the user's model choice and key live in one page-memory variable of this module, never in localStorage,
// sessionStorage, IndexedDB, cookies, the URL, a service worker or React state; a reload or a closed tab forgets them. Pages read only
// keyState() (the choice, whether a key is held and its last four characters). Session V28b made it (WP1).
import type { components } from "../api/types";

type ProviderChoice = components["schemas"]["ProviderChoice"];

/** A provider the user picked on Settings: an allowlisted host or a local loopback model with a model id, or None (no AI). */
export type Choice = { id: string; label: string; host: string; base_url: string; model: string } | { id: "none" };
/** roleTails (team lead 2026-11-29): the last four characters of the second reader's and tie-breaker's own keys, if held. */
export type KeyState = { choice: Choice | null; hasKey: boolean; tail: string | null; roleTails: { second: string | null; tiebreak: string | null } };
/** Step 6: an AI role the user set: a host and model, "none" (no such role), or null (the server's default role). */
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

// The only copy of the key in the page. Not exported: every reader goes through compileAuth() or keyState().
let held: { choice: Choice | null; key: string | null } = { choice: null, key: null };
let snapshot: KeyState = { choice: null, hasKey: false, tail: null, roleTails: { second: null, tiebreak: null } };
// Team lead 2026-11-29: a reader on another host than reader 1 may hold its own key, in page memory only, like the main key.
let roleKeys: { second: string | null; tiebreak: string | null } = { second: null, tiebreak: null };
// Step 6: the AI roles; null keeps the server's default role. Page memory only, like the choice.
let roles: Roles = { second: null, tiebreak: null };
const listeners = new Set<() => void>();

function changed(): void {
  const k = held.key;
  snapshot = { choice: held.choice, hasKey: k !== null, tail: k === null ? null : k.slice(-4), roleTails: { second: roleKeys.second?.slice(-4) ?? null, tiebreak: roleKeys.tiebreak?.slice(-4) ?? null } };
  for (const l of listeners) l();
}

/** Picks the provider (null = the server default). The held key is kept: the user forgets it with Forget key now. */
export function holdChoice(choice: Choice | null): void {
  held = { ...held, choice };
  changed();
}

/** Holds a key typed on Settings; a blank one holds nothing. */
export function holdKey(key: string): void {
  const k = key.trim();
  held = { ...held, key: k === "" ? null : k };
  changed();
}

export function forgetKey(): void {
  held = { ...held, key: null };
  changed();
}

/** Holds a reader's own key (a blank one forgets it); used only for that reader's requests. */
export function holdRoleKey(which: RoleName, key: string): void {
  const k = key.trim();
  roleKeys = { ...roleKeys, [which]: k === "" ? null : k };
  changed();
}

export function forgetRoleKeys(): void {
  roleKeys = { second: null, tiebreak: null };
  changed();
}

/** The key one reader's model list asks with: its own key, else reader 1's key when reader 1 is on the same host. */
export function roleListKey(which: RoleName, host: string): string | undefined {
  const own = roleKeys[which];
  if (own !== null) return own;
  const c = held.choice;
  return c !== null && "host" in c && c.host === host ? (held.key ?? undefined) : undefined;
}

export function holdRoles(next: Roles): void {
  roles = next;
  changed();
}

export function currentRoles(): Roles {
  return roles;
}

/** The held key for one request that lists a host's models (the AI roles picker); never stored elsewhere. */
export function listKey(): string | undefined {
  return held.key ?? undefined;
}

export function currentChoice(): Choice | null {
  return held.choice;
}

/** The current state for the pages: never the key itself. A stable object between changes (useSyncExternalStore). */
export function keyState(): KeyState {
  return snapshot;
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** What the next compile sends; the key only with a chosen provider (the server default never takes the user's key). */
export function compileAuth(): CompileAuth {
  const c = held.choice;
  const r = roleBody();
  const rk = roleKeyBody();
  if (c === null) return r ? { roles: r, ...(held.key !== null && usesKey() ? { key: held.key } : {}), ...rk } : {};
  if (!("host" in c)) return null;
  const provider = { base_url: c.base_url, model: c.model };
  const auth = held.key === null ? { provider } : { provider, key: held.key };
  return r ? { ...auth, roles: r, ...rk } : auth;
}

/** The readers' own keys, each only for a role set on a host other than the server's NaviGator. */
function roleKeyBody(): { roleKeys?: { second?: string; tiebreak?: string } } {
  const out: { second?: string; tiebreak?: string } = {};
  for (const which of ["second", "tiebreak"] as const) {
    const r = roles[which];
    const k = roleKeys[which];
    if (k !== null && r !== null && r !== "none" && !r.base_url.includes("api.ai.it.ufl.edu")) out[which] = k;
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

/** A role on a host other than the server's NaviGator needs the held key in the compile request. */
function usesKey(): boolean {
  return [roles.second, roles.tiebreak].some((r) => r !== null && r !== "none" && !r.base_url.includes("api.ai.it.ufl.edu"));
}
