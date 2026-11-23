// The public home page "/": D1 (desktop) and M1 (phone, 480 px or less) inside the public shell, reading the run's shell and run units
// through the DataSource and rendering every number through PageState. Session F2 made it (WP1).
// Numbers and run names come from the V09 Figure and the run unit; in the Vite mode figma the frame's own values come from the design
// fixture's later fields (with their node keys), and every data-figma-key is emitted only there, so no build ships a key or a value of
// the design fixture. Controls with no built feature behind them are left out outside the Vite mode figma (RUNBOOK-v3 section 5.0).
// The page body (HomeBody.tsx) is a lazy chunk fetched at once, in parallel with the data; this module is the first-route shell only.
import { lazy, Suspense, useState } from "react";
import { SHELL } from "../../content/shell";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { defaultRunHash } from "../../data/defaultRun";
import { resultsLabel, scopeName } from "../../content/scope";
import { combine, PageState, useFocusH1, useUnit, type PageResult } from "../../data/PageState";
import type { RunUnit, ShellUnit } from "../../data/source";
import { laterNodes } from "../../fixtures/laterField";
import { PhoneTopBar, PublicTopBar, toggleTheme } from "../../kit/PublicBars";
import { PublicDesktopShell, PublicShell } from "../../layout/DesktopShell";
import { BottomNav, PublicPhoneShell } from "../../layout/PhoneShell";
import type { BodyProps } from "./HomeBody";
import { figmaParams, laterAt, type Later } from "./later";
import { linkTo, type Dest } from "./links";
import "./Home.css";

const FIGMA = import.meta.env.MODE === "figma";
const loadBody = () => import("./HomeBody");
// Start the body chunk with the module, so it arrives while the shell and run units load.
const bodyChunk = loadBody();
const D1Body = lazy(() => bodyChunk.then((m) => ({ default: m.D1Body })));
const M1Body = lazy(() => bodyChunk.then((m) => ({ default: m.M1Body })));

/** While the body chunk loads after the data: a busy skeleton of the hero and two card rows (no text, no number), so a cold load never
 * shows a blank body (V30 fresh e2e F15); it reuses the card class, so no CSS is added. */
export function BodyLoading(): React.JSX.Element {
  return (
    <div aria-busy="true" data-skeleton="" style={{ display: "grid", gap: 16, minHeight: "50vh" }}>
      {[220, 120, 120].map((h, i) => <div key={i} className="card" style={{ height: h }} />)}
    </div>
  );
}

function Body({ phone, ...p }: BodyProps & { phone: boolean }): React.JSX.Element {
  return <Suspense fallback={<BodyLoading />}>{phone ? <M1Body {...p} /> : <D1Body {...p} />}</Suspense>;
}

function useHome(): { result: PageResult<readonly [ShellUnit, RunUnit]>; run_hash: string; bill: string | undefined } {
  const src = useDataSource();
  const routeRun = useRouteRunHash();
  const run_hash = routeRun || defaultRunHash();
  const result = combine<readonly [ShellUnit, RunUnit]>(useUnit(() => src.shell(run_hash), [src, run_hash]), useUnit(() => src.run(run_hash), [src, run_hash]));
  return { result, run_hash, bill: src.bill?.() };
}

const THEME = { label: SHELL.themeLabel, onToggle: toggleTheme };

/** The live links' route aliases (V30 fresh e2e F1): the bill index's :bill and the loaded run's run_id as :run; a link whose alias is
 * not known yet is left out (links.ts linkTo), so nothing points at a guessed run. */
const liveParams = (r: PageResult<readonly [ShellUnit, RunUnit]>, run_hash: string, bill: string | undefined) => ({
  run_hash,
  bill,
  run: "figure" in r ? encodeURIComponent(r.figure[1].run_id) : undefined,
});

/** The D1 top bar's five sections ("Questions" current); M1's section menu repeats them (Session F2r, WCAG 1.4.10 at 320 px). */
function deskNav(to: (d: Dest) => string | null, scope: string | null = null) {
  return [
    { id: "questions", label: SHELL.nav.questions, href: "/", current: true },
    ...(["d2", "d5", "d6", "d7"] as const).map((d, i) => {
      const href = to(d);
      const label = [resultsLabel(scope, SHELL.nav.results), SHELL.nav.rules, SHELL.nav.how, SHELL.nav.reproduce][i]; // V23: a one-county run names it
      return href ? { id: d, label, href } : null;
    }),
  ];
}

function useSearchOpen(): [boolean, () => void] {
  const [open, setOpen] = useState(false);
  return [open, () => setOpen((o) => !o)];
}

