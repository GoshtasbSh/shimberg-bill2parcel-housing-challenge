// W5 Check and run (/workbench/projects/:id/check): the readiness rows (GET /rules, /layers, /layers/removed), the parent run (the latest
// in GET /runs) with its slow input check (GET /runs/{parent}/check, a loading state that never blocks Start run), and Start run
// (POST /runs; a refusal shows the API's items verbatim, a 202 polls GET /jobs/{job_id} and a done job opens W6). Session F5 made it (WP3).
// No frame draws Cancel, so a run job shows its state only (Actions rule); figma-only copy is the frame's and renders in the Vite mode figma only.
import { useEffect, useId, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { ApiError, type InputCheck, type Job, type RemovedLayer, type RunSummary } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { designFixture } from "../fixtures/source";
import { designOr, designTexts, FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NAV, NEW_COPY, RUN_FIGMA } from "./copy";
import { absent, active, latest, latestRun, sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor } from "./Shell";
import { ErrorBox, ErrorState, errorHeading, Pending } from "./states";
import "./workbench.css";

/** Milliseconds between two GET /jobs/{job_id} polls; the first poll after a start goes at once. */
export const POLL_MS = 1000;
const C = "Main[0]/Content[0]";
const T = `${C}/Frame[0]/Frame[0]`;
/** Frame rows that draw the "changed" chip (W5 rows 0 and 2); figma mode only, the live page has no assumption edits to show. */
const FIGMA_CHANGED = new Set([0, 2]);
/** Frame titles of the What differs items that are not later fields (item 0's title is). */
const FIGMA_DIFF_TITLES = ["", "Builder margin", "Soft costs"];

type Row = { label: string; value: string };

function ReadyRow({ row, i, k }: { row: Row; i: number; k: (p?: string) => string | undefined }): React.JSX.Element {
  const rk = `${T}/Frame[${i}]`;
  return (
    <tr className="wb-crow" {...fk(k(rk))}>
      <th scope="row"><span {...fk(k(`${rk}/${row.label}[0]`))}>{row.label}</span></th>
      <td><span {...fk(k(`${rk}/${row.value}[0]`))}>{row.value}</span></td>
      {FIGMA && FIGMA_CHANGED.has(i) ? <td className="wb-chg" {...fk(k(`${rk}/Frame[0]`))}><span {...fk(k(`${rk}/Frame[0]/${RUN_FIGMA.changed}[0]`))}>{RUN_FIGMA.changed}</span></td> : null}
      {FIGMA ? <td className="wb-change"><span {...fk(k(`${rk}/${RUN_FIGMA.change}[0]`))}>{RUN_FIGMA.change}</span></td> : null}
    </tr>
  );
}

/** The What differs panel: live, the parent's input check (slow re-hash, its own loading state); figma, the frame's items. */
function Differs({ projectId, parent, k }: { projectId: string; parent: RunSummary; k: (p?: string) => string | undefined }): React.JSX.Element {
  const api = useApi();
  const check = useLoad<InputCheck>(() => api.runCheck(projectId, parent.run_id), [api, projectId, parent.run_id]);
  const P = `${C}/Frame[1]`;
  const title = designOr("w5", P, COPY.whatDiffers(parent.run_id));
  const head = useId();
  const Arrow = FIGMA_ICONS["arrow-right"];
  let body: React.ReactNode;
  if (FIGMA) {
    body = [0, 1, 2].map((i) => {
      const ik = `${P}/Frame[${i}]`;
      const name = designOr("w5", ik, FIGMA_DIFF_TITLES[i]);
      const [from = "", to = ""] = designTexts("w5", `${ik}/Frame[0]`).map((t) => t.value);
      return (
        <div className="wb-ditem" key={i} {...fk(k(ik))}>
          <span className="wb-dname" {...fk(k(`${ik}/${name}[0]`))}>{name}</span>
          <span className="wb-dvals" {...fk(k(`${ik}/Frame[0]`))}>
            <s {...fk(k(`${ik}/Frame[0]/${from}[0]`))}>{from}</s>
            <Arrow size={12} {...fk(k(`${ik}/Frame[0]/Icon/arrow-right[0]`))} />
            <span {...fk(k(`${ik}/Frame[0]/${to}[0]`))}>{to}</span>
          </span>
        </div>
      );
    });
  } else if (check.state === "pending") {
    body = <p className="wb-ditem wb-pending" aria-busy="true" role="status">{NEW_COPY.checkPending(parent.run_id)}</p>;
  } else if (check.state === "error") {
    body = <ErrorBox error={check.error} compact />;
  } else if (!check.data.stale) {
    body = <p className="wb-ditem" role="status">{NEW_COPY.inputsSame(parent.run_id)}</p>;
  } else {
    body = (
      <div className="wb-ditem">
        <p className="wb-dname">{NEW_COPY.inputsChanged(parent.run_id)}</p>
        <ul className="wb-dlist">{check.data.reasons.map((r, n) => <li key={n}>{r}</li>)}</ul>
      </div>
    );
  }
  // The frame's panel note is tagged as a design-fixture data value (field run_hash), so figma mode reads it from the fixture.
  const note = FIGMA ? (designFixture("w5")?.data.find((f) => f.key.startsWith(`w5/${P}/`) && f.field === "run_hash")?.value ?? "") : NEW_COPY.runHashNote;
  return (
    <section className="wb-card wb-differs" aria-labelledby={head} {...fk(k(P))}>
      <h2 id={head}><span {...fk(k(`${P}/${title}[0]`))}>{title}</span></h2>
      {body}
      <p className="wb-dnote" {...fk(k(`${P}/${note}[0]`))}>{note}</p>
    </section>
  );
}

export default function CheckPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const api = useApi();
  const go = useNavigate();
  const load = useProjectData(id);
  const removed = useLoad<RemovedLayer[] | null>(() => absent(api.listRemovedLayers()), [api]);
  const frame = "w5";
  const k = keyer(frame);
  const [polled, setPolled] = useState<Job | null>(null);
  const [failure, setFailure] = useState<{ error: unknown; heading: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const polls = useRef(0);
  const loadedJob = load.state === "ready" ? latest(load.data.jobs, "run") : undefined;
  const job = polled ?? (active(loadedJob) ? loadedJob : null);
  const running = active(job ?? undefined);

  // Poll the run job (live only: the figma fixture is a still frame). Done opens W6; failed lists its reasons with the refusals.
  useEffect(() => {
    if (FIGMA || !job || !running) return;
    let stop = false;
    const t = window.setTimeout(() => {
      polls.current++;
      api.getJob(job.id).then(
        (j) => {
          if (stop) return;
          setPolled(j);
          if (j.state === "done" && j.result?.run_id) go(`/workbench/projects/${encodeURIComponent(id)}/runs/${encodeURIComponent(j.result.run_id)}`);
          else if (j.state === "failed") setFailure({ error: new ApiError(409, j.error ?? { code: "failed", reason: NEW_COPY.runState(j.state), items: [] }), heading: NEW_COPY.runStopped });
        },
        (e: unknown) => !stop && setFailure({ error: e, heading: errorHeading(e) }),
      );
    }, polls.current === 0 ? 0 : POLL_MS);
    return () => {
      stop = true;
      window.clearTimeout(t);
    };
  }, [api, go, id, job, running]);

  const start = async (): Promise<void> => {
    setBusy(true);
    setFailure(null);
    try {
      polls.current = 0;
      setPolled(await api.startRun(id, {}));
    } catch (e) {
      setFailure({ error: e, heading: e instanceof ApiError && e.status < 500 ? NEW_COPY.runRefused : errorHeading(e) });
    } finally {
      setBusy(false);
    }
  };

  if (load.state !== "ready" || removed.state !== "ready") {
    const error = load.state === "error" ? load.error : removed.state === "error" ? removed.error : null;
    return (
      <Shell frame={frame} active="check" project={null} side={{}} title={NAV.check} tray={trayFor(null)}>
        {error ? <ErrorState error={error} /> : <Pending />}
      </Shell>
    );
  }
  const d = load.data;
  const parent = latestRun(d.runs);
  const committed = d.rules.length ? d.rules[d.rules.length - 1] : null;
  const inReview = d.draft && committed && d.draft.rules_file.version !== committed.version && (d.draft.counts.pending ?? 0) > 0 ? NEW_COPY.inReview(d.draft.rules_file.version) : "";
  const live: Row[] = [
    { label: COPY.w5Rows[0], value: committed ? `${NEW_COPY.rulesLine(committed.version, committed.hash)}${inReview}` : NEW_COPY.noCommitted },
    { label: COPY.w5Rows[1], value: NEW_COPY.layersLine(d.layers?.length ?? 0, (removed.data ?? []).map((r) => r.layer_id)) },
    { label: COPY.w5Rows[6], value: parent ? NEW_COPY.comparedWith(parent.run_id, parent.status) : NEW_COPY.firstRun },
  ];
  const rows: Row[] = FIGMA ? COPY.w5Rows.map((label, i) => ({ label, value: designOr(frame, `${T}/Frame[${i}]`, "") })) : live;
  const jobs = polled ? [...d.jobs.filter((j) => j.id !== polled.id), polled] : d.jobs;
  const info = FIGMA ? designOr(frame, `${C}/Frame[0]/Frame[1]`, "") : "";
  const startLabel = designOr(frame, `${C}/Frame[0]/Frame[2]/Button[0]`, NEW_COPY.startRun);
  const step = job?.steps?.find((s) => s.state === "running");
  const Info = FIGMA_ICONS.info;
  return (
    <Shell frame={frame} active="check" project={d.project} side={sideState(d)} title={NAV.check} tray={trayFor(jobs)}>
      <div className="wb-col wb-check" {...fk(k(`${C}/Frame[0]`))}>
        <h1 className="wb-h1" id="wb-w5h"><span {...fk(k(`${C}/Frame[0]/${COPY.w5Title}[0]`))}>{COPY.w5Title}</span></h1>
        <table className="wb-ctable" aria-labelledby="wb-w5h" {...fk(k(T))}>
          <tbody>{rows.map((row, i) => <ReadyRow key={row.label} row={row} i={i} k={k} />)}</tbody>
        </table>
        {info ? (
          <p className="wb-info wb-cinfo" {...fk(k(`${C}/Frame[0]/Frame[1]`))}>
            <Info size={16} {...fk(k(`${C}/Frame[0]/Frame[1]/Icon/info[0]`))} />
            <span {...fk(k(`${C}/Frame[0]/Frame[1]/${info}[0]`))}>{info}</span>
          </p>
        ) : null}
        <div className="wb-cbtns" {...fk(k(`${C}/Frame[0]/Frame[2]`))}>
          <Button kind="primary" disabled={!FIGMA && (busy || running)} onClick={() => void start()} figmaKey={k(`${C}/Frame[0]/Frame[2]/Button[0]`)}>
            <span {...fk(k(`${C}/Frame[0]/Frame[2]/Button[0]/Label[0]`))}>{startLabel}</span>
          </Button>
          {FIGMA ? (
            <Button kind="ghost" figmaKey={k(`${C}/Frame[0]/Frame[2]/Button[1]`)}>
              <span {...fk(k(`${C}/Frame[0]/Frame[2]/Button[1]/Label[0]`))}>{RUN_FIGMA.saveDraft}</span>
            </Button>
          ) : null}
        </div>
        {!FIGMA && job && !failure ? (
          <p className="wb-runstate" role="status" aria-busy={running}>
            <span>{NEW_COPY.runState(job.state)}</span>
            {step ? <span className="wb-time">{` · ${step.name}${step.detail ? `: ${step.detail}` : ""}`}</span> : null}
          </p>
        ) : null}
        {failure ? <ErrorBox error={failure.error} heading={failure.heading} /> : null}
      </div>
      {parent ? <div className="wb-aside wb-caside"><Differs projectId={d.project.id} parent={parent} k={k} /></div> : null}
    </Shell>
  );
}
