// The public bars of the WP2 pages (D6, D7, D10 desktop; M12, M15 phone): the D1 top bar with the page's own current section, the
// phone top bar and the even bottom nav, wired to the link rule of app/src/pages/home/links.ts. Session F2 made it (WP2).
// It also holds the data hook these pages share (shell + run units through the DataSource) and the NOT DONE list of features.ts.
// It is imported only by lazy page chunks, so nothing here reaches the first route.
import { useState } from "react";
import { useParams } from "react-router";
import type { StateFigure } from "../../api/figure";
import type { FeatureId } from "../../content/features";
import { SHELL } from "../../content/shell";
import { isBenchmark } from "../../data/benchmarks";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { defaultRunHash } from "../../data/defaultRun";
import { resultsLabel, scopeName } from "../../content/scope";
import { combine, useUnit, type PageResult } from "../../data/PageState";
import type { RunUnit, ShellUnit } from "../../data/source";
import { laterNodes } from "../../fixtures/laterField";
import { PhoneTopBar, PublicTopBar, toggleTheme } from "../../kit/PublicBars";
import { BottomNav, type BottomNavItem } from "../../layout/PhoneShell";
import { figmaParams, laterAt, type Later } from "../home/later";
import { linkTo, type Dest, type RouteParams } from "../home/links";

export const FIGMA = import.meta.env.MODE === "figma";

/** The frames whose later fields name the bill and run (the phone frames name only the bill). */
const ALIAS_FRAMES = ["d6", "d7", "d10", "m12", "m15"];

/** Route aliases for links: the frame values in figma mode, else this route's own :bill and :run (absent ones leave links out). */
export function useLinkParams(run_hash: string): RouteParams {
  const { bill, run } = useParams();
  if (FIGMA) return figmaParams(ALIAS_FRAMES.flatMap((f) => laterNodes(f)), run_hash);
  return { run_hash, bill, run };
}

/** The shell and run units of the route's run (?run_hash=), or of the bill's latest run on a page with no run in its route. */
export function useShellRun(runBound: boolean): { result: PageResult<readonly [ShellUnit, RunUnit]>; run_hash: string } {
  const src = useDataSource();
  const routeRun = useRouteRunHash();
  const run_hash = runBound ? routeRun : routeRun || defaultRunHash();
  const result = combine<readonly [ShellUnit, RunUnit]>(useUnit(() => src.shell(run_hash), [src, run_hash]), useUnit(() => src.run(run_hash), [src, run_hash]));
  return { result, run_hash };
}

/** The frame's later fields and a key maker for its layers (both empty outside the Vite mode figma, or for slug "": a page with no frame). */
export function frameKeys(slug: string): { nodes: Later[]; k: (p: string) => string | undefined; at: (parent: string, field?: string) => Later | undefined } {
  const nodes: Later[] = FIGMA && slug ? laterNodes(slug) : [];
  return { nodes, k: (p) => (FIGMA && slug ? `${slug}/${p}` : undefined), at: (parent, field) => laterAt(nodes, `${slug}/${parent}`, field) };
}

const THEME = { label: SHELL.themeLabel, onToggle: toggleTheme };
type Section = "questions" | "d2" | "d5" | "d6" | "d7";
const SECTIONS: Array<[Section, string]> = [["questions", SHELL.nav.questions], ["d2", SHELL.nav.results], ["d5", SHELL.nav.rules], ["d6", SHELL.nav.how], ["d7", SHELL.nav.reproduce]];

/** The place list the search button opens (figma mode only until V28 wires the jump-to), as on D1. */
function PlaceList({ open, shell }: { open: boolean; shell: ShellUnit | null }): React.JSX.Element | null {
  if (!open || !shell) return null;
  return (
    <ul id="pg-places" className="hm-places card" aria-label={SHELL.searchLabel}>
      {shell.places.map((p) => <li key={p.kind === "county" ? p.fips : p.id}>{p.name}</li>)}
    </ul>
  );
}

/** The five desktop sections (current one marked); the phone section menu repeats them (Session F2r, WCAG 1.4.10 at 320 px). */
function sectionNav(current: Section, params: RouteParams, scope: string | null = null) {
  return SECTIONS.map(([id, word]) => {
    const label = id === "d2" ? resultsLabel(scope, word) : word; // V23: a one-county run names it
    const href = id === "questions" ? "/" : linkTo(id as Dest, params);
    return href ? { id, label, href, current: id === current } : null;
  });
}

