// The router basename and plain-anchor hrefs under Vite's base (import.meta.env.BASE_URL), so a static build made with
// `--base /<path>/` serves under that path. Session V23 (deploy task) made it; the default base "/" folds both away at build time.
export function routerBasename(base: string): string {
  if (!base.startsWith("/")) return "/";
  const trimmed = base.replace(/\/+$/, "");
  return trimmed === "" ? "/" : trimmed;
}

/** href under base: "/results" becomes "/bill2parcel/results" for base "/bill2parcel/"; other links are kept. */
export function prefixed(href: string, base: string): string {
  const root = routerBasename(base);
  if (root === "/" || !href.startsWith("/") || href.startsWith("//")) return href;
  if (href === root || href.startsWith(`${root}/`)) return href;
  return `${root}${href}`;
}

const BASE = import.meta.env.BASE_URL;
/** The app's router basename: "/" in the default build (a constant the minifier keeps as is). */
export const APP_BASENAME: string = BASE === "/" ? "/" : routerBasename(BASE);
/** A plain anchor's href under the build's base; the identity in the default build. */
export const withBase: (href: string) => string = BASE === "/" ? (h) => h : (h) => prefixed(h, BASE);
