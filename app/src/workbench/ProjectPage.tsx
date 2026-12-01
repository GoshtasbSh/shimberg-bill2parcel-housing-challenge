// W1 Project tasks (/workbench/projects/:id): the five task groups whose rows lock and unlock from real API state (GET /projects/{id},
// /draft, /rules, /runs, /jobs, /layers, /compile/log), the next-step card and the recent runs. Session F5 made it (WP1).
// WP3 linked the Check and run row (/check) and the recent runs (/runs/:run). Preview and publish stays locked (POST /runs/{id}/publish needs a passed run and the lead's OK on its UI copy; V28 owns the unlock).
import { useEffect } from "react";
import { Link, useParams } from "react-router";
import { ApiError, type CompileLog, type DraftView, type Job, type LayerOut, type Project, type RulesVersion, type RunSummary } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { dayMonth, FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NAV, NEW_COPY, providerName, runStatusLive } from "./copy";
import { rememberProject } from "./Entry";
import { decisionCount } from "./byQuestion";
import { billSource } from "./BillPanel";
import { Shell, trayFor, type SideState } from "./Shell";
import { Empty, ErrorState, Pending } from "./states";
import "./workbench.css";

type IconName = keyof typeof FIGMA_ICONS;
type Data = { project: Project; draft: DraftView | null; rules: RulesVersion[]; runs: RunSummary[]; jobs: Job[]; layers: LayerOut[] | null; log: CompileLog | null };

/** A call whose 404 or 409 means "not there yet" (no draft, no compile log): null instead of an error. */
export async function absent<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 409)) return null;
    throw e;
  }
}

export function useProjectData(id: string) {
  const api = useApi();
  return useLoad<Data>(async () => {
    const project = await api.getProject(id);
    const [draft, rules, runs, jobs, layers, log] = await Promise.all([
      project.draft ? absent(api.getDraft(id)) : Promise.resolve(null),
      api.listRules(id),
      api.listRuns(id),
      api.listJobs(id),
      absent(api.listLayers()),
      project.draft ? absent(api.compileLog(id)) : Promise.resolve(null),
    ]);
    return { project, draft, rules, runs, jobs, layers, log };
  }, [api, id]);
}

const sum = (c: Record<string, number> | undefined) => Object.values(c ?? {}).reduce((a, b) => a + b, 0);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const latest = (jobs: Job[], kind: string) => jobs.filter((j) => j.kind === kind).sort((a, b) => Date.parse(b.submitted_at) - Date.parse(a.submitted_at))[0];
/** WP3: the most recently started run (the W5 parent and the Results target); null when there is none. */
export const latestRun = (runs: RunSummary[]): RunSummary | null =>
  // The API lists oldest first, so on equal start times the later row wins.
  runs.reduce<RunSummary | null>((best, r) => (!best || Date.parse(r.started_at) >= Date.parse(best.started_at) ? r : best), null);
export const active = (j: Job | undefined) => !!j && (j.state === "running" || j.state === "queued");

export function sideState(d: { project: Project; draft: DraftView | null; runs: RunSummary[]; layers?: LayerOut[] | null }): SideState {
  return {
    bill: !!d.project.bill,
    draft: !!d.project.draft,
    data: !!d.layers && d.layers.length > 0 && d.layers.every((l) => l.has_data && !l.problem),
    left: d.draft?.counts.pending ?? null,
    toDecide: d.draft ? decisionCount(d.draft).total : null,
    decided: d.draft ? sum(d.draft.counts) - (d.draft.counts.pending ?? 0) : null,
    runs: d.runs.length || null,
    latestRun: latestRun(d.runs)?.run_id ?? null,
  };
}

type Row = { title: string; sub?: string; pill?: { text: string; tone?: "ok" | "warn" | "bad" }; icon: IconName; tone: "ok" | "warn" | "muted" | "accent" | "bad"; locked: boolean; to?: string; go?: boolean };

