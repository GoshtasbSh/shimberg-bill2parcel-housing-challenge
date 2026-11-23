// /workbench: the bills dashboard (V28 addition WD-1, Decisions "V28 bills dashboard" 2026-11-14). One row per project from
// GET /projects with its created date, latest run (GET /runs, asked only when run_count > 0), the five step states and Open / See
// results; New bill opens the create form and lands on the draft page (W2). Session F5 made the entry (WP1); Session V28 (BN-4)
// replaced its jump to the last-opened project with this list, where that project (a per-viewer localStorage convenience) is
// highlighted instead. No Figma frame: built from F1 components and tokens, gated by keyboard and 390 px checks.
import { lazy, Suspense, useState } from "react";
import { Link, useSearchParams } from "react-router";
import type { LayerOut, ProjectSummary, RunSummary } from "../api/workbench";
import { Button } from "../kit/Controls";
import { dayMonth, FIGMA, useApi, useLoad } from "./client";
import { COPY, DASH, NEW_COPY, runStatusLive } from "./copy";
import { CreateForm } from "./Shell";
import { Empty, ErrorState, Pending } from "./states";
import "./workbench.css";

/** localStorage key of the last opened project id (a convenience only: never a key, token, reviewer name or project data). */
export const LAST_PROJECT_KEY = "b2p.workbench.lastProject";

export function readLastProject(): string | null {
  try {
    return window.localStorage.getItem(LAST_PROJECT_KEY);
  } catch {
    return null;
  }
}

export function rememberProject(id: string): void {
  try {
    window.localStorage.setItem(LAST_PROJECT_KEY, id);
  } catch {
    /* storage blocked (private window, policy): nothing is highlighted */
  }
}

type Row = { project: ProjectSummary; runs: RunSummary[] };
type StepState = "done" | "open" | "blocked";

/** The newest run by started_at (ISO strings compare in time order). */
export const latestRun = (runs: readonly RunSummary[]): RunSummary | null => runs.reduce<RunSummary | null>((a, r) => (!a || r.started_at > a.started_at ? r : a), null);

/** A run whose results stand: not stale and not archived (the W6 page then shows its numbers). */
export const passedRun = (runs: readonly RunSummary[]): RunSummary | null => latestRun(runs.filter((r) => !r.stale && r.status !== "archived"));

/** The five W1 step groups from the summary, the runs and the (shared) layer list; every state is what the API already says. */
export function steps(p: ProjectSummary, runs: readonly RunSummary[], layers: readonly LayerOut[] | null): Array<[string, StepState]> {
  const layersOk = !!layers && layers.length > 0 && layers.every((l) => l.has_data && !l.problem);
  const ran = runs.length > 0;
  return [
    [COPY.addBill, p.has_bill ? "done" : "open"],
    [COPY.reviewRules, p.latest_rules_version ? "done" : p.has_bill ? "open" : "blocked"],
    [COPY.chooseLayers, layersOk ? "done" : "open"],
    [COPY.checkAndRun, ran ? "done" : p.latest_rules_version ? "open" : "blocked"],
    [COPY.previewPublish, p.published_run_id ? "done" : ran ? "open" : "blocked"],
  ];
}

const STATE_TEXT: Record<StepState, string> = { done: COPY.done, open: DASH.notStarted, blocked: COPY.cannotStart };
const statusText = (s: string): string => (s in COPY.runStatus ? COPY.runStatus[s as keyof typeof COPY.runStatus] : FIGMA ? s : runStatusLive(s));

