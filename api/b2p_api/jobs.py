"""This file runs long work (compile, run, refresh, calibrate) as jobs on one thread.

Session 08 made it. Jobs run one at a time in the order they were submitted; each job
keeps its steps with counts and elapsed seconds and is saved atomically under
<workspace>/jobs on every state or step change. Session V08 (ARCH-16, D-4.2(c))
added the cancelled state, the cancel route and the supervised child of a run job:
its pid, process group, start time, argv token and scratch path are saved on the job.
At start the runner stops a stopped server's children by those records and sweeps
run scratch folders no live job owns; a cancelled or killed run's scratch is removed.
WP3 bounded the records (the oldest finished go past job_records_max), made a queued
or running job's pins (the generations it reads) a gc pin source, and made stop()
kill a run's group still running when its wait expires.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import os
import queue
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Annotated, Literal, NoReturn, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, PrivateAttr

from b2p_api import exposure, supervisor
from b2p_api.app import ApiError, Refusal, Settings, add_redaction
from b2p_api.store import write_json

JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
LOGGERS = ("b2p.runs", "b2p.pipeline")
TIMING = "%s: %.3f s"
STOPPED = "The server stopped while this job was running."
CRASHED = "Something went wrong on the server; the log has details."
UNREADABLE = "job record unreadable"
ENDED = "This job has already ended."
NOT_CANCELLABLE = (
    "Only a queued job, a running run, a running draft or a running clauses pre-bake "
    "can be cancelled."
)
# A running job of these kinds can be cancelled: a run kills its child; a clauses
# pre-bake (V25 WP3) also stops before its next level; a compile (live test
# 2026-11-30 BUG-14) stops before its next model request.
CANCELLABLE: frozenset[str] = frozenset({"run", "clauses", "compile"})
CANCEL_WAIT_S = 30.0  # after the group is killed, the worker ends the job well within
# stop(): once a run's group is dead the worker ends the job (done when the result
# line came) within milliseconds. estimate: 5 s, the same as KILL_GRACE_S; past it
# stop marks the job failed server_stopped itself.
STOP_FINISH_S = 5.0
# A run's scratch folder: .tmp-<64 hex run hash>-<job id> (V04, b2p.reuse).
_SCRATCH_RE = re.compile(r"\.tmp-[0-9a-f]{64}-([0-9a-f]{32})")

log = logging.getLogger("b2p_api.jobs")

Kind = Literal[
    "compile",
    "run",
    "refresh",
    "calibrate",
    "sweep",
    "sensitivity",
    "variant",
    "levers",
    "clauses",
]


class JobStep(BaseModel):
    """One step of a job: a name, a count where one exists and its elapsed seconds."""

    name: str
    count: int | None
    detail: str
    elapsed_s: float
    state: Literal["running", "done", "failed"]
    # BUG-14 (2026-11-30): when a running step started (perf_counter), never saved;
    # a read of the job fills elapsed_s from it, so the seconds tick while it runs.
    _started: float | None = PrivateAttr(default=None)


class JobProgress(BaseModel):
    """Live progress of a running job (BUG-14, 2026-11-30), held in memory only.

    stage: what the job does now ("reading", "tie-break", ...); unit: what done and
    total count ("pieces"); total None when not known yet; requests: model requests
    sent so far (every reader); on_stop: what stays if the user stops the job now."""

    stage: str
    unit: str
    done: int
    total: int | None
    requests: int = 0
    on_stop: str = ""


class JobProcess(BaseModel):
    """The supervised child of a run job (ARCH-16): pid, process group (the pid),
    start-time token, the --b2p-job=<id> argv token, the runs folder it writes into
    and the scratch folder its draft run.json recorded (None until the draft exists).
    """

    pid: int
    pgid: int
    start: str | None
    token: str
    out: str
    scratch: str | None = None


class JobCancelled(Exception):
    """Raised by a job's work when its job was cancelled."""


