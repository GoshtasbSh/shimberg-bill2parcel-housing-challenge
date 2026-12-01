// The three AI readers of a draft (team lead decision 6, 2026-11-23; picker and pre-draft check 2026-11-29): reader 1 reads every
// piece, reader 2 reads every piece too, reader 3 (the tie-breaker) reads only the pieces where 1 and 2 disagree. This module turns the
// server's defaults (GET /llm/providers) and the choices held in this tab (keyStore) into one line per reader, the same way the server
// resolves them at compile time: the default readers 2 and 3 ride along only when reader 1 is on the server's NaviGator host.
import type { Providers } from "../api/workbench";
import { hostOf, type KeyState, type Roles } from "./keyStore";

export type ReaderLine = {
  n: 1 | 2 | 3;
  title: string;
  what: string;
  /** The host label and model, or a plain "None" sentence. */
  name: string;
  host: string | null;
  model: string | null;
  /** True for a server default (no choice held in this tab). */
  byDefault: boolean;
  /** Why this reader cannot run yet (a key is missing), or null. */
  problem: string | null;
};

const WHAT: Record<1 | 2 | 3, string> = {
  1: "Reads every piece of the bill and answers every question.",
  2: "Reads every piece too; a rule both readers give is kept as agreed.",
  3: "Reads only the pieces where readers 1 and 2 disagree; a rule two of three give is kept, the rest go to you.",
};
const TITLE: Record<1 | 2 | 3, string> = { 1: "Reader 1", 2: "Reader 2", 3: "Reader 3 (tie-breaker)" };

function hostLabel(p: Providers, host: string | null): string {
  const h = p.hosts.find((x) => x.host === host);
  return h ? h.label.replace(/ \(default\)$/, "") : (host ?? "unknown host");
}

/** The three readers as the next draft would use them. */
export function readerLines(p: Providers, state: KeyState, roles: Roles): ReaderLine[] {
  const nav = p.default.kind === "navigator" ? p.default.host : null;
  const c = state.choice;
  const off = c !== null && !("host" in c);
  const r1Host = c === null ? nav : off ? null : c.host;
  const r1Model = c === null ? p.default.model : off ? null : c.model;
  const serverNav = (h: string | null) => h !== null && h === nav && p.default.server_key;
  const local = (h: string | null) => h === "127.0.0.1" || h === "localhost";
  const r1Key = c === null ? p.default.server_key : off || serverNav(c.host) || local(c.host) || state.hasKey;
  const out: ReaderLine[] = [
    {
      n: 1,
      title: TITLE[1],
      what: WHAT[1],
      name: off ? "None: no AI drafting (you add rules by hand)" : `${c !== null && "label" in c && local(c.host) ? c.label : hostLabel(p, r1Host)} · ${r1Model ?? "model not set"}`,
      host: r1Host,
      model: r1Model,
      byDefault: c === null,
      problem: off ? "AI drafting is off: pick a reader 1 model in Settings." : r1Key ? null : `Needs your ${hostLabel(p, r1Host)} key.`,
    },
  ];
  const defaultsRide = r1Host !== null && r1Host === nav;
  const role = (which: "second" | "tiebreak", n: 2 | 3): ReaderLine => {
    const r = roles[which];
    const fallback = which === "second" ? (p.roles?.second ?? null) : (p.roles?.tiebreak ?? null);
    const secondOff = roles.second === "none" || (roles.second === null && !defaultsRide);
    if (off || r === "none" || (n === 3 && secondOff) || (r === null && (!defaultsRide || !fallback))) {
      return { n, title: TITLE[n], what: WHAT[n], name: n === 2 ? "None: reader 1 reads alone" : "None: no tie-breaker", host: null, model: null, byDefault: r === null, problem: null };
    }
    if (r === null) return { n, title: TITLE[n], what: WHAT[n], name: `${hostLabel(p, nav)} · ${fallback}`, host: nav, model: fallback ?? null, byDefault: true, problem: null };
    const host = hostOf(r.base_url);
    const keyed = serverNav(host) || local(host) || (host !== null && host in state.hosts);
    return { n, title: TITLE[n], what: WHAT[n], name: `${local(host) ? r.label : hostLabel(p, host)} · ${r.model}`, host, model: r.model, byDefault: false, problem: keyed ? null : `Needs your ${hostLabel(p, host)} key.` };
  };
  out.push(role("second", 2), role("tiebreak", 3));
  // Host chosen, model not picked yet: a real not-ready state naming the reader (live test 2026-11-30 BUG-6).
  for (const l of out) if (state.pending?.[l.n]) l.problem = `Reader ${l.n} has no model picked.`;
  return out;
}

/** A path Settings may send the user back to: a project's Draft rules page only (never an outside address). */
export function safeBack(back: string | null): string | null {
  return back !== null && /^\/workbench\/projects\/[A-Za-z0-9._-]+\/draft$/.test(back) ? back : null;
}
