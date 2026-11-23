// The ARCH-18 per-route document.title "Question · County · Bill" (06-DESIGN D-3.3). Session V28 made it (BN-1).
// RouteTitle is mounted once in App.tsx: the Question comes from the route pattern, the Bill from the readable :bill alias of a run
// route, and the County only from the run's validated place list (DataSource shell), loaded only when the route has ?geo=.
import { useEffect, useState } from "react";
import { matchPath, useLocation } from "react-router";
import { SHELL } from "../content/shell";
import { TITLES } from "../content/titles";
import { useDataSource } from "./context";
import { isRunHash } from "./source";
import { billTitle } from "./defaultRun";

export const TITLE_SEP = " · ";

/** Route pattern -> Question label; the first match wins, so the longer run sub-routes come before "/fl/:bill/:run". */
const QUESTIONS: ReadonlyArray<readonly [string, string]> = [
  ["/", SHELL.nav.questions],
  ["/how-it-works", SHELL.nav.how],
  ["/fl/:bill/:run/reproduce", SHELL.nav.reproduce],
  ["/fl/:bill/:run/why", TITLES.why],
  ["/fl/:bill/:run/compare", TITLES.compare],
  ["/fl/:bill/:run/rules", SHELL.nav.rules],
  ["/fl/:bill/:run/note", TITLES.note],
  ["/fl/:bill/:run", SHELL.nav.results],
  ["/ut/:bill/:run", TITLES.utah],
  // The static judged build has no workbench (BN-3), so the pattern folds away there.
  ...(import.meta.env.MODE === "static" ? [] : ([["/workbench/*", TITLES.workbench]] as const)),
];

const RUN_ROUTES = ["/fl/:bill/:run/*", "/fl/:bill/:run", "/ut/:bill/:run"];
/** A readable bill alias: letters, digits, dot, dash or underscore (anything else is left out of the title). */
const ALIAS = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const FIPS = /^\d{5}$/;

export function questionOf(pathname: string): string | null {
  for (const [pattern, label] of QUESTIONS) if (matchPath(pattern, pathname)) return label;
  return null;
}

export function billOf(pathname: string): string | null {
  for (const pattern of RUN_ROUTES) {
    const m = matchPath(pattern, pathname);
    if (!m) continue;
    const bill = m.params.bill;
    return typeof bill === "string" && ALIAS.test(bill) ? (billTitle(bill) ?? bill) : null; // V23: the bills.json title when known
  }
  return null;
}

export type Geo = { kind: "county"; fips: string } | { kind: "district"; id: string };

/** ?geo=county:<fips> or ?geo=district:<id> (D-3.3 deep link); anything else is no place. */
export function countyGeo(geo: string | null): Geo | null {
  if (!geo) return null;
  const [kind, value] = [geo.slice(0, geo.indexOf(":")), geo.slice(geo.indexOf(":") + 1)];
  if (kind === "county" && FIPS.test(value)) return { kind: "county", fips: value };
  if (kind === "district" && value.length > 0) return { kind: "district", id: value };
  return null;
}

/** "Question · County · Bill" with absent parts left out; a title with no bill ends with the brand. */
export function routeTitle(question: string | null, county: string | null, bill: string | null): string {
  const parts = [question, county, bill ?? SHELL.brand].filter((p): p is string => typeof p === "string" && p.length > 0);
  return parts.join(TITLE_SEP);
}

/** Sets document.title on every route change; renders nothing. */
export default function RouteTitle(): null {
  const { pathname, search } = useLocation();
  const src = useDataSource();
  const q = new URLSearchParams(search);
  const geo = countyGeo(q.get("geo"));
  const run_hash = q.get("run_hash") ?? "";
  const key = geo && isRunHash(run_hash) ? `${run_hash}|${geo.kind}|${geo.kind === "county" ? geo.fips : geo.id}` : null;
  const [place, setPlace] = useState<{ key: string; name: string } | null>(null);
  useEffect(() => {
    if (!key || !geo) return;
    let live = true;
    src.shell(run_hash).then(
      (r) => {
        if (!live || (r.status !== "ok" && r.status !== "superseded")) return;
        const p = r.figure.places.find((x) => (geo.kind === "county" ? x.kind === "county" && x.fips === geo.fips : x.kind === "district" && x.id === geo.id));
        if (p) setPlace({ key, name: p.name });
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
    // key holds run_hash and geo.
  }, [key, src]);
  const title = routeTitle(questionOf(pathname), place && place.key === key ? place.name : null, billOf(pathname));
  useEffect(() => {
    document.title = title;
  }, [title]);
  return null;
}