/** The task rows from real state (exported for tests). */
export function taskRows(d: Data, tz: string | undefined): Row[][] {
  const { project, draft, rules, jobs, layers, log } = d;
  const base = `/workbench/projects/${encodeURIComponent(project.id)}`;
  const clauses = log?.steps.find((s) => s.step === "split")?.count;
  const drafted = log?.steps.find((s) => s.step === "extract")?.count;
  const compile = latest(jobs, "compile");
  const total = sum(draft?.counts);
  const pending = draft?.counts.pending ?? 0;
  const decided = total - pending;
  const pendingIds = (draft?.rules_file.rules ?? []).filter((r) => r.status === "pending").map((r) => r.id);
  const nextVersion = draft?.rules_file.version ?? null;
  const committed = rules.length ? rules[rules.length - 1].version : null;
  const runJob = latest(jobs, "run");
  const b = project.bill;
  // Live test 2026-11-30 BUG-12 (J11): the row says the bill in plain words ("Enrolled bill from a web address") and counts pieces, the
  // draft's one term for the parts of the bill (figma mode keeps the design text).
  const billSub = b
    ? FIGMA
      ? [`${cap(b.metadata?.status ?? b.kind)}${b.metadata?.status ? ` ${b.kind}` : ""}`, clauses ? `${clauses} clauses` : null, `read ${dayMonth(b.uploaded_at, tz)}`].filter(Boolean).join(", ")
      : [billSource(b), clauses ? `${clauses} ${clauses === 1 ? "piece" : "pieces"}` : null, `read ${dayMonth(b.uploaded_at, tz)}`].filter(Boolean).join(", ")
    : undefined;
  // B3 (WP2): a failed latest compile is shown failed, never Done.
  const draftFailed = compile?.state === "failed";
  const draftDone = !!project.draft && !active(compile) && !draftFailed;
  const proxies = (layers ?? []).filter((l) => l.known_limits.some((x) => /\bPROXY\b/.test(x))).length;
  const layersOk = !!layers && layers.length > 0 && layers.every((l) => l.has_data && !l.problem);
  const runnable = !!committed && !active(runJob);
  const commitDone = !!nextVersion && rules.some((r) => r.version === nextVersion);
  const canCommit = !!draft && pending === 0 && total > 0 && !commitDone;
  return [
    [
      { title: COPY.addBill, sub: billSub, icon: b ? "check-circle" : "file-text", tone: b ? "ok" : "accent", locked: false, to: `${base}/draft`, pill: b ? { text: COPY.done, tone: "ok" } : { text: NEW_COPY.notStarted } },
      {
        title: COPY.draftWithAi,
        sub: drafted !== undefined && log ? `${drafted} drafted by ${providerName(log.provider)} · ${log.model}` : undefined,
        icon: draftFailed ? "alert" : draftDone ? "check-circle" : active(compile) ? "circle-dashed" : b ? "sparkles" : "lock",
        tone: draftFailed ? "bad" : draftDone ? "ok" : active(compile) ? "warn" : b ? "accent" : "muted",
        locked: !b,
        to: b ? `${base}/draft` : undefined,
        pill: draftFailed ? { text: NEW_COPY.failed, tone: "bad" } : draftDone ? { text: COPY.done, tone: "ok" } : active(compile) ? { text: COPY.inProgress, tone: "warn" } : b ? { text: NEW_COPY.notStarted } : { text: COPY.cannotStart },
      },
    ],
    [
      {
        title: COPY.reviewRules,
        sub: draft ? `${decided} of ${total} decided${pending ? ` · ${pending} left: ${pendingIds.join(", ")}` : ""}` : undefined,
        icon: !draft ? "lock" : pending ? "circle-dashed" : "check-circle",
        tone: !draft ? "muted" : pending ? "warn" : "ok",
        locked: !draft,
        to: draft ? `${base}/review` : undefined,
        pill: !draft ? { text: COPY.cannotStart } : pending ? (decided ? { text: COPY.inProgress, tone: "warn" } : { text: NEW_COPY.notStarted }) : { text: COPY.done, tone: "ok" },
      },
      {
        title: nextVersion ? `${COPY.commitVersion} v${nextVersion}` : COPY.commitVersion,
        sub: canCommit || commitDone ? undefined : COPY.needsDecided,
        icon: commitDone ? "check-circle" : canCommit ? "check" : "lock",
        tone: commitDone ? "ok" : canCommit ? "accent" : "muted",
        locked: !canCommit && !commitDone,
        to: canCommit ? `${base}/review` : undefined,
        pill: commitDone ? { text: COPY.done, tone: "ok" } : canCommit ? undefined : { text: COPY.cannotStart },
      },
    ],
    [
      {
        title: COPY.chooseLayers,
        sub: layers ? `${layers.length} layers${proxies ? ` · ${proxies} uses a PROXY` : ""}` : undefined,
        icon: layersOk ? "check-circle" : "layers",
        tone: layersOk ? "ok" : "muted",
        locked: false,
        go: FIGMA,
        pill: layersOk ? { text: COPY.done, tone: "ok" } : undefined,
      },
    ],
    [
      {
        title: COPY.checkAndRun,
        sub: committed ? `Ready with committed rules v${committed}${pending && nextVersion && nextVersion !== committed ? ` (v${nextVersion} still in review)` : ""}` : undefined,
        icon: runnable ? "play" : "lock",
        tone: "muted",
        locked: !runnable,
        // WP3: the /check route exists, so a runnable row links to it (the accent title marks the link).
        to: runnable ? `${base}/check` : undefined,
        pill: runnable ? { text: `Ready: v${committed} committed`, tone: "ok" } : { text: COPY.cannotStart },
      },
    ],
    [{ title: COPY.previewPublish, sub: COPY.needsRun, icon: "lock", tone: "muted", locked: true, pill: { text: COPY.cannotStart } }],
  ];
}

