// W2 Draft rules (AI) and W2b provider refused (/workbench/projects/:id/draft): add the bill (POST /bill with a file, /bill/text or /bill/url), start a compile
// (POST /compile, 202, then poll GET /jobs/{job_id}), the job's steps, Stop (POST /jobs/{id}/cancel) and the drafted rules so far.
// W2b renders the ApiError {code, reason, items} of a refused compile, from the synchronous 409 or from a failed job, exactly as sent.
// Session F5 made it (WP1). The model only proposes rules; a person decides every one on the review page.
// Session V28b (WP1, A1-2): the compile sends the provider held on Settings (keyStore), its key only in that request's header; with None
// held there is no compile, and a refused key links back to Settings.
// Live test 2026-11-30 fix round 1 (J11): live, the page shows the added bill (BillPanel, the sidebar Bill link lands on #bill), the
// draft's piece count, model requests and seconds, Stop with what stays then "stopping", drafted rules in plain words, and the readers
// of the last draft with their hosts and request counts.
// Team lead approval 2026-11-25 (Figma W2a, W2c): the live page also shows the question setup, the cited questions in topics with stars
// and the user's own questions, before a draft, and what each topic found after it (QuestionSetup). The figma frames are unchanged.
import { useEffect, useId, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { ApiError, type CompileLog, type DraftView, type Job, type JobStep, type LayerOut, type Project, type ProjectQuestions, type Providers, type QuestionList, type RunSummary } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { clock, designOr, designTexts, elapsed, FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NAV, NEW_COPY, providerName } from "./copy";
import { compileAuth, currentRoles, keyState, unreadyReason } from "./keyStore";
import { Modal } from "./Modal";
import { ReadersSummary } from "./AiSetup";
import { BillPanel, LIVE_STEPS, progressText, ReadersUsed, type JobLive, type LogLive } from "./BillPanel";
import { readerLines } from "./readers";
import { QuestionSetup } from "./QuestionSetup";
import { providersOnce, Shell, trayFor } from "./Shell";
import { sideState } from "./ProjectPage";
import { Empty, ErrorBox, ErrorState, Pending } from "./states";
import "./workbench.css";

type Data = {
  project: Project;
  draft: DraftView | null;
  runs: RunSummary[];
  jobs: Job[];
  log: CompileLog | null;
  layers: LayerOut[] | null;
  questions: QuestionList | null;
  setup: ProjectQuestions | null;
  providers?: Providers | null;
};
const POLL_MS = 1500;
/** Drafted rules in plain words (BUG-19, J11): "approval by right: yes", never the raw note codes. */
const plainField = (f: string): string => f.replace(/_/g, " ");
const plainValue = (v: unknown): string => (v === true ? "yes" : v === false ? "no" : String(v));

/** The pre-draft dialog (team lead 2026-11-29): the three readers the draft will use, Settings to change them, Start. */
function ReadersDialog({ providers, projectId, onStart, onClose }: { providers: Providers; projectId: string; onStart: () => void; onClose: () => void }): React.JSX.Element {
  const blocked = readerLines(providers, keyState(), currentRoles()).filter((r) => r.problem);
  const back = `/workbench/projects/${encodeURIComponent(projectId)}/draft`;
  return (
    <Modal title="Three AI readers will read this bill" onClose={onClose} k={() => undefined} className="wb-readers-dlg">
      <p className="wbs-rintro">Each reader is a different AI model. Rules two readers agree on are kept as agreed; the tie-breaker reads only where readers 1 and 2 disagree; anything still disputed comes to you in Review rules.</p>
      <ReadersSummary providers={providers} />
      {blocked.length ? <p className="wb-why bad" role="alert">{`Fix ${blocked.length === 1 ? "this reader" : "these readers"} in Settings before the draft can start.`}</p> : null}
      <div className="wb-dlgacts">
        <Link className="btn secondary m" to={`/workbench/settings?back=${encodeURIComponent(back)}`}>Change readers in Settings</Link>
        <span className="wb-fill" aria-hidden="true" />
        <button type="button" className="btn ghost m" onClick={onClose}>Cancel</button>
        <button type="button" className="btn primary m" disabled={blocked.length > 0} onClick={onStart}>Start the draft</button>
      </div>
    </Modal>
  );
}

async function absent<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 409)) return null;
    throw e;
  }
}
const latestCompile = (jobs: Job[]) => jobs.filter((j) => j.kind === "compile").sort((a, b) => Date.parse(b.submitted_at) - Date.parse(a.submitted_at))[0];
const isActive = (j: Job | null | undefined) => !!j && (j.state === "running" || j.state === "queued");
/** A provider key refusal (HTTP 401 or 403 in the API's own reason): only then does the page say the key was refused. */
export const keyRefused = (e: ApiError | null) => !!e && e.code === "provider_error" && /\b40[13]\b/.test(e.reason);

