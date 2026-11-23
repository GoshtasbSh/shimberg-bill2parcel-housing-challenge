// The address and return target of the workbench login page (/workbench?login, a view of the lazy /workbench entry, so the first
// route's route registry gains no bytes): only a same-origin /workbench path is ever followed, so a crafted ?next= link cannot
// send a user off the site after login (no open redirect). Session V23 (deploy, lead GO on item 4) made it.
const HOME = "/workbench";
const PROBE = "https://b2p.invalid";

/** A same-origin /workbench path (with its query and hash) from an untrusted ?next= value, else "/workbench". */
export function safeReturn(raw: string | null | undefined): string {
  if (typeof raw !== "string" || raw.length > 2048) return HOME;
  // A plain app path only: no scheme, no "//" host, no backslash (browsers read it as "/"), no control or space characters.
  if (!/^\/workbench(?:[/?#]|$)/.test(raw) || raw.includes("//") || /[\\\s\u0000-\u001f\u007f]/.test(raw)) return HOME;
  let u: URL;
  try {
    u = new URL(raw, PROBE);
  } catch {
    return HOME;
  }
  // After the URL parser resolves dot segments and %2e: still this origin, still under /workbench, and not the login view itself.
  if (u.origin !== PROBE || !/^\/workbench(?:\/|$)/.test(u.pathname) || u.searchParams.has("login")) return HOME;
  return u.pathname + u.search + u.hash;
}

/** The login page's href for a refused page: the current app path as the return target. */
export const loginHref = (here: string): string => `${HOME}?login&next=${encodeURIComponent(here)}`;