function TaskRow({ row, k }: { row: Row; k: (p?: string) => string | undefined }): React.JSX.Element {
  const Glyph = FIGMA_ICONS[row.icon];
  const title = <span {...fk(k(`Frame[0]/${row.title}[0]`))}>{row.title}</span>;
  return (
    <li className="wb-row" data-row="" data-locked={String(row.locked)} {...fk(k())}>
      <Glyph size={18} className={`ic-${row.tone}`} {...fk(k(`Icon/${row.icon}[0]`))} />
      <span className="wb-rowtext" {...fk(k("Frame[0]"))}>
        {row.to ? <Link className="wb-rowtitle" to={row.to}>{title}</Link> : <span className={`wb-rowtitle${row.go ? " go" : ""}`}>{title}</span>}
        {row.sub ? <span className="wb-rowsub" {...fk(k(`Frame[0]/${row.sub}[0]`))}>{row.sub}</span> : null}
      </span>
      <span className="wb-fill" aria-hidden="true" />
      {row.pill ? <span className={`wb-pill${row.pill.tone ? ` ${row.pill.tone}` : ""}`} {...fk(k("Frame[2]"))}><span data-study-answer={FIGMA && row.title === COPY.previewPublish && row.locked ? "T5:not_computed" : undefined} {...fk(k(`Frame[2]/${row.pill.text}[0]`))}>{row.pill.text}</span></span> : null}
    </li>
  );
}