function BillForm({ id, onDone }: { id: string; onDone: () => void }): React.JSX.Element {
  const api = useApi();
  const tid = useId();
  const uid = useId();
  const fid = useId();
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const send = async (e: React.FormEvent, call: () => Promise<unknown>): Promise<void> => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await call();
      onDone();
    } catch (err) {
      setError(err);
    }
    setBusy(false);
  };
  return (
    <Empty text={NEW_COPY.emptyDraft}>
      {error ? <ErrorBox error={error} compact /> : null}
      <form className="wb-form" onSubmit={(e) => void send(e, () => (file ? api.billFile(id, file) : Promise.reject(new Error(NEW_COPY.billFile))))}>
        <label htmlFor={fid}>{NEW_COPY.billFile}</label>
        <input id={fid} type="file" accept=".pdf,application/pdf,.txt,text/plain,.html,.htm,text/html" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <Button kind="primary" size="m" type="submit" disabled={busy || !file}>{NEW_COPY.uploadBill}</Button>
      </form>
      <form className="wb-form" onSubmit={(e) => void send(e, () => api.billText(id, text))}>
        <label htmlFor={tid}>{NEW_COPY.billText}</label>
        <textarea id={tid} rows={6} value={text} onChange={(e) => setText(e.target.value)} />
        <Button kind="primary" size="m" type="submit" disabled={busy}>{COPY.addBill}</Button>
      </form>
      <form className="wb-form" onSubmit={(e) => void send(e, () => api.billUrl(id, url))}>
        <label htmlFor={uid}>{NEW_COPY.billUrl}</label>
        <input id={uid} type="url" inputMode="url" autoComplete="off" value={url} onChange={(e) => setUrl(e.target.value)} />
        <Button kind="secondary" size="m" type="submit" disabled={busy}>{NEW_COPY.fetchBill}</Button>
      </form>
    </Empty>
  );
}

type StepView = { s: JobStep; label: string; kind: "done" | "run" | "wait" | "fail" };
function stepViews(steps: JobStep[]): StepView[] {
  let main = false;
  return steps.map((s) => {
    const label = (FIGMA ? COPY.steps[s.name] : (LIVE_STEPS[s.name] ?? COPY.steps[s.name])) ?? s.name;
    if (s.state === "done") return { s, label, kind: "done" };
    if (s.state === "failed") {
      main = true; // after a failed step nothing runs: the steps that were running alongside show as waiting
      return { s, label: `${label}: ${COPY.stopped}`, kind: "fail" };
    }
    const kind = main ? "wait" : "run";
    main = true;
    return { s, label, kind };
  });
}