class Job(BaseModel):
    """A job record; position is filled only when read while queued, never saved."""

    id: str
    kind: Kind
    project_id: str | None
    state: Literal["queued", "running", "done", "failed", "cancelled"]
    position: int | None = None
    submitted_at: dt.datetime
    started_at: dt.datetime | None = None
    finished_at: dt.datetime | None = None
    steps: list[JobStep] = []
    result: dict[str, str] | None = None
    error: ApiError | None = None
    process: JobProcess | None = None
    # V08 (ARCH-16, V03 carry): the data generations (lock shas) this job reads: the
    # one data/current named at submit, plus those its run draft pins. b2p data gc
    # keeps them while the job is queued or running (retention._job_pins).
    pins: list[str] = []
    # BUG-14 (2026-11-30): live progress while running (see JobProgress) and True
    # from the moment a running job is asked to stop until it ends.
    progress: JobProgress | None = None
    stopping: bool = False


Work = Callable[["JobContext"], dict[str, str]]


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _no_job(job_id: str) -> Refusal:
    shown = job_id if JOB_ID_RE.fullmatch(job_id) else "that id"
    return Refusal(404, "no_job", f"There is no job {shown}.")


def _live(job: Job) -> Job:
    """A copy of job whose running steps show the seconds since they started."""
    out = job.model_copy(deep=True)
    now = time.perf_counter()
    for step, mine in zip(out.steps, job.steps, strict=True):
        if step.state == "running" and mine._started is not None:
            step.elapsed_s = round(now - mine._started, 3)
    return out


def _end_failed(job: Job, error: ApiError) -> None:
    job.state, job.finished_at, job.error = "failed", _now(), error
    for step in job.steps:
        if step.state == "running":
            step.state = "failed"


def _end_cancelled(job: Job) -> None:
    job.state, job.finished_at = "cancelled", _now()
    for step in job.steps:
        if step.state == "running":
            step.state = "failed"


def find_scratch(out: Path, job_id: str) -> str | None:
    """Return the scratch path the draft run.json of this job's run folder recorded:
    out/.tmp-<run hash>-<job id>/run.json names its own folder (V04). None when no
    such folder or draft exists yet, or the draft names another folder."""
    found = _own_draft(out, job_id)
    return None if found is None else found[0]


def _own_draft(out: Path, job_id: str) -> tuple[str, tuple[str, ...]] | None:
    """Return (scratch path, pinned lock shas) of this job's own run draft, as
    find_scratch reads it; None when there is none yet."""
    from b2p.public import DraftError, read_draft

    try:
        entries = list(os.scandir(out))
    except (FileNotFoundError, NotADirectoryError):
        return None
    for entry in entries:
        found = _SCRATCH_RE.fullmatch(entry.name)
        if found is None or found.group(1) != job_id:
            continue
        if not entry.is_dir(follow_symlinks=False):
            continue
        try:
            draft = read_draft(Path(entry.path))
        except DraftError:
            continue
        here = os.path.abspath(entry.path)
        if draft is not None and draft.scratch == here:
            return here, draft.pins
    return None


def _discard_scratch(out: str, scratch: str | None, job_id: str) -> None:
    """Remove a run's scratch: the recorded path, else the one this job's own draft
    names now (find_scratch). Never a prefix match, never rebuilt from a run hash."""
    path = scratch or find_scratch(Path(out), job_id)
    if path is None:
        return
    found = _SCRATCH_RE.fullmatch(os.path.basename(path))
    if found is None or found.group(1) != job_id:
        log.error("job %s: recorded scratch %s is not its own; left", job_id, path)
        return
    from b2p.public import discard_scratch

    try:
        discard_scratch(path, out)
    except (OSError, ValueError):
        log.exception("job %s: scratch %s not removed", job_id, path)


