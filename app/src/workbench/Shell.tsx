// The workbench desktop shell (W frames: 256 px sidebar with the project switcher and nine sections, the 56 px top bar with the job tray,
// and the inner scrolling pane) and the create-project form the entry and the switcher share. Session F5 made it (WP1).
// Figma keys follow keys/<frame>.json; in any mode but figma the keyer returns undefined, so no data-figma-key ships.
// WP3 linked Check and run (/check) and Results (the latest run's /runs/:run, only when a run exists).
// Session V28b (WP1) linked Settings (/workbench/settings) and made the AI pill live from the in-memory key holder (keyStore.ts).
import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import type { Job, Project, ProjectSummary, Providers, WorkbenchApi } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { GlyphText } from "../kit/GlyphText";
import { Brand } from "../kit/Marks";
import { ThemeSwitch } from "../kit/ThemeSwitch";
import { Button } from "../kit/Controls";
import { FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NAV, NEW_COPY, PILL } from "./copy";
import { currentRoles, keyState, subscribe, unreadyReason } from "./keyStore";
import { readerLines } from "./readers";
import { ErrorBox } from "./states";

type IconName = keyof typeof FIGMA_ICONS;
export type NavId = keyof typeof NAV;

/** Section routes under /workbench/projects/:id; null = built by a later session (V28b or WP2/WP3): rendered in figma mode only. */
const SECTIONS: Array<{ id: NavId; icon: IconName; to: string | null }> = [
  { id: "tasks", icon: "grid", to: "" },
  { id: "bill", icon: "file-text", to: "" },
  { id: "draft", icon: "sparkles", to: "/draft" },
  { id: "review", icon: "check-circle", to: "/review" },
  { id: "data", icon: "layers", to: "/data" }, // V28b WP2a (W4)
  { id: "check", icon: "play", to: "/check" },
  { id: "results", icon: "chart", to: null },
  { id: "parcel", icon: "pin", to: "/parcels" }, // V28b WP3
  { id: "settings", icon: "sliders", to: "/workbench/settings" }, // V28b: global, not under the project
];

/** decided (WP2): the W3c sidebar badge "<n> decided" once no rule is left. */
/** toDecide (team lead 2026-11-29): the review page's open decisions (conflict groups and checks), the same count its sidebar shows. */
export type SideState = { left?: number | null; decided?: number | null; toDecide?: number | null; runs?: number | null; bill?: boolean; draft?: boolean; data?: boolean; latestRun?: string | null };

/** The create-project form: POST /projects {title}; a refusal shows the API's reason and items exactly (the client adds no title rule).
 *  `to` picks the page after creation (Session V28 BN-4: the dashboard's New bill lands on the draft page); default the project page. */