export default function ProjectPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const api = useApi();
  const load = useProjectData(id);
  const frame = "w1";
  const k = keyer(frame);
  const openedId = load.state === "ready" ? load.data.project.id : null;
  useEffect(() => {
    if (openedId) rememberProject(openedId);
  }, [openedId]);
  if (load.state !== "ready") {
    return (
      <Shell frame={frame} active="tasks" project={null} side={{}} title={NAV.tasks} tray={trayFor(null)}>
        {load.state === "pending" ? <Pending /> : <ErrorState error={load.error} />}
      </Shell>
    );
  }
  const d = load.data;
  const groups = taskRows(d, api.timeZone);
  const pending = d.draft?.counts.pending ?? 0;
  const runs = [...d.runs].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at)).slice(0, 3);
  const C = "Main[0]/Content[0]";
  const nextTitle = NEW_COPY.decideLast(pending);
  const nextBody = (d.draft?.problems ?? []).join(" ");
  return (
    <Shell frame={frame} active="tasks" project={d.project} side={sideState(d)} title={NAV.tasks} tray={trayFor(d.jobs)}>
      <div className="wb-col" {...fk(k(`${C}/Frame[0]`))}>
        <h1 className="wb-h1"><span {...fk(k(`${C}/Frame[0]/${d.project.title}[0]`))}>{d.project.title}</span></h1>
        <p className="wb-lead" {...fk(k(`${C}/Frame[0]/${COPY.w1Lead}[0]`))}>{COPY.w1Lead}</p>
        <div className="wb-groups">
          {groups.map((rows, g) => {
            const gk = `${C}/Frame[0]/Frame[${g}]`;
            return (
              <section key={g} aria-labelledby={`wb-g${g}`} {...fk(k(gk))}>
                <div className="wb-ghead" {...fk(k(`${gk}/Frame[0]`))}>
                  <span className="wb-num" aria-hidden="true" {...fk(k(`${gk}/Frame[0]/Frame[0]`))}><span {...fk(k(`${gk}/Frame[0]/Frame[0]/${g + 1}[0]`))}>{g + 1}</span></span>
                  <h2 className="wb-h2" id={`wb-g${g}`}><span {...fk(k(`${gk}/Frame[0]/${COPY.groups[g]}[0]`))}>{COPY.groups[g]}</span></h2>
                </div>
                <ul className="wb-list" {...fk(k(`${gk}/Frame[1]`))}>
                  {rows.map((row, r) => <TaskRow key={r} row={row} k={(p) => k(`${gk}/Frame[1]/Frame[${r}]${p ? `/${p}` : ""}`)} />)}
                </ul>
              </section>
            );
          })}
        </div>
      </div>
      <div className="wb-aside" {...fk(k(`${C}/Frame[1]`))}>
        {pending > 0 ? (
          <section className="wb-next" aria-labelledby="wb-next" {...fk(k(`${C}/Frame[1]/Frame[0]`))}>
            <span className="wb-over" {...fk(k(`${C}/Frame[1]/Frame[0]/${COPY.nextStep}[0]`))}>{COPY.nextStep}</span>
            <h2 id="wb-next"><span {...fk(k(`${C}/Frame[1]/Frame[0]/${nextTitle}[0]`))}>{nextTitle}</span></h2>
            {nextBody ? <p {...fk(k(`${C}/Frame[1]/Frame[0]/${nextBody}[0]`))}>{nextBody}</p> : null}
            <Link className="btn primary" to={`/workbench/projects/${encodeURIComponent(d.project.id)}/review`} {...fk(k(`${C}/Frame[1]/Frame[0]/Button[0]`))}>
              <span {...fk(k(`${C}/Frame[1]/Frame[0]/Button[0]/Label[0]`))}>{COPY.continueReview}</span>
            </Link>
          </section>
        ) : null}
        {runs.length ? (
          <section className="wb-card wb-runs" aria-labelledby="wb-runs" {...fk(k(`${C}/Frame[1]/Frame[1]`))}>
            <div className="wb-runhead" {...fk(k(`${C}/Frame[1]/Frame[1]/Frame[0]`))}><h2 id="wb-runs"><span {...fk(k(`${C}/Frame[1]/Frame[1]/Frame[0]/${COPY.recentRuns}[0]`))}>{COPY.recentRuns}</span></h2></div>
            {runs.map((r, i) => {
              const rk = `${C}/Frame[1]/Frame[1]/Frame[${i + 1}]`;
              const id = `run ${r.run_id}`;
              const st = FIGMA ? COPY.runStatus[r.status] : runStatusLive(r.status);
              return (
                <div className="wb-runrow" key={r.run_id} {...fk(k(rk))}>
                  <Link className="wb-runid" to={`/workbench/projects/${encodeURIComponent(d.project.id)}/runs/${encodeURIComponent(r.run_id)}`} {...fk(k(`${rk}/${id}[0]`))}>{id}</Link>
                  <span className="wb-runfoot" {...fk(k(`${rk}/${r.footer}[0]`))}>{r.footer}</span>
                  <span className={`wb-runst${r.status === "published" ? " ok" : ""}`} {...fk(k(`${rk}/${st}[0]`))}>{st}</span>
                </div>
              );
            })}
          </section>
        ) : (
          <Empty text={NEW_COPY.emptyRuns} />
        )}
      </div>
    </Shell>
  );
}