def _stop_left_child(job: Job) -> None:
    """Stop the child a stopped server left for this running job (ARCH-16 restore):
    killed only when its leader has the recorded start time or a group member
    carries the job's argv token, then its scratch is removed. A group that is not
    provably this job's (a reused pid) is never signalled; its scratch is left to
    the startup sweep, which checks the draft's owner itself."""
    process = job.process
    if process is None:
        return
    # WP2 checker BUG-1: the token is always rebuilt from the record's own job id. A
    # record whose stored token or group differs is suspect (forged or corrupt): its
    # token is never matched, so only the leader's start time can prove the group.
    token = f"{supervisor.JOB_FLAG}{job.id}"
    if process.token == "" and process.start and process.pgid == process.pid:
        # V25 BN FIX 4: a run that took the pre-imported standby child has no argv
        # token; its leader start time alone proves the group (valid, quiet path).
        log.info("job %s: standby run child, proved by start time only", job.id)
    elif process.token != token or process.pgid != process.pid:
        log.warning(
            "job %s: its record names token %r and group %d for pid %d; only the "
            "start time is trusted",
            job.id,
            process.token,
            process.pgid,
            process.pid,
        )
        token = ""  # group_has_token never matches an empty token
    if process.pgid != process.pid:
        return  # spawn makes every child its own group leader: never signal
    try:
        outcome = supervisor.stop_orphan(
            process.pid, process.pgid, process.start, token
        )
    except (OSError, ValueError):
        log.exception("job %s: its child's group could not be checked", job.id)
        return
    if outcome == "foreign":
        log.warning("job %s: pid %d is another process now; left", job.id, process.pid)
    elif outcome == "stuck":
        log.error("job %s: group %d outlived SIGKILL", job.id, process.pgid)
    else:
        _discard_scratch(process.out, process.scratch, job.id)