/** The desktop top bar of a WP2 page: the five sections (current one marked), search and picker as drawn in figma mode. */
export function DeskBar({ slug, current, params, shell }: { slug: string; current: Section; params: RouteParams; shell: ShellUnit | null }): React.JSX.Element {
  const { k, at } = frameKeys(slug);
  const [open, setOpen] = useState(false);
  const bill = at("Top bar[0]/Frame[3]", "number");
  const run = at("Top bar[0]/Frame[3]", "run_id");
  const nav = sectionNav(current, params, scopeName(shell?.places));
  return (
    <>
      <PublicTopBar
        figmaKey={k("Top bar[0]")}
        nav={nav}
        navLabel={SHELL.mainNav}
        search={FIGMA ? { label: SHELL.searchLabel, placeholder: SHELL.search, shortcut: SHELL.searchKey, onOpen: () => setOpen((o) => !o), expanded: open, controls: "pg-places" } : null}
        picker={bill && run ? { label: SHELL.billPicker, bill: { text: bill.value, key: bill.key }, run: { text: run.value, key: run.key } } : null}
        theme={THEME}
      />
      <PlaceList open={open} shell={shell} />
    </>
  );
}

/** The phone top bar of a WP2 page (brand, the bill pill and search as drawn in figma mode), plus the hidden section menu (F2r). */
export function PhoneBar({ slug, shell, current, params }: { slug: string; shell: ShellUnit | null; current: Section; params: RouteParams }): React.JSX.Element {
  const { k, at } = frameKeys(slug);
  const [open, setOpen] = useState(false);
  const bill = at("Phone top bar[0]/Frame[1]", "number");
  return (
    <>
      <PhoneTopBar
        figmaKey={k("Phone top bar[0]")}
        picker={bill ? { label: SHELL.billPicker, bill: { text: bill.value, key: bill.key } } : null}
        search={FIGMA ? { label: SHELL.search, onOpen: () => setOpen((o) => !o), expanded: open, controls: "pg-places" } : null}
        menu={{ label: SHELL.menuLabel, navLabel: SHELL.mainNav, nav: sectionNav(current, params, scopeName(shell?.places)), theme: THEME }}
      />
      <PlaceList open={open} shell={shell} />
    </>
  );
}

/** The phone bottom nav of M12 and M15 (four even items; the current one marked). */
export function PhoneNav({ slug, current, params }: { slug: string; current: "questions" | "results" | "rules" | "more"; params: RouteParams }): React.JSX.Element {
  const { k } = frameKeys(slug);
  const items: BottomNavItem[] = [
    { id: "questions", label: SHELL.phoneNav.questions, href: "/", current: current === "questions" },
    ...([["results", "m2", SHELL.phoneNav.results], ["rules", "m7", SHELL.phoneNav.rules], ["more", "m8", SHELL.phoneNav.more]] as const).map(([id, d, label]) => {
      const href = linkTo(d, params);
      return href ? { id, label, href, current: id === current } : null;
    }),
  ];
  return <BottomNav even figmaKey={k("Bottom nav[0]")} items={items} label={SHELL.phoneNavLabel} />;
}

/** NOT DONE (features.ts): every claim this build leaves out, with the session that builds it; nothing in the Vite mode figma. */
export function NotDone({ title, prefix, missing = [] }: { title: string; prefix: string; missing?: FeatureId[] }): React.JSX.Element | null {
  // missing: features whose check passes but whose rows have no real source yet (they stay NOT DONE until one exists).
  // Session V28 (BN-3): sessions come from the build-time define, so the registry (with its check file paths) stays out of the bundle.
  const sessionOf = (id: FeatureId) => ({ id, session: __B2P_FEATURE_SESSIONS__[id] ?? "" });
  const failing = __B2P_NOT_DONE__.filter((id) => id.startsWith(prefix)).map(sessionOf);
  const list = [...failing, ...missing.filter((id) => !failing.some((f) => f.id === id)).map(sessionOf)];
  if (FIGMA || list.length === 0) return null;
  return (
    <section className="pg-notdone" aria-labelledby="pg-notdone-h">
      <h2 id="pg-notdone-h" className="t-label-overline">{title}</h2>
      <ul className="t-mono-small">
        {list.map((f) => <li key={f.id}>{`${f.id} (${f.session})`}</li>)}
      </ul>
    </section>
  );
}

/** The run's headline Figure: the first state difference Figure that is not a benchmark scenario (as on D1; 2026-12-08: not the
 *  today level Figure the run lists first, nor a benchmark by its scenario id). */
export const headline = (shell: ShellUnit): StateFigure | undefined => shell.state.find((f) => f.side === null && !isBenchmark(f));

/** The shell unit of a result, when one is there to read. */
export const shellOf = (r: PageResult<readonly [ShellUnit, RunUnit]>): ShellUnit | null => (r.status === "ok" || r.status === "superseded" ? r.figure[0] : null);