export function CreateForm({ autoFocus = false, to }: { autoFocus?: boolean; to?: (id: string) => string }): React.JSX.Element {
  const api = useApi();
  const go = useNavigate();
  const id = useId();
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const p = await api.createProject(title);
      go(to ? to(p.id) : `/workbench/projects/${encodeURIComponent(p.id)}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  return (
    <form className="wb-form" onSubmit={(e) => void submit(e)} noValidate>
      <label htmlFor={id}>{NEW_COPY.projectTitle}</label>
      <input id={id} name="title" type="text" autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} autoFocus={autoFocus} aria-describedby={error ? `${id}-err` : undefined} />
      {error ? <ErrorBox error={error} id={`${id}-err`} compact /> : null}
      <Button kind="primary" size="m" type="submit" disabled={busy}>{busy ? NEW_COPY.creating : NEW_COPY.createProject}</Button>
    </form>
  );
}

function Switcher({ k, project }: { k: (p?: string) => string | undefined; project: Project | null }): React.JSX.Element {
  const api = useApi();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [creating, setCreating] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const Chevron = FIGMA_ICONS["chevron-down"];
  useEffect(() => {
    if (!open) return;
    let live = true;
    api.listProjects().then((r) => live && setRows(r), (e: unknown) => live && setError(e));
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    const onDown = (e: MouseEvent): void => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      live = false;
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open, api]);
  const title = project?.title ?? "";
  return (
    <div className="wb-projwrap" ref={wrap}>
      <button ref={button} type="button" className="wb-proj" aria-expanded={open} aria-controls={menuId} onClick={() => { setOpen((o) => !o); setCreating(false); }} {...fk(k("Workbench sidebar[0]/Frame[1]"))}>
        <span className="wb-proj-text" {...fk(k("Workbench sidebar[0]/Frame[1]/Frame[0]"))}>
          <span className="wb-proj-over" {...fk(k("Workbench sidebar[0]/Frame[1]/Frame[0]/Project[0]"))}>{COPY.project}</span>
          <span className="wb-proj-title" {...fk(k(`Workbench sidebar[0]/Frame[1]/Frame[0]/${title}[0]`))}>{title}</span>
        </span>
        <span className="wb-proj-gap" aria-hidden="true" />
        <Chevron size={14} {...fk(k("Workbench sidebar[0]/Frame[1]/Icon/chevron-down[0]"))} />
      </button>
      {open ? (
        <ul className="wb-menu" id={menuId} aria-label={NEW_COPY.switcherLabel}>
          {error ? <li><ErrorBox error={error} compact /></li> : null}
          {rows === null && !error ? <li aria-busy="true"><span className="wb-pending">{NEW_COPY.pending}</span></li> : null}
          {(rows ?? []).map((r) => (
            <li key={r.id}>
              <Link to={`/workbench/projects/${encodeURIComponent(r.id)}`} aria-current={r.id === project?.id ? "page" : undefined} onClick={() => setOpen(false)}>
                {r.title}
                <small>{r.label}</small>
              </Link>
            </li>
          ))}
          <li>
            {creating ? <CreateForm autoFocus /> : <button type="button" className="wb-new" onClick={() => setCreating(true)}>{NEW_COPY.newProject}</button>}
          </li>
        </ul>
      ) : null}
    </div>
  );
}

function NavItem({ s, k, base, active, side, sub, hasProject = true }: { s: (typeof SECTIONS)[number]; k: (p?: string) => string | undefined; base: string; active: NavId; side: SideState; sub?: React.ReactNode; hasProject?: boolean }): React.JSX.Element | null {
  const label = NAV[s.id];
  const nk = `Workbench sidebar[0]/nav ${label}[0]`;
  const Glyph = FIGMA_ICONS[s.icon];
  const Ok = FIGMA_ICONS["check-circle"];
  const ok = (s.id === "bill" && side.bill) || (s.id === "draft" && side.draft) || (s.id === "data" && side.data);
  // Live (team lead 2026-11-29) the review badge counts what the review page counts: decisions first, then rules approved by default.
  const reviewLive = !FIGMA && s.id === "review" ? (side.toDecide ? NEW_COPY.decisionsLeft(side.toDecide) : side.left ? `${side.left} not reviewed` : null) : null;
  const badge = reviewLive ? reviewLive : s.id === "review" && side.left ? `${side.left} left` : s.id === "review" && side.left === 0 && side.decided ? `${side.decided} decided` : s.id === "results" && side.runs ? `${side.runs} runs` : null;
  const inner = (
    <>
      <Glyph size={18} {...fk(k(`${nk}/Icon/${s.icon}[0]`))} />
      <span className="wb-navl"><span {...fk(k(`${nk}/${label}[0]`))}>{label}</span></span>
      {badge ? <span className={`wb-badge${s.id === "review" ? " warn" : ""}`} title={reviewLive && side.toDecide ? NEW_COPY.decisionsLeftWhy(side.toDecide) : undefined} {...fk(k(`${nk}/Frame[1]`))}><span {...fk(k(`${nk}/Frame[1]/${badge}[0]`))}>{badge}</span></span> : null}
      {ok ? <Ok size={14} className="wb-ok" {...fk(k(`${nk}/Icon/check-circle[${s.icon === "check-circle" ? 1 : 0}]`))} /> : null}
    </>
  );
  const { pathname, hash } = useLocation();
  // WP3: Results opens the latest run; with no run there is nothing to open, so live it is not rendered (never a dead link).
  // Live test 2026-11-30 BUG-9 (J11): live, Bill opens the bill panel on the Draft rules page (figma mode keeps the design's project URL).
  const to = s.id === "results" && side.latestRun ? `/runs/${encodeURIComponent(side.latestRun)}` : !FIGMA && s.id === "bill" ? "/draft#bill" : s.to;
  const href = to !== null && to.startsWith("/workbench") ? to : `${base}${to}`;
  // Live test 2026-11-30 BUG-2/BUG-8: with no project open the project pages (/workbench/draft and the rest) have no route, so those
  // items are shown disabled with the reason; Project tasks is the home page, Settings is global.
  if (!FIGMA && !hasProject && to !== null && s.id !== "tasks" && !to.startsWith("/workbench")) {
    return (
      <li>
        <span className="wb-navi" role="link" aria-disabled="true" title={NEW_COPY.needsProject} style={{ opacity: 0.55, cursor: "not-allowed", position: "relative" }} {...fk(k(nk))}>
          {inner}
          <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)", whiteSpace: "nowrap" }}>{NEW_COPY.needsProject}</span>
        </span>
      </li>
    );
  }
  // V31 (e, QA 2026-11-23): a link to the page the user is on is the current page, so Bill (the project URL, like Project tasks) says so.
  // Round 2 a11y: on /draft#bill the Bill link is the current page and Draft rules is not, so exactly one item is current.
  const billOpen = !FIGMA && active === "draft" && hash === "#bill";
  const current = (s.id === "bill" && !FIGMA ? billOpen : s.id === "draft" && billOpen ? false : s.id === active || (to !== null && (href === pathname || href === `${pathname}${hash}`))) ? "page" : undefined;
  // Only the active section draws the pill (lead 2026-11-23: Bill shares the project URL, so two pills showed and w1 sat 2 px low).
  const on = s.id === active ? true : undefined;
  // Team lead 2026-11-29: the active section may hold its own navigation (Review rules: the questions), nested under its link.
  if (to !== null) return <li><Link className={`wb-navi${s.id === "tasks" ? " home" : ""}`} to={href} aria-current={current} data-on={on} {...fk(k(nk))}>{inner}</Link>{on && sub ? sub : null}</li>;
  if (!FIGMA) return null; // pending-V28b / WP2-WP3 route: drawn in figma mode only, never a dead link
  return <li><span className={`wb-navi${s.id === "tasks" ? " home" : ""}`} aria-current={current} data-on={on} {...fk(k(nk))}>{inner}</span></li>;
}

/**
 * The project switcher and the section links of the sidebar. F5r WP-C (WCAG 1.4.10): the M8 phone review offers the same controls,
 * under the same role and name, behind its bill chip disclosure; the desktop sidebar renders the same nodes as before.
 */
export function SideMenu({ k, project, active, side, sub }: { k: (p?: string) => string | undefined; project: Project | null; active: NavId; side: SideState; sub?: React.ReactNode }): React.JSX.Element {
  const base = project ? `/workbench/projects/${encodeURIComponent(project.id)}` : "/workbench";
  return (
    <>
      <Switcher k={k} project={project} />
      <div className="wb-gap8" aria-hidden="true" />
      <nav aria-label={NEW_COPY.sections}>
        <ul className="wb-nav">
          {SECTIONS.map((s) => <NavItem key={s.id} s={s} k={k} base={base} active={active} side={side} sub={sub} hasProject={project !== null} />)}
        </ul>
      </nav>
    </>
  );
}

/** GET /llm/providers once per api object (every page mounts a Shell); a failure leaves the pill on the held choices alone. */
const providerCache = new WeakMap<object, Promise<Providers | null>>();
export const providersOnce = (api: WorkbenchApi): Promise<Providers | null> => {
  let p = providerCache.get(api);
  if (!p) {
    p = api.listProviders().catch(() => null);
    providerCache.set(api, p);
  }
  return p;
};
const NO_PROVIDERS: Providers = { hosts: [], local_mode: false, default: { kind: "replay", host: null, model: "replay", server_key: false }, scores: [], roles: { second: null, tiebreak: null } };

/** The live AI pill: which provider drafting uses in this tab and whether a key of the user's is held (never the key). */
function LivePill(): React.JSX.Element {
  const api = useApi();
  const st = useSyncExternalStore(subscribe, keyState);
  const roles = useSyncExternalStore(subscribe, currentRoles);
  const providers = useLoad<Providers | null>(() => providersOnce(api), [api]);
  const Key = FIGMA_ICONS.key;
  const c = st.choice;
  const held = Object.keys(st.hosts).length > 0;
  const second = roles.second !== null || roles.tiebreak !== null;
  // Live test 2026-11-30 BUG-1 (round 2): with reader 2 or 3 set, the count, names and key hosts come from readerLines(), the same lines the
  // draft dialog shows, so a reader that would run as None (reader 1 off, or reader 1 off the server host) is never counted.
  const lines = readerLines(providers.state === "ready" && providers.data ? providers.data : NO_PROVIDERS, st, roles).filter((l) => l.host !== null);
  const hostName = (l: { name: string }): string => l.name.split(" · ")[0];
  const names = [...new Set(lines.map(hostName))];
  const keyed = [...new Set(lines.filter((l) => l.host !== null && l.host in st.hosts).map(hostName))];
  const multi = second && c?.id !== "none" && lines.length > 1;
  const name = multi ? PILL.readers(lines.length) : c === null ? PILL.serverDefault : c.id === "none" ? PILL.off : PILL.name("label" in c ? c.label : "");
  const lacking = lines.find((l) => l.problem !== null && l.problem.startsWith("Needs your "));
  const sub = unreadyReason() ?? (multi ? `${names.join(", ")}; ${lacking ? lacking.problem : keyed.length ? PILL.keysHeld : PILL.noKey}` : c !== null && c.id === "none" ? PILL.offSub : c === null && held ? PILL.keysHeld : st.hasKey ? COPY.aiKey : PILL.noKey);
  const here = useLocation().pathname === "/workbench/settings"; // V31 (f): the pill is a link to Settings
  return (
    <Link className="wb-ai" to="/workbench/settings" aria-current={here ? "page" : undefined}>
      <Key size={16} />
      <span className="wb-ai-text">
        <span className="wb-ai-name">{name}</span>
        <span className="wb-ai-sub">{sub}</span>
      </span>
    </Link>
  );
}

/** The job tray: running and failed compile/run jobs of this project, from GET /jobs (the latest job of each kind). */
export function trayFor(jobs: Job[] | null): { text: string; bad: boolean } {
  if (!jobs) return { text: COPY.noJobs, bad: false };
  const latest = new Map<string, Job>();
  for (const j of jobs) {
    const cur = latest.get(j.kind);
    if (!cur || Date.parse(j.submitted_at) >= Date.parse(cur.submitted_at)) latest.set(j.kind, j);
  }
  const all = [...latest.values()];
  const running = all.filter((j) => j.state === "running" || j.state === "queued").length;
  const failed = all.filter((j) => j.state === "failed").length;
  if (running) return { text: NEW_COPY.jobsRunning(running), bad: false };
  if (failed) return { text: NEW_COPY.jobsFailed(failed), bad: true };
  return { text: COPY.noJobs, bad: false };
}

type ShellProps = {
  frame: string;
  active: NavId;
  project: Project | null;
  side: SideState;
  title: string;
  tray: { text: string; bad: boolean };
  children: React.ReactNode;
  /** WP2: an extra class on the content pane (W3 uses its own padding and a column layout). */
  contentClass?: string;
  /** Navigation nested under the active section in the sidebar (Review rules: its questions). */
  sub?: React.ReactNode;
};

export function Shell({ frame, active, project, side, title, tray, children, contentClass, sub }: ShellProps): React.JSX.Element {
  const k = keyer(frame);
  const Key = FIGMA_ICONS.key;
  const Search = FIGMA_ICONS.search;
  const Clock = FIGMA_ICONS.clock;
  const MapIcon = FIGMA_ICONS.map;
  const tb = "Main[0]/Workbench top bar[0]";
  return (
    <div className="wb" {...fk(k())}>
      <aside className="wb-side" aria-label={COPY.workbench} {...fk(k("Workbench sidebar[0]"))}>
        <div className="wb-brandrow" {...fk(k("Workbench sidebar[0]/Frame[0]"))}>
          <Brand figmaKey={k("Workbench sidebar[0]/Frame[0]/Brand[0]")} />
          <span className="wb-tag" {...fk(k("Workbench sidebar[0]/Frame[0]/Frame[0]"))}><span {...fk(k("Workbench sidebar[0]/Frame[0]/Frame[0]/Workbench[0]"))}>{COPY.workbench}</span></span>
        </div>
        <SideMenu k={k} project={project} active={active} side={side} sub={sub} />
        <div className="wb-fill" aria-hidden="true" />
        {/* V28b: live, the pill names the provider held in this tab (keyStore) and links to Settings; figma mode draws the frame's. */}
        {!FIGMA ? <LivePill /> : null}
        {FIGMA ? <div className="wb-ai" {...fk(k("Workbench sidebar[0]/AI pill[0]"))}>
          <Key size={16} {...fk(k("Workbench sidebar[0]/AI pill[0]/Icon/key[0]"))} />
          <span className="wb-ai-text" {...fk(k("Workbench sidebar[0]/AI pill[0]/Frame[0]"))}>
            <span className="wb-ai-name" {...fk(k(`Workbench sidebar[0]/AI pill[0]/Frame[0]/${COPY.aiName}[0]`))}>{COPY.aiName}</span>
            <span className="wb-ai-sub" {...fk(k(`Workbench sidebar[0]/AI pill[0]/Frame[0]/${COPY.aiKey}[0]`))}>{COPY.aiKey}</span>
          </span>
        </div> : null}
      </aside>
      <div className="wb-main" {...fk(k("Main[0]"))}>
        <header className="wb-top" {...fk(k(tb))}>
          <p className="wb-top-title"><span {...fk(k(`${tb}/${title}[0]`))}>{title}</span></p>
          <span className="wb-fill" aria-hidden="true" />
          {FIGMA ? (
            <span className="wb-search" {...fk(k(`${tb}/Frame[1]`))}>
              <Search size={14} {...fk(k(`${tb}/Frame[1]/Icon/search[0]`))} />
              <span {...fk(k(`${tb}/Frame[1]/${COPY.search}[0]`))}>{COPY.search}</span>
              <span className="wb-kbd" {...fk(k(`${tb}/Frame[1]/Frame[0]`))}><span {...fk(k(`${tb}/Frame[1]/Frame[0]/${COPY.searchKey}[0]`))}><GlyphText text={COPY.searchKey} /></span></span>
            </span>
          ) : null}
          <span className={`wb-tray${tray.bad ? " bad" : ""}`} role="status" {...fk(k(`${tb}/Job tray[0]`))}>
            <Clock size={14} {...fk(k(`${tb}/Job tray[0]/Icon/clock[0]`))} />
            <span {...fk(k(`${tb}/Job tray[0]/${tray.text}[0]`))}>{tray.text}</span>
          </span>
          {FIGMA ? (
            <span className="wb-preview" {...fk(k(`${tb}/Frame[2]`))}>
              <MapIcon size={14} {...fk(k(`${tb}/Frame[2]/Icon/map[0]`))} />
              <span {...fk(k(`${tb}/Frame[2]/${COPY.preview}[0]`))}>{COPY.preview}</span>
            </span>
          ) : (
            <ThemeSwitch />
          )}
        </header>
        <main className="wb-scroll">
          <div className={contentClass ? `wb-content ${contentClass}` : "wb-content"} {...fk(k("Main[0]/Content[0]"))}>{children}</div>
        </main>
      </div>
    </div>
  );
}