/** The place list the search button opens (figma mode only until V28 wires the jump-to): names from the shell unit. */
function PlaceList({ id, open, shell }: { id: string; open: boolean; shell: ShellUnit | null }): React.JSX.Element | null {
  if (!open || !shell) return null;
  return (
    <ul id={id} className="hm-places card" aria-label={SHELL.searchLabel}>
      {shell.places.map((p) => <li key={p.kind === "county" ? p.fips : p.id}>{p.name}</li>)}
    </ul>
  );
}

// ---------------------------------------------------------------------------------------------------------------------------------
// D1 desktop

function D1({ result, run_hash, alias }: { result: PageResult<readonly [ShellUnit, RunUnit]>; run_hash: string; alias?: string }): React.JSX.Element {
  const nodes: Later[] = FIGMA ? laterNodes("d1") : [];
  const k = (p: string) => (FIGMA ? `d1/${p}` : undefined);
  const params = FIGMA ? figmaParams([...laterNodes("d1"), ...laterNodes("m1")], run_hash) : liveParams(result, run_hash, alias);
  const to = (d: Dest) => linkTo(d, params);
  const bill = laterAt(nodes, "d1/Top bar[0]/Frame[3]", "number");
  const runL = laterAt(nodes, "d1/Top bar[0]/Frame[3]", "run_id");
  const [open, toggle] = useSearchOpen();
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  const nav = deskNav(to, scopeName(shell?.places));
  const top = (
    <PublicTopBar
      figmaKey={k("Top bar[0]")}
      nav={nav}
      navLabel={SHELL.mainNav}
      search={FIGMA ? { label: SHELL.searchLabel, placeholder: SHELL.search, shortcut: SHELL.searchKey, onOpen: toggle, expanded: open, controls: "hm-places" } : null}
      picker={bill && runL ? { label: SHELL.billPicker, bill: { text: bill.value, key: bill.key }, run: { text: runL.value, key: runL.key } } : null}
      theme={THEME}
    />
  );
  return (
    <PublicDesktopShell figmaKey={FIGMA ? "d1" : undefined} top={top}>
      <PlaceList id="hm-places" open={open} shell={shell} />
      <PageState result={result}>{([s, info], view) => <Body phone={false} shell={s} info={info} nodes={nodes} k={k} to={to} fixture={view.fixture} />}</PageState>
    </PublicDesktopShell>
  );
}

// ---------------------------------------------------------------------------------------------------------------------------------
// M1 phone

function M1({ result, run_hash, alias }: { result: PageResult<readonly [ShellUnit, RunUnit]>; run_hash: string; alias?: string }): React.JSX.Element {
  const nodes: Later[] = FIGMA ? laterNodes("m1") : [];
  const k = (p: string) => (FIGMA ? `m1/${p}` : undefined);
  const params = FIGMA ? figmaParams([...laterNodes("d1"), ...laterNodes("m1")], run_hash) : liveParams(result, run_hash, alias);
  const to = (d: Dest) => linkTo(d, params);
  const bill = laterAt(nodes, "m1/Phone top bar[0]/Frame[1]", "number");
  const [open, toggle] = useSearchOpen();
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  const items = [
    { id: "questions" as const, label: SHELL.phoneNav.questions, href: "/", current: true },
    ...([["results", "m2", SHELL.phoneNav.results], ["rules", "m7", SHELL.phoneNav.rules], ["more", "m8", SHELL.phoneNav.more]] as const).map(([id, d, label]) => {
      const href = to(d);
      return href ? { id, label, href } : null;
    }),
  ];
  return (
    <PublicPhoneShell
      figmaKey={FIGMA ? "m1" : undefined}
      top={<PhoneTopBar figmaKey={k("Phone top bar[0]")} picker={bill ? { label: SHELL.billPicker, bill: { text: bill.value, key: bill.key } } : null} search={FIGMA ? { label: SHELL.search, onOpen: toggle, expanded: open, controls: "hm-places" } : null} menu={{ label: SHELL.menuLabel, navLabel: SHELL.mainNav, nav: deskNav(to, scopeName(shell?.places)), theme: THEME }} />}
      nav={<BottomNav figmaKey={k("Bottom nav[0]")} items={items} label={SHELL.phoneNavLabel} />}
    >
      <PlaceList id="hm-places" open={open} shell={shell} />
      <PageState result={result}>{([s, info], view) => <Body phone shell={s} info={info} nodes={nodes} k={k} to={to} fixture={view.fixture} />}</PageState>
    </PublicPhoneShell>
  );
}

// ---------------------------------------------------------------------------------------------------------------------------------

/** The "/" route: D1 above 480 px, M1 at 480 px or less. */
export default function HomeRoute(): React.JSX.Element {
  const { result, run_hash, bill } = useHome();
  useFocusH1(undefined, result.status); // ARCH-18 for every state; the ok body also focuses its lazy h1 when it mounts
  return <PublicShell desktop={() => <D1 result={result} run_hash={run_hash} alias={bill} />} phone={() => <M1 result={result} run_hash={run_hash} alias={bill} />} />;
}