export default function DraftPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const api = useApi();
  const load = useLoad<Data>(async () => {
    const project = await api.getProject(id);
    const [draft, runs, jobs, log, layers] = await Promise.all([absent(api.getDraft(id)), api.listRuns(id), api.listJobs(id), absent(api.compileLog(id)), absent(api.listLayers())]);
    // The question setup is live only (the figma fixture has no such routes); a failure leaves the page as it was.
    const [questions, setup, providers] = FIGMA ? [null, null, null] : await Promise.all([api.questionList().catch(() => null), api.projectQuestions(id).catch(() => null), providersOnce(api)]);
    return { project, draft, runs, jobs, log, layers, questions, setup, providers };
  }, [api, id]);
  const [polled, setPolled] = useState<Job | null>(null);
  const [refusal, setRefusal] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [setupNow, setSetupNow] = useState<ProjectQuestions | null>(null);
  const [setupErr, setSetupErr] = useState<unknown>(null);
  // Team lead 2026-11-29: before a draft starts, a dialog names the three AI readers and offers Settings to change them.
  const [ask, setAsk] = useState(false);
  // BUG-14 (J11): Stop first says what stays (the job's on_stop), then "stopping" until POST /cancel answers; a 1 s tick keeps the
  // running seconds live (live only, and only while a job runs).
  const [confirmStop, setConfirmStop] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [stopText, setStopText] = useState("");
  const [, setTick] = useState(0);
  const { hash } = useLocation();
  const job = load.state === "ready" ? (polled && polled.project_id === load.data.project.id ? polled : (latestCompile(load.data.jobs) ?? null)) : null;
  const running = isActive(job);
  const reload = load.reload;

  // Poll the running compile (live only: the figma fixture is a still frame). When it ends, reload the draft, jobs and log.
  useEffect(() => {
    if (FIGMA || !running || !job) return;
    let stop = false;
    const t = window.setTimeout(() => {
      api.getJob(job.id).then(
        (j) => {
          if (stop) return;
          setPolled(j);
          if (!isActive(j)) void reload();
        },
        () => undefined,
      );
    }, POLL_MS);
    return () => {
      stop = true;
      window.clearTimeout(t);
    };
  }, [api, job, running, reload]);

  useEffect(() => {
    if (FIGMA || !running) return;
    const t = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(t);
  }, [running]);
  // The sidebar Bill link (BUG-9) lands on #bill: bring the bill panel into view once the page has loaded.
  const loaded = load.state === "ready";
  useEffect(() => {
    if (!loaded || hash !== "#bill") return;
    const el = document.getElementById("bill");
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start" });
  }, [loaded, hash]);

  if (load.state !== "ready") {
    return (
      <Shell frame="w2" active="draft" project={null} side={{}} title={NAV.draft} tray={trayFor(null)}>
        {load.state === "pending" ? <Pending /> : <ErrorState error={load.error} />}
      </Shell>
    );
  }
  const d = load.data;
  const jobs = polled ? [...d.jobs.filter((j) => j.id !== polled.id), polled] : d.jobs;
  // B2 (WP2): a failed job always shows the W2b layout; its reason is job.error when the API sent one, else the job state.
  const failedJob = job?.state === "failed" ? new ApiError(409, job.error ?? { code: "failed", reason: NEW_COPY.stoppedState(job.state), items: [] }) : null;
  const error = refusal ?? failedJob;
  const frame = error ? "w2b" : "w2";
  const k = keyer(frame);
  const C = "Main[0]/Content[0]";
  const H = `${C}/Frame[0]/Frame[0]/Frame[0]`;
  const tz = api.timeZone;
  const bill = d.project.bill;
  const billName = bill?.metadata?.bill_number ?? d.project.title;
  const prov = d.log ? [providerName(d.log.provider), d.log.model] : [];
  const tray = trayFor(jobs);
  const trayText = designOr(frame, "Main[0]/Workbench top bar[0]/Job tray[0]", tray.text);

  const start = async (): Promise<void> => {
    setBusy(true);
    setRefusal(null);
    try {
      const unready = unreadyReason();
      if (unready !== null) {
        setRefusal(new ApiError(0, { code: "reader_unset", reason: `${unready} Pick one in Settings before the draft starts.`, items: [] }));
        return;
      }
      const auth = compileAuth();
      if (auth === null) {
        setRefusal(new ApiError(0, { code: "ai_off", reason: NEW_COPY.aiOff, items: [] }));
        return;
      }
      setPolled(await api.compile(id, auth));
    } catch (e) {
      // L3 (WP2): a network failure is shown in the same error state, never rethrown from the void handler.
      setRefusal(e instanceof ApiError ? e : new ApiError(0, { code: "network", reason: e instanceof Error ? e.message : String(e), items: [] }));
    } finally {
      setBusy(false);
    }
  };
  const setup = setupNow ?? d.setup;
  const saveSetup = async (next: ProjectQuestions): Promise<void> => {
    const before = setup;
    setSetupNow(next);
    setSetupErr(null);
    try {
      setSetupNow(await api.saveQuestions(id, next));
    } catch (e) {
      setSetupNow(before);
      setSetupErr(e);
    }
  };
  const questionProps =
    !FIGMA && bill && d.questions && setup ? { list: d.questions, setup, log: d.log?.coverage_table ? d.log : null, editable: !running && !busy, onChange: (n: ProjectQuestions) => void saveSetup(n), reviewTo: d.draft ? `/workbench/projects/${encodeURIComponent(id)}/review` : undefined } : null;
  const stopJob = async (): Promise<void> => {
    if (!job) return;
    setBusy(true);
    setConfirmStop(false);
    setStopping(true);
    try {
      setPolled(await api.cancelJob(job.id));
      void reload();
    } catch (e) {
      if (e instanceof ApiError) setRefusal(e);
    } finally {
      setBusy(false);
      setStopping(false);
    }
  };
  const liveJob = job as JobLive | null;
  const onStop = liveJob?.progress?.on_stop || "Stop ends this draft.";

  let title: string = NAV.draft;
  let meta: string | null = null;
  if (error) {
    title = keyRefused(error) ? COPY.refusedTitle : NEW_COPY.stoppedGeneric;
    meta = designOr(frame, H, [...prov, failedJob && job?.finished_at ? `${error.code} at ${clock(job.finished_at, tz, true)}` : error.code].filter(Boolean).join(" · "));
  } else if (running && job) {
    title = `${COPY.draftingFrom} ${billName}`;
    const started = job.started_at ?? job.submitted_at;
    meta = [...prov, `started ${clock(started, tz)}`, elapsed((api.now() - Date.parse(started)) / 1000)].join(" · ");
  }
  const views = job ? stepViews(job.steps) : [];
  const split = job?.steps.find((s) => s.name === "split")?.count ?? null;
  const total = Object.values(d.draft?.counts ?? {}).reduce((a, b) => a + b, 0);
  const rules = d.draft?.rules_file.rules ?? [];
  const checked = job?.steps.find((s) => s.name === "attach_quotes")?.count ?? rules.filter((r) => r.evidence_quote).length;
  const review = `/workbench/projects/${encodeURIComponent(id)}/review`;
  const notUsed = new Set(d.draft?.not_consumed ?? []);
  const Stop = FIGMA_ICONS.stop;
  const Info = FIGMA_ICONS.info;
  const Ok = FIGMA_ICONS["check-circle"];
  const Alert = FIGMA_ICONS.alert;
  const log = FIGMA ? [1, 2, 3, 4].map((i) => ({ i, texts: designTexts(frame, `${C}/Frame[0]/Log[0]/Frame[${i}]`) })).filter((l) => l.texts.length) : [];

  return (
    <Shell frame={frame} active="draft" project={d.project} side={sideState(d)} title={NAV.draft} tray={{ ...tray, text: trayText }}>
      <div className="wb-col" {...fk(k(`${C}/Frame[0]`))}>
        <div className={`wb-dhead${error ? " half" : ""}`} {...fk(k(`${C}/Frame[0]/Frame[0]`))}>
          <div className="wb-dtitle" {...fk(k(H))}>
            <h1 className="wb-h1"><span {...fk(k(`${H}/${title}[0]`))}>{title}</span></h1>
            {meta ? <p className="wb-meta" {...fk(k(`${H}/${meta}[0]`))}>{meta}</p> : null}
          </div>
          <span className="wb-fill" aria-hidden="true" />
          {running && !error ? (
            <button type="button" className="wb-stop" onClick={() => (FIGMA ? void stopJob() : setConfirmStop(true))} disabled={busy || stopping || !!liveJob?.stopping} {...fk(k(`${C}/Frame[0]/Frame[0]/Frame[2]`))}>
              <Stop size={16} {...fk(k(`${C}/Frame[0]/Frame[0]/Frame[2]/Icon/stop[0]`))} />
              <span {...fk(k(`${C}/Frame[0]/Frame[0]/Frame[2]/${COPY.stop}[0]`))}>{COPY.stop}</span>
            </button>
          ) : null}
          {!running && bill && (!error || !FIGMA) ? <Button kind="primary" onClick={() => (FIGMA || !d.providers ? void start() : setAsk(true))} disabled={busy}>{COPY.draftWithAi}</Button> : null}
        </div>
        {!FIGMA && running && liveJob ? (
          <p className="wb-progress" role="status" aria-label="Draft progress" aria-live="off">
            {progressText(liveJob, (api.now() - Date.parse(liveJob.started_at ?? liveJob.submitted_at)) / 1000, stopping)}
          </p>
        ) : null}
        {!FIGMA && running && confirmStop ? (
          <div className="wb-stopask" role="group" aria-label="Stop the draft?">
            <p>{onStop}</p>
            <div className="wb-dlgacts">
              <button type="button" className="btn ghost m" onClick={() => setConfirmStop(false)}>Keep drafting</button>
              <button type="button" className="btn primary m" onClick={() => { setStopText(onStop); void stopJob(); }}>Stop the draft</button>
            </div>
          </div>
        ) : null}
        {!FIGMA && job?.state === "cancelled" ? <p className="wb-progress" role="status">{`Draft stopped.${stopText ? ` ${stopText}` : ""}`}</p> : null}
        {error ? (
          <div className="wb-err" role="alert" {...fk(k(`${C}/Frame[0]/Error[0]`))}>
            <p className="wb-err-head" {...fk(k(`${C}/Frame[0]/Error[0]/${error.reason}[0]`))}>{error.reason}</p>
            {error.items.length ? <ul>{error.items.map((it, n) => <li key={n}>{it}</li>)}</ul> : null}
            {keyRefused(error) ? <p {...fk(k(`${C}/Frame[0]/Error[0]/${COPY.refusedBody}[0]`))}>{FIGMA ? COPY.refusedBody : NEW_COPY.refusedBodyLive}</p> : null}
            <div className="wb-err-actions" {...fk(k(`${C}/Frame[0]/Error[0]/Frame[0]`))}>
              {FIGMA && keyRefused(error) ? <Button kind="primary" size="m" figmaKey={k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[0]`)}><span {...fk(k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[0]/Label[0]`))}>{COPY.enterKey}</span></Button> : null}
              {!FIGMA && (keyRefused(error) || error.code === "ai_off" || error.code === "no_key") ? (
                <Link className="btn primary m" to="/workbench/settings">{NEW_COPY.openSettings}</Link>
              ) : null}
              {total > 0 ? (
                <Link className="btn secondary m" to={review} {...fk(k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[1]`))}><span {...fk(k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[1]/Label[0]`))}>{NEW_COPY.reviewDrafted(total)}</span></Link>
              ) : null}
              {FIGMA && keyRefused(error) ? <Button kind="ghost" size="m" figmaKey={k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[2]`)}><span {...fk(k(`${C}/Frame[0]/Error[0]/Frame[0]/Button[2]/Label[0]`))}>{COPY.switchNone}</span></Button> : null}
            </div>
          </div>
        ) : null}
        <div className="wb-info" {...fk(k(`${C}/Frame[0]/Frame[1]`))}>
          <Info size={16} {...fk(k(`${C}/Frame[0]/Frame[1]/Icon/info[0]`))} />
          <p {...fk(k(`${C}/Frame[0]/Frame[1]/${COPY.modelNote}[0]`))}>{COPY.modelNote}</p>
        </div>
        {!bill ? <BillForm id={id} onDone={reload} /> : null}
        {!FIGMA && bill ? <BillPanel bill={bill} projectId={id} pieces={(d.log?.steps.find((s) => s.step === "split")?.count ?? null)} /> : null}
        {setupErr ? <ErrorBox error={setupErr} compact /> : null}
        {questionProps ? <QuestionSetup {...questionProps} part="topics" /> : null}
        {views.length ? (
          <ol className="wb-list wb-steps" aria-label={NAV.draft} {...fk(k(`${C}/Frame[0]/Frame[2]`))}>
            {views.map((v, i) => {
              const rk = `${C}/Frame[0]/Frame[2]/Frame[${i}]`;
              const icon = v.kind === "done" ? "check-circle" : v.kind === "wait" ? "clock" : "circle-dashed";
              const Glyph = FIGMA_ICONS[icon];
              const time = v.kind === "wait" || v.s.elapsed_s <= 0 ? "" : elapsed(v.s.elapsed_s);
              const bar = (v.kind === "run" || v.kind === "fail") && split && v.s.count !== null ? Math.round((Math.min(v.s.count, split) / split) * 160) : null;
              return (
                <li key={i} className={`wb-row wb-step ${v.kind}`} {...fk(k(rk))}>
                  <Glyph size={18} className={v.kind === "done" ? "ic-ok" : v.kind === "wait" ? "ic-muted" : "ic-accent"} {...fk(k(`${rk}/Icon/${icon}[0]`))} />
                  <span className="wb-rowtext" {...fk(k(`${rk}/Frame[0]`))}>
                    <span className="wb-rowtitle"><span {...fk(k(`${rk}/Frame[0]/${v.label}[0]`))}>{v.label}</span></span>
                    {v.s.detail ? <span className="wb-rowsub" {...fk(k(`${rk}/Frame[0]/${v.s.detail}[0]`))}>{!FIGMA && v.s.name === "score" && v.s.count !== null ? `${v.s.count} rules passed the checks · ${v.s.detail}` : v.s.detail}</span> : null}
                  </span>
                  <span className="wb-fill" aria-hidden="true" />
                  {bar !== null ? (
                    <span className="wb-track" role="progressbar" aria-label={v.label} aria-valuemin={0} aria-valuemax={split ?? 0} aria-valuenow={v.s.count ?? 0} {...fk(k(`${rk}/Frame[2]`))}>
                      <span className="wb-bar" style={{ width: bar }} {...fk(k(`${rk}/Frame[2]/Rectangle[0]`))} />
                    </span>
                  ) : null}
                  {time ? <span className="wb-time" {...fk(k(`${rk}/${time}[0]`))}>{time}</span> : null}
                </li>
              );
            })}
          </ol>
        ) : null}
        {log.length ? (
          <section className="wb-log" aria-label={COPY.log} {...fk(k(`${C}/Frame[0]/Log[0]`))}>
            <div className="wb-loghead" {...fk(k(`${C}/Frame[0]/Log[0]/Frame[0]`))}>
              <span className="wb-over" {...fk(k(`${C}/Frame[0]/Log[0]/Frame[0]/${COPY.log}[0]`))}>{COPY.log}</span>
              <span className="wb-fill" aria-hidden="true" />
              <span className="wb-logsub" {...fk(k(`${C}/Frame[0]/Log[0]/Frame[0]/${COPY.logFollow}[0]`))}>{COPY.logFollow}</span>
            </div>
            {log.map((l) => (
              <div className="wb-logline" key={l.i} {...fk(k(`${C}/Frame[0]/Log[0]/Frame[${l.i}]`))}>
                {l.texts.map((t, n) => <span key={t.key} className={n === 0 ? "wb-logno" : undefined} {...fk(k(t.key))}>{t.value}</span>)}
              </div>
            ))}
          </section>
        ) : null}
      </div>
      <div className="wb-aside wide" {...fk(k(`${C}/Frame[1]`))}>
        {questionProps ? <QuestionSetup {...questionProps} part="own" /> : null}
        {!FIGMA && d.log && !running ? <ReadersUsed log={d.log as LogLive} /> : null}
        {rules.length ? (
          <section className="wb-card wb-drafted" aria-labelledby="wb-drafted" {...fk(k(`${C}/Frame[1]/Frame[0]`))}>
            <h2 id="wb-drafted"><span {...fk(k(`${C}/Frame[1]/Frame[0]/${COPY.draftedSoFar}[0]`))}>{COPY.draftedSoFar}</span></h2>
            <p {...fk(k(`${C}/Frame[1]/Frame[0]/${COPY.draftedNote}[0]`))}>{COPY.draftedNote}</p>
            {!FIGMA ? <p>{`${Math.min(4, rules.length)} of ${rules.length} drafted rules shown`}</p> : null}
            <ul>
              {rules.slice(0, 4).map((r, i) => {
                const rk = `${C}/Frame[1]/Frame[0]/Frame[${i}]`;
                const label = FIGMA ? (r.note ?? `${r.field}: ${String(r.value)}`) : `${plainField(r.field)}: ${plainValue(r.value)}`;
                const why = FIGMA ? [] : [/REVIEW FIRST|NEEDS REVIEW/.test(r.note ?? "") ? "Check this rule first in Review" : null, notUsed.has(r.field) ? "Context only: kept in the rules file and the report, not simulated" : null].filter(Boolean);
                const Glyph = r.evidence_quote ? Ok : Alert;
                return (
                  <li className="wb-drow" key={r.id} {...fk(k(rk))}>
                    <span className="wb-rid" {...fk(k(`${rk}/${r.id}[0]`))}>{r.id}</span>
                    <span className="wb-rlabel" {...fk(k(`${rk}/${label}[0]`))}>{label}{why.length ? <span className="wb-rowsub">{why.join(" · ")}</span> : null}</span>
                    <Glyph size={14} className={r.evidence_quote ? "ic-ok" : "ic-warn"} style={{ color: r.evidence_quote ? "var(--status-good-text)" : "var(--status-warn-text)" }} aria-hidden={false} role="img" aria-label={r.evidence_quote ? NEW_COPY.quoteChecked : NEW_COPY.quoteNotChecked} {...fk(k(`${rk}/Icon/${r.evidence_quote ? "check-circle" : "alert"}[0]`))} />
                  </li>
                );
              })}
            </ul>
            <Link className="btn secondary m" to={review} {...fk(k(`${C}/Frame[1]/Frame[0]/Button[0]`))}><span {...fk(k(`${C}/Frame[1]/Frame[0]/Button[0]/Label[0]`))}>{FIGMA ? NEW_COPY.startReviewing(checked) : `Review all ${rules.length} drafted rules (${checked} quotes found word for word)`}</span></Link>
          </section>
        ) : null}
      </div>
      {ask && d.providers ? <ReadersDialog providers={d.providers} projectId={d.project.id} onClose={() => setAsk(false)} onStart={() => { setAsk(false); void start(); }} /> : null}
    </Shell>
  );
}
