// The in-site links the D1 and M1 frames draw (docs/design/figma-v2/links.json), as routes.json writes each destination route, and the
// rule that decides whether a link renders. Session F2 made it (WP1). A link renders when its route is registered in the app (a built
// page), or in the Vite mode figma, where every drawn action renders as drawn (RUNBOOK-v3 section 5.0 Actions); otherwise it is left out.
import { matchPath } from "react-router";
import { appRoutes } from "../../routes/app";
import { withBase } from "../../routes/basename";

/** routes.json route of each destination frame these pages link to (copied; app/src/pages/home/links.test.ts checks it). */
export const DEST = {
  d2: "/fl/:bill/:run?view=map&run_hash=<run_hash>",
  d2b: "/fl/:bill/:run?view=table&run_hash=<run_hash>",
  d4: "/fl/:bill/:run/compare?run_hash=<run_hash>",
  d5: "/fl/:bill/:run/rules?run_hash=<run_hash>",
  d6: "/how-it-works",
  d7: "/fl/:bill/:run/reproduce?run_hash=<run_hash>",
  d8: "/fl/:bill/:run/note?run_hash=<run_hash>",
  d9: "/fl/:bill/:run/why?run_hash=<run_hash>",
  m2: "/fl/:bill/:run?run_hash=<run_hash>",
  m3: "/fl/:bill/:run?run_hash=<run_hash>",
  m7: "/fl/:bill/:run/rules?run_hash=<run_hash>",
  m8: "/workbench/projects/:id/review",
} as const;
export type Dest = keyof typeof DEST;

/** The readable route aliases: :bill and :run (06-DESIGN D-3.3), :id for a workbench project. Unknown values leave the link out. */
export type RouteParams = { bill?: string; run?: string; run_hash: string; id?: string };

const FIGMA = import.meta.env.MODE === "figma";

/** The filled href, or null when a placeholder has no value. */
export function fill(route: string, p: RouteParams): string | null {
  let missing = false;
  const out = route
    .replace(/:(bill|run|id)\b/g, (_, k: "bill" | "run" | "id") => p[k] ?? ((missing = true), ""))
    .replace(/<run_hash>/g, () => p.run_hash);
  return missing ? null : out;
}

/** True when the path part of href matches a registered route (the page exists in this build). */
export function isBuilt(href: string): boolean {
  const path = href.split("?")[0];
  return appRoutes.some((r) => matchPath({ path: r.path, end: true }, path) !== null);
}

/** The href a drawn link gets, or null when it must not render (unbuilt destination outside the Vite mode figma, or a missing alias). */
export function linkTo(dest: Dest, p: RouteParams): string | null {
  const href = fill(DEST[dest], p);
  if (href === null) return null;
  // V23 deploy: these are plain anchors, so they carry the build's base themselves (the identity in the default build).
  return FIGMA || isBuilt(href) ? withBase(href) : null;
}
