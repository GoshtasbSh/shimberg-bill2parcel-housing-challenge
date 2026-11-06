"""This file runs long work (compile, run, refresh, calibrate) as jobs on one thread.

Session 08 made it. Jobs run one at a time in the order they were submitted; each job
keeps its steps with counts and elapsed seconds and is saved atomically under
<workspace>/jobs on every state or step change.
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
from pydantic import BaseModel

from b2p_api.app import ApiError, Refusal, Settings, add_redaction
from b2p_api.store import write_json

JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
LOGGERS = ("b2p.runs", "b2p.pipeline")
TIMING = "%s: %.3f s"
STOPPED = "The server stopped while this job was running."
CRASHED = "Something went wrong on the server; the log has details."
UNREADABLE = "job record unreadable"

log = logging.getLogger("b2p_api.jobs")

Kind = Literal["compile", "run", "refresh", "calibrate"]


class JobStep(BaseModel):
    """One step of a job: a name, a count where one exists and its elapsed seconds."""

    name: str
    count: int | None
    detail: str
    elapsed_s: float
    state: Literal["running", "done", "failed"]


class Job(BaseModel):
    """A job record; position is filled only when read while queued, never saved."""

    id: str
    kind: Kind
    project_id: str | None
    state: Literal["queued", "running", "done", "failed"]
    position: int | None = None
    submitted_at: dt.datetime
    started_at: dt.datetime | None = None
    finished_at: dt.datetime | None = None
    steps: list[JobStep] = []
    result: dict[str, str] | None = None
    error: ApiError | None = None


Work = Callable[["JobContext"], dict[str, str]]


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _no_job(job_id: str) -> Refusal:
    shown = job_id if JOB_ID_RE.match(job_id) else "that id"
    return Refusal(404, "no_job", f"There is no job {shown}.")


def _end_failed(job: Job, error: ApiError) -> None:
    job.state, job.finished_at, job.error = "failed", _now(), error
    for step in job.steps:
        if step.state == "running":
            step.state = "failed"


class JobRunner:
    """One worker thread taking jobs FIFO; positions come from the queued id list."""

    def __init__(self, settings: Settings) -> None:
        self.dir = settings.workspace / "jobs"
        self._lock = threading.Lock()
        # Held from snapshot to disk, so an older snapshot never overwrites a newer one.
        self._save_lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._queued: list[str] = []
        self._running: str | None = None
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
            if path.suffix != ".json" or not JOB_ID_RE.match(path.stem):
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
                _end_failed(job, ApiError(code="server_stopped", reason=STOPPED))
                self._save(job)
            restored.append(job)
        return sorted(restored, key=lambda j: (j.submitted_at, j.id))

    def start(self) -> None:
        """Mark jobs a stopped server left queued or running as failed, then start."""
        if self._thread is not None and self._thread.is_alive():
            # Two live workers would run two jobs at once.
            raise RuntimeError("The job worker is still finishing a job; try again.")
        self.dir.mkdir(parents=True, exist_ok=True)
        restored = self._restore()
        with self._lock:
            self._jobs = {j.id: j for j in restored} | self._jobs
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._loop, name="b2p-job-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout_s: float = 10.0) -> None:
        """Let the running job finish (up to timeout_s); queued jobs end failed."""
        self._stopping.set()
        self._queue.put(None)
        if self._thread is not None:
            self._thread.join(timeout_s)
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

    def submit(self, kind: Kind, project_id: str | None, work: Work) -> Job:
        """Queue work as a new job and return it with its position."""
        job = Job(
            id=secrets.token_hex(16),
            kind=kind,
            project_id=project_id,
            state="queued",
            submitted_at=_now(),
        )
        self.dir.mkdir(parents=True, exist_ok=True)
        self._save(job)
        with self._lock:
            # One lock for append and put keeps list order equal to run order.
            self._jobs[job.id] = job
            self._queued.append(job.id)
            self._queue.put((job.id, work))
            return self._read(job)

    def _read(self, job: Job) -> Job:
        """Copy a job and fill its position; the caller holds the lock."""
        out = job.model_copy(deep=True)
        if job.state == "queued" and job.id in self._queued:
            ahead = self._queued.index(job.id)
            out.position = ahead + 1 + (1 if self._running is not None else 0)
        return out

    def get(self, job_id: str) -> Job:
        """Return one job with its position; 404 no_job for a bad or unknown id."""
        if not JOB_ID_RE.match(job_id):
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
                copy = job.model_copy(deep=True)
                if job.state == "queued" and job.id in index:
                    copy.position = index[job.id] + 1 + busy
                out.append(copy)
            return out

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
        try:
            self._change(job_id, lambda _: None)
            result = dict(work(JobContext(self, job_id)))
            error = None
        except Refusal as refusal:
            error = refusal.error
        except Exception:
            log.exception("job %s crashed", job_id)
        finally:

            def finish(job: Job) -> None:
                self._running = None
                if error is None:
                    job.state, job.finished_at, job.result = "done", _now(), result
                else:
                    _end_failed(job, error)

            try:
                self._change(job_id, finish)
            finally:
                with self._lock:
                    self._running = None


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
        self._runner._change(self.job_id, lambda j: j.steps.append(new))
        start = time.perf_counter()
        state: Literal["done", "failed"] = "failed"
        try:
            yield
            state = "done"
        finally:
            elapsed = round(time.perf_counter() - start, 6)

            def end(_: Job) -> None:
                new.elapsed_s, new.state = elapsed, state

            self._runner._change(self.job_id, end)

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


@router.get("/jobs")
def list_jobs(runner: RunnerDep, project_id: str | None = None) -> list[Job]:
    """Return every job, or the jobs of one project."""
    return runner.list(project_id)
