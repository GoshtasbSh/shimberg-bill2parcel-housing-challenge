// The A1-2 key holder: the user's model choice and key live in one page-memory variable of this module, never in localStorage,
// sessionStorage, IndexedDB, cookies, the URL, a service worker or React state; a reload or a closed tab forgets them. Pages read only
// keyState() (the choice, whether a key is held and its last four characters). Session V28b made it (WP1).
import type { components } from "../api/types";

type ProviderChoice = components["schemas"]["ProviderChoice"];

/** A provider the user picked on Settings: an allowlisted host or a local loopback model with a model id, or None (no AI). */
export type Choice = { id: string; label: string; host: string; base_url: string; model: string } | { id: "none" };
export type KeyState = { choice: Choice | null; hasKey: boolean; tail: string | null };
/** What one compile sends: {} = the server default; provider and key = the user's choice; null = None (no compile). */
export type CompileAuth = { provider?: ProviderChoice; key?: string } | null;

// The only copy of the key in the page. Not exported: every reader goes through compileAuth() or keyState().
let held: { choice: Choice | null; key: string | null } = { choice: null, key: null };
let snapshot: KeyState = { choice: null, hasKey: false, tail: null };
const listeners = new Set<() => void>();

function changed(): void {
  const k = held.key;
  snapshot = { choice: held.choice, hasKey: k !== null, tail: k === null ? null : k.slice(-4) };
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
  if (c === null) return {};
  if (!("host" in c)) return null;
  const provider = { base_url: c.base_url, model: c.model };
  return held.key === null ? { provider } : { provider, key: held.key };
}