class JobRunner:
    """One worker thread taking jobs FIFO; positions come from the queued id list."""

    def __init__(self, settings: Settings) -> None:
        self.dir = settings.workspace / "jobs"
        self.keep = settings.job_records_max  # finished records kept (bounded)
        # WP2b (ARCH-24 (e)): a logged-in user holds at most this many queued or
        # running jobs (estimate, JOBS_PER_USER). _owner maps a job id to its user,
        # memory only: a restart ends every queued or running job, so none carry over.
        # Every job kind counts, including the global layer refresh (kind "refresh",
        # no project): it counts against the user who submitted it.
        self.per_user = settings.jobs_per_user
        self._owner: dict[str, str] = {}
        self._lock = threading.Lock()
        # Held from snapshot to disk, so an older snapshot never overwrites a newer one.
        self._save_lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._queued: list[str] = []
        self._running: str | None = None
        # Notified when a running job ends (cancel waits on it).
        self._ended = threading.Condition(self._lock)
        self._cancel: set[str] = set()  # running jobs asked to cancel
        self._stopped: set[str] = set()  # running jobs whose child stop() killed
        self._children: dict[str, supervisor.Child] = {}  # live supervised children
        # Jobs whose last save failed (a full disk); saved again before the next job.
        self._unsaved: set[str] = set()
        self._queue: queue.Queue[tuple[str, Work] | None] = queue.Queue()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def _path(self, job_id: str) -> Path:
        return self.dir / f"{job_id}.json"

    def _save(self, snapshot: Job) -> None:
        write_json(self._path(snapshot.id), snapshot)

    def _write(self, snapshot: Job) -> None:
        """Save a snapshot; the caller holds the save lock.

        A failed save (a full disk) is logged and never raised: the record in memory
        stays the truth, the worker keeps running and the save is tried again later.
        """
        try:
            self._save(snapshot)
        except Exception:
            log.exception("job %s: record not saved; kept in memory", snapshot.id)
            self._unsaved.add(snapshot.id)
        else:
            self._unsaved.discard(snapshot.id)

    def _change(self, job_id: str, change: Callable[[Job], None]) -> None:
        """Apply change to the job under the lock, then save a copy outside it."""
        with self._save_lock:
            with self._lock:
                job = self._jobs[job_id]
                change(job)
                snapshot = job.model_copy(deep=True)
            self._write(snapshot)

    def _save_again(self) -> None:
        """Try again to save the records whose last save failed."""
        with self._save_lock:
            for job_id in sorted(self._unsaved):
                with self._lock:
                    snapshot = self._jobs[job_id].model_copy(deep=True)
                self._write(snapshot)

    def _restore(self) -> list[Job]:
        restored: list[Job] = []
        for entry in os.scandir(self.dir):
            path = Path(entry.path)
            if path.suffix != ".json" or not JOB_ID_RE.fullmatch(path.stem):
                continue
            if path.stem in self._jobs:
                continue
            try:
                job = Job.model_validate_json(path.read_bytes())
                if job.id != path.stem:
                    raise ValueError("id differs from the file name")
            except (ValueError, OSError):
                log.warning("%s: %s", UNREADABLE, path.name)
                aside = path.with_suffix(".unreadable")
                with contextlib.suppress(OSError):
                    os.replace(path, aside)  # io-lint: allow jobs-quarantine
                continue
            job.position = None
            if job.state in ("queued", "running"):
                if job.state == "running" and job.process is not None:
                    _stop_left_child(job)  # ARCH-16: only then is it marked failed
                _end_failed(job, ApiError(code="server_stopped", reason=STOPPED))
                self._save(job)
            restored.append(job)
        restored.sort(key=lambda j: (j.submitted_at, j.id))
        doomed = self._doomed(restored)
        for job in doomed:
            self._unlink(job.id)
        gone = {j.id for j in doomed}
        return [j for j in restored if j.id not in gone]

    def _doomed(self, jobs: Sequence[Job]) -> list[Job]:
        """Return the oldest finished jobs past self.keep; never a queued or running
        one (which order by end time, then id)."""
        ended = [j for j in jobs if j.state in ("done", "failed", "cancelled")]
        if len(ended) <= self.keep:
            return []
        ended.sort(key=lambda j: (j.finished_at or j.submitted_at, j.id))
        return ended[: len(ended) - self.keep]

    def _unlink(self, job_id: str) -> None:
        try:
            self._path(job_id).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            log.exception("job %s: old record not removed", job_id)

    def _prune(self) -> None:
        """Drop the oldest finished records past self.keep from memory and disk."""
        with self._save_lock:
            with self._lock:
                ended = sum(
                    j.state in ("done", "failed", "cancelled")
                    for j in self._jobs.values()
                )
                if ended <= self.keep:
                    return
                doomed = [j.id for j in self._doomed(list(self._jobs.values()))]
                for job_id in doomed:
                    del self._jobs[job_id]
                    self._unsaved.discard(job_id)
                    # A pruned job is ended; left here, _reserve would read its
                    # missing record as a job still being saved (lead checker).
                    self._owner.pop(job_id, None)
            for job_id in doomed:
                self._unlink(job_id)

    def sweep_scratch(self) -> list[str]:
        """Remove the run scratch folders (.tmp-*) under every project's runs folder
        that no live job owns (ARCH-16): a folder whose draft names it and whose owner
        process on this host is gone goes at once; the exact paths running jobs
        record are kept; a folder without a readable draft follows retention's TTL
        rule (SWEEP_TTL by its age). Return the removed folder names."""
        with self._lock:
            owned = [
                j.process.scratch
                for j in self._jobs.values()
                if j.state == "running" and j.process and j.process.scratch
            ]
        root = self.dir.parent / "projects"
        removed: list[str] = []
        try:
            projects = [e for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
        except FileNotFoundError:
            return removed
        for project in projects:
            out = Path(project.path) / "runs"
            try:
                names = [e.name for e in os.scandir(out)]
            except (FileNotFoundError, NotADirectoryError):
                continue
            if not any(n.startswith(".tmp-") for n in names):
                continue  # the common case loads no engine module
            from b2p.public import sweep_runs

            try:
                report = sweep_runs(out, dead_now=True, owned=owned)
            except OSError:
                log.exception("runs folder %s: scratch sweep failed", out)
                continue
            removed += report.removed
        if removed:
            log.info("swept %d unowned run scratch folders", len(removed))
        return removed

    def drop_scratch(self, job_id: str) -> None:
        """Remove the scratch folder of this job's run once its process group is
        empty (SIGKILL skips the run's own finally): exactly the path the job
        recorded, or the one its own draft names now; one already gone is fine."""
        with self._lock:
            job = self._jobs.get(job_id)
            process = None if job is None else job.process
            if process is None:
                return
            out, scratch = process.out, process.scratch
        _discard_scratch(out, scratch, job_id)

    def start(self) -> None:
        """Stop the children a stopped server left, mark its queued or running jobs
        failed, sweep unowned run scratch folders, then start the worker."""
        if self._thread is not None and self._thread.is_alive():
            # Two live workers would run two jobs at once.
            raise RuntimeError("The job worker is still finishing a job; try again.")
        self.dir.mkdir(parents=True, exist_ok=True)
        restored = self._restore()
        with self._lock:
            self._jobs = {j.id: j for j in restored} | self._jobs
        self.sweep_scratch()
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._loop, name="b2p-job-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout_s: float = 10.0, grace_s: float | None = None) -> None:
        """Let the running job finish (up to timeout_s); queued jobs end failed. A run
        still running then has its child's whole group killed (SIGTERM, SIGKILL after
        grace_s) and its scratch removed (WP2 L2); it ends failed server_stopped, or
        done with its result when the child already sent its result line (review
        round 1 BUG-1: that run folder is published)."""
        self._stopping.set()
        self._queue.put(None)
        if self._thread is not None:
            self._thread.join(timeout_s)
        if self._thread is not None and self._thread.is_alive():
            self._stop_running(grace_s)
        with self._lock:
            left, self._queued = self._queued, []
        for job_id in left:
            self._change(
                job_id,
                lambda j: _end_failed(
                    j, ApiError(code="server_stopped", reason=STOPPED)
                ),
            )
        self._save_again()

    def _stop_running(self, grace_s: float | None) -> None:
        """End the running job's supervised child: the group dies, then the worker
        decides the end (done when the result line came, else failed server_stopped,
        as for a cancel) and saves it; past STOP_FINISH_S this marks it failed."""
        with self._lock:
            job_id = self._running
            child = None if job_id is None else self._children.get(job_id)
            if job_id is not None and child is not None:
                self._stopped.add(job_id)
        if job_id is None or child is None:
            return
        self.note_scratch(job_id)
        grace = supervisor.KILL_GRACE_S if grace_s is None else grace_s
        if supervisor.stop_child(child, grace):
            self.drop_scratch(job_id)
        if self._thread is not None:
            self._thread.join(STOP_FINISH_S)

        def change(job: Job) -> None:
            if job.state == "running":
                _end_failed(job, ApiError(code="server_stopped", reason=STOPPED))

        with contextlib.suppress(KeyError):
            self._change(job_id, change)  # the worker is stuck: stop ends it

    def submit(
        self,
        kind: Kind,
        project_id: str | None,
        work: Work,
        pins: Sequence[str] = (),
    ) -> Job:
        """Queue work as a new job and return it with its position; pins are the data
        generations it will read (gc keeps them while it is queued or running). With
        login on, a user already holding per_user queued or running jobs is refused
        429 job_quota before anything is saved or queued."""
        user = exposure.CURRENT_USER.get()
        job = Job(
            id=secrets.token_hex(16),
            kind=kind,
            project_id=project_id,
            state="queued",
            submitted_at=_now(),
            pins=list(pins),
        )
        if user is not None:
            self._reserve(user, job.id)
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            self._save(job)
        except BaseException:
            with self._lock:
                self._owner.pop(job.id, None)
            raise
        with self._lock:
            # One lock for append and put keeps list order equal to run order.
            self._jobs[job.id] = job
            self._queued.append(job.id)
            self._queue.put((job.id, work))
            return self._read(job)

    def _reserve(self, user: str, job_id: str) -> None:
        """Hold one of user's quota slots for job_id, or refuse 429 job_quota. A slot
        is live while its job is being saved (not yet in _jobs), queued or running;
        ended jobs' entries are dropped here, so the map stays as small as the live
        jobs."""
        with self._lock:
            live = 0
            for held, owner in list(self._owner.items()):
                job = self._jobs.get(held)
                if job is not None and job.state not in ("queued", "running"):
                    del self._owner[held]
                elif owner == user:
                    live += 1
            if live >= self.per_user:
                raise Refusal(
                    429,
                    "job_quota",
                    f"You already have {live} job(s) queued or running; wait for one"
                    " to end or cancel it, then try again.",
                )
            self._owner[job_id] = user

    def _read(self, job: Job) -> Job:
        """Copy a job and fill its position and the live seconds of a running step;
        the caller holds the lock."""
        out = _live(job)
        if job.state == "queued" and job.id in self._queued:
            ahead = self._queued.index(job.id)
            out.position = ahead + 1 + (1 if self._running is not None else 0)
        return out

    def get(self, job_id: str) -> Job:
        """Return one job with its position; 404 no_job for a bad or unknown id."""
        if not JOB_ID_RE.fullmatch(job_id):
            raise _no_job(job_id)
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise _no_job(job_id)
            return self._read(job)

    def list(self, project_id: str | None = None) -> list[Job]:
        """Return every job (of one project when given), oldest first."""
        with self._lock:
            index = {job_id: n for n, job_id in enumerate(self._queued)}
            busy = 1 if self._running is not None else 0
            out = []
            for job in self._jobs.values():
                if project_id is not None and job.project_id != project_id:
                    continue
                copy = _live(job)
                if job.state == "queued" and job.id in index:
                    copy.position = index[job.id] + 1 + busy
                out.append(copy)
            return out

    def cancel(self, job_id: str, grace_s: float | None = None) -> Job:
        """Cancel a job: a queued one ends cancelled and never runs; a running run
        has its child's whole process group killed (SIGTERM, then SIGKILL after
        grace_s, default supervisor.KILL_GRACE_S), its scratch folder removed, and
        ends cancelled. Refuse 409 for an ended job or a running job of another
        kind, 404 for an unknown one.

        A run whose child already sent its result line has published its run folder:
        it ends done with that result, and this answers 200 with the done record (a
        cancel that arrives after the job ended answers 409 job_ended)."""
        self.get(job_id)  # 404 no_job
        child: supervisor.Child | None = None
        # A job pruned since get() (an old finished one) answers as get() now would.

        def change(job: Job) -> None:
            nonlocal child
            if job.state == "queued":
                if job.id in self._queued:
                    self._queued.remove(job.id)
                _end_cancelled(job)
                return
            if job.state != "running":
                raise Refusal(409, "job_ended", ENDED)
            if job.kind not in CANCELLABLE:
                raise Refusal(409, "not_cancellable", NOT_CANCELLABLE)
            self._cancel.add(job.id)
            job.stopping = True
            child = self._children.get(job.id)

        try:
            self._change(job_id, change)
        except KeyError:
            raise _no_job(job_id) from None
        if child is not None:
            self.note_scratch(job_id)  # recorded before the group is killed
            grace = supervisor.KILL_GRACE_S if grace_s is None else grace_s
            if supervisor.stop_child(child, grace):
                self.drop_scratch(job_id)
        with self._ended:

            def ended() -> bool:
                job = self._jobs.get(job_id)
                return job is None or job.state != "running"

            self._ended.wait_for(ended, CANCEL_WAIT_S)
            job = self._jobs.get(job_id)
            if job is None:
                raise _no_job(job_id)
            answer = self._read(job)
        self._prune()  # a cancelled queued job ended without the worker
        return answer

    def note_scratch(self, job_id: str) -> None:
        """Record the scratch path the run's draft names, once it exists, and add the
        generations the draft pins to the job's pins."""
        with self._lock:
            job = self._jobs.get(job_id)
            process = None if job is None else job.process
            if process is None or process.scratch is not None:
                return
            out = Path(process.out)
        found = _own_draft(out, job_id)
        if found is None:
            return
        scratch, shas = found

        def change(job: Job) -> None:
            if job.process is not None and job.process.scratch is None:
                job.process.scratch = scratch
                job.pins += [sha for sha in shas if sha not in job.pins]

        with contextlib.suppress(KeyError):  # pruned meanwhile: nothing to record
            self._change(job_id, change)

    def _loop(self) -> None:
        while True:
            item = self._queue.get()
            if self._stopping.is_set():
                return
            if item is None:  # a sentinel left by an earlier stop is skipped
                continue
            try:
                self._save_again()
                self._run(*item)
            except Exception:  # the one worker must outlive any single job
                log.exception("job worker: job %s could not be handled", item[0])

    def _run(self, job_id: str, work: Work) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job.state != "queued" or job_id not in self._queued:
                return  # stop() already ended it
            self._queued.remove(job_id)
            self._running = job_id
            job.state, job.started_at = "running", _now()
        error: ApiError | None = ApiError(code="internal", reason=CRASHED)
        result: dict[str, str] = {}
        cancelled = False
        try:
            self._change(job_id, lambda _: None)
            result = dict(work(JobContext(self, job_id)))
            error = None
        except JobCancelled:
            cancelled = True
        except Refusal as refusal:
            error = refusal.error
        except Exception:
            log.exception("job %s crashed", job_id)
        finally:

            def finish(job: Job) -> None:
                nonlocal cancelled, error
                self._running = None
                job.stopping = False
                if job.state != "running":
                    return  # stop() gave up waiting and ended it server_stopped
                # A cancel or stop that lost the race with a finished run keeps it
                # done: the result line came, so its run folder is published.
                cancelled = error is not None and job_id in self._cancel or cancelled
                if error is not None and not cancelled and job_id in self._stopped:
                    error = ApiError(code="server_stopped", reason=STOPPED)
                self._cancel.discard(job_id)
                self._stopped.discard(job_id)
                self._children.pop(job_id, None)
                if error is None and not cancelled:
                    job.state, job.finished_at, job.result = "done", _now(), result
                elif cancelled:
                    _end_cancelled(job)
                else:
                    _end_failed(job, error or ApiError(code="internal", reason=CRASHED))

            try:
                self._change(job_id, finish)
            finally:
                with self._lock:
                    self._running = None
                    self._cancel.discard(job_id)
                    self._stopped.discard(job_id)
                    self._children.pop(job_id, None)
                    self._ended.notify_all()
            self._prune()


class JobContext:
    """What a job's work gets: steps, progress updates and a way to refuse."""

    def __init__(self, runner: JobRunner, job_id: str) -> None:
        self._runner = runner
        self.job_id = job_id

    @contextlib.contextmanager
    def step(
        self, name: str, count: int | None = None, detail: str = ""
    ) -> Iterator[None]:
        """Record a step around the block; it ends failed when the block raises."""
        new = JobStep(
            name=name, count=count, detail=detail, elapsed_s=0.0, state="running"
        )
        start = time.perf_counter()
        new._started = start
        self._runner._change(self.job_id, lambda j: j.steps.append(new))
        state: Literal["done", "failed"] = "failed"
        try:
            yield
            state = "done"
        finally:
            elapsed = round(time.perf_counter() - start, 6)

            def end(_: Job) -> None:
                new.elapsed_s, new.state = elapsed, state
                new._started = None

            self._runner._change(self.job_id, end)

    def queue(self, kind: Kind, work: Work, pins: Sequence[str] = ()) -> Job:
        """Queue a follow-on job of this job's project (V21 3b: a 2.x run queues its
        beta sweep); it runs after the jobs already queued. It is called from the
        worker thread, which carries no exposure.CURRENT_USER (threads do not inherit
        context variables), so the follow-on job holds no per-user quota slot: the
        user's own run already held one (test_job_quota.py pins this)."""
        with self._runner._lock:
            project_id = self._runner._jobs[self.job_id].project_id
        return self._runner.submit(kind, project_id, work, pins)

    @property
    def cancelled(self) -> bool:
        """True once this job was asked to cancel."""
        with self._runner._lock:
            return self.job_id in self._runner._cancel

    def attach(self, child: supervisor.Child, out: Path) -> None:
        """Record the job's supervised child on the job (saved) so cancel can kill
        its group; a cancel that came before the child started kills it now."""
        record = JobProcess(
            pid=child.pid,
            pgid=child.pgid,
            start=child.start,
            token=child.token or "",
            out=str(out),
        )
        runner = self._runner

        def change(job: Job) -> None:
            job.process = record
            runner._children[self.job_id] = child

        # Saved before the child can do work: the run child first reads its
        # arguments from stdin, which simulate writes only after this returns. A
        # server that dies before the save closes that pipe and the child ends.
        runner._change(self.job_id, change)
        if self.cancelled:
            supervisor.stop_child(child)

    def note_scratch(self) -> None:
        """Record the run's scratch path once its draft exists (cheap when known)."""
        self._runner.note_scratch(self.job_id)

    def drop_scratch(self) -> None:
        """Remove the run's scratch folder; call only once its group is empty."""
        self._runner.drop_scratch(self.job_id)

    def update(self, count: int | None = None, detail: str | None = None) -> None:
        """Change the count or detail of the running step and save the record."""

        def change(job: Job) -> None:
            running = [s for s in job.steps if s.state == "running"]
            if not running:
                return
            if count is not None:
                running[-1].count = count
            if detail is not None:
                running[-1].detail = detail

        self._runner._change(self.job_id, change)

    def progress(
        self,
        *,
        stage: str,
        unit: str,
        done: int,
        total: int | None,
        on_stop: str | None = None,
    ) -> None:
        """Set the job's live progress in memory (BUG-14): no save, so a call per
        piece costs a lock and a few assignments. The request count and on_stop
        text carry over unless given."""
        runner = self._runner
        with runner._lock:
            job = runner._jobs.get(self.job_id)
            if job is None:
                return
            old = job.progress
            job.progress = JobProgress(
                stage=stage,
                unit=unit,
                done=done,
                total=total,
                requests=0 if old is None else old.requests,
                on_stop=(old.on_stop if old is not None else "")
                if on_stop is None
                else on_stop,
            )

    def count_request(self) -> int:
        """Count one model request on the job's live progress (in memory) and
        return the count so far."""
        runner = self._runner
        with runner._lock:
            job = runner._jobs.get(self.job_id)
            if job is None:
                return 0
            if job.progress is None:
                job.progress = JobProgress(
                    stage="starting", unit="", done=0, total=None
                )
            job.progress.requests += 1
            return job.progress.requests

    def add_step(self, name: str, elapsed_s: float) -> None:
        """Record a finished step measured elsewhere (an engine timing line)."""
        new = JobStep(
            name=name, count=None, detail="", elapsed_s=elapsed_s, state="done"
        )
        self._runner._change(self.job_id, lambda j: j.steps.append(new))

    def set_steps(self, steps: Sequence[JobStep]) -> None:
        """Replace the job's steps with ones measured elsewhere (a compile log)."""
        copies = [step.model_copy() for step in steps]

        def change(job: Job) -> None:
            job.steps = copies

        self._runner._change(self.job_id, change)

    def fail(self, code: str, reason: str, items: Sequence[str] = ()) -> NoReturn:
        """End the job failed with this ApiError."""
        raise Refusal(409, code, reason, items)


class _TimingHandler(logging.Handler):
    """Turns engine timing lines logged on one thread into finished job steps."""

    def __init__(self, job: JobContext, thread_id: int) -> None:
        super().__init__(logging.INFO)
        self.job = job
        self.thread_id = thread_id
        add_redaction(self)

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread != self.thread_id or record.msg != TIMING:
            return
        args = record.args
        if not isinstance(args, tuple) or len(args) != 2:
            return
        try:
            self.job.add_step(str(args[0]), round(float(cast(float, args[1])), 6))
        except Exception:
            self.handleError(record)


@contextlib.contextmanager
def log_capture(job: JobContext, loggers: Sequence[str]) -> Iterator[None]:
    """While the block runs, engine timing lines on loggers from this thread are steps.

    Each logger is set to INFO (they otherwise inherit WARNING from the root and drop
    the lines) and gets its old level and handler list back on exit.
    """
    handler = _TimingHandler(job, threading.get_ident())
    saved = [(logging.getLogger(n), logging.getLogger(n).level) for n in loggers]
    for logger, _ in saved:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    try:
        yield
    finally:
        for logger, level in saved:
            logger.removeHandler(handler)
            logger.setLevel(level)


def get_runner(request: Request) -> JobRunner:
    """FastAPI dependency: the app's one job runner."""
    return cast(JobRunner, request.app.state.runner)


router = APIRouter(responses={404: {"model": ApiError}, 422: {"model": ApiError}})
RunnerDep = Annotated[JobRunner, Depends(get_runner)]


@router.get("/jobs/{job_id}")
def read_job(job_id: str, runner: RunnerDep) -> Job:
    """Return one job record."""
    return runner.get(job_id)


@router.post("/jobs/{job_id}/cancel", responses={409: {"model": ApiError}})
def cancel_job(job_id: str, runner: RunnerDep) -> Job:
    """Cancel a queued job, or a running run (its whole process group is killed)."""
    return runner.cancel(job_id)


@router.get("/jobs")
def list_jobs(runner: RunnerDep, project_id: str | None = None) -> list[Job]:
    """Return every job, or the jobs of one project."""
    return runner.list(project_id)