function BillRow({ row, layers, last, tz }: { row: Row; layers: readonly LayerOut[] | null; last: boolean; tz: string | undefined }): React.JSX.Element {
  const { project: p, runs } = row;
  const base = `/workbench/projects/${encodeURIComponent(p.id)}`;
  const latest = latestRun(runs);
  const passed = passedRun(runs);
  const titleId = `wb-bill-${p.id}`;
  return (
    <li className={`wb-bill card${last ? " wb-bill-last" : ""}`} aria-labelledby={titleId} aria-current={last ? "true" : undefined}>
      <div className="wb-bill-head">
        <h2 id={titleId} className="wb-bill-title">{p.title}</h2>
        {last ? <span className="wb-bill-badge">{DASH.lastOpened}</span> : null}
      </div>
      <p className="wb-bill-meta">
        <span>{`${DASH.created} ${dayMonth(p.created_at, tz)}`}</span>
        {latest ? (
          <span>
            {`${DASH.latestRun}: `}
            <span className={`wb-runst${latest.status === "published" ? " ok" : ""}`}>{statusText(latest.status)}</span>
            {", "}
            <span>{dayMonth(latest.started_at, tz)}</span>
            {", "}
            <code className="wb-bill-id">{latest.run_id.slice(0, 12)}</code>
          </span>
        ) : (
          <span>{DASH.noRuns}</span>
        )}
      </p>
      <ul className="wb-bill-steps" aria-label={DASH.stepsLabel}>
        {steps(p, runs, layers).map(([name, s]) => (
          <li key={name} className={`wb-bill-step ${s}`}>{`${name}: ${STATE_TEXT[s]}`}</li>
        ))}
      </ul>
      <div className="wb-bill-actions">
        <Link className="btn secondary m" to={base} aria-label={`${DASH.open} ${p.title}`}>{DASH.open}</Link>
        {passed ? (
          // WD-2 (V28 API adapter, after V11e and V21 merge) points this at the public result pages; until then the W6 page of the run.
          <Link className="btn primary m" to={`${base}/runs/${encodeURIComponent(passed.run_id)}`} aria-label={`${DASH.seeResults} ${p.title}`}>{DASH.seeResults}</Link>
        ) : null}
      </div>
    </li>
  );
}

// V23: /workbench?login is the password login page (LoginPage.tsx), its own lazy chunk inside this lazy route, so the first route's
// route registry is unchanged.
const LoginPage = lazy(() => import("./LoginPage"));

export default function Entry(): React.JSX.Element {
  const [params] = useSearchParams();
  return params.has("login") ? (
    <Suspense fallback={<main aria-busy="true" style={{ padding: 24 }} />}>
      <LoginPage />
    </Suspense>
  ) : (
    <Dashboard />
  );
}

function Dashboard(): React.JSX.Element {
  const api = useApi();
  const [creating, setCreating] = useState(false);
  const list = useLoad(async () => {
    const projects = await api.listProjects();
    // One layer call for every row (layers are workspace-wide); its failure leaves that step open, never hides the list.
    const [layers, ...runs] = await Promise.all([
      api.listLayers().catch(() => null),
      ...projects.map((p) => (p.run_count > 0 ? api.listRuns(p.id) : Promise.resolve<RunSummary[]>([]))),
    ]);
    return { rows: projects.map((project, i) => ({ project, runs: runs[i] as RunSummary[] })), layers: layers as LayerOut[] | null };
  }, [api]);
  if (list.state === "pending") return <div className="wb-solo"><Pending /></div>;
  if (list.state === "error") return <div className="wb-solo"><ErrorState error={list.error} /></div>;
  const { rows, layers } = list.data;
  const last = readLastProject();
  const form = <CreateForm autoFocus to={(id) => `/workbench/projects/${encodeURIComponent(id)}/draft`} />;
  return (
    <main className="wb-solo wb-dash">
      <div className="wb-dash-head">
        <h1 className="wb-h1">{DASH.title}</h1>
        {rows.length ? <Button kind="primary" size="m" aria-expanded={creating} onClick={() => setCreating((c) => !c)}>{DASH.newBill}</Button> : null}
      </div>
      {rows.length ? <p className="wb-dash-lead">{DASH.lead}</p> : null}
      {creating && rows.length ? <div className="wb-dash-new card">{form}</div> : null}
      {rows.length ? (
        <ul className="wb-bills" aria-label={DASH.listLabel}>
          {rows.map((r) => <BillRow key={r.project.id} row={r} layers={layers} last={r.project.id === last} tz={api.timeZone} />)}
        </ul>
      ) : (
        <Empty text={NEW_COPY.emptyProjects}>{form}</Empty>
      )}
    </main>
  );
}
