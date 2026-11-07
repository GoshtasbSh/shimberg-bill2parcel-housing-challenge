"""This script times the API while a run job works, and the cold start of one child.

It seeds the synthetic sample into a temp folder, starts a run job with many draws and
times 200 GET /api/jobs/<id> reads while runs are busy (p50, p95) and the mean
wall time of one run job (submit to done, 8 queued runs), then times 20
spawns of a trivial Python child (median). Session V08 made it (ARCH-16 benchmark);
run it by hand with `uv run python -m bench.api_jobs`, it is not part of the test run.
`uv run python -m bench.api_jobs cancel` times the WP2 paths only: cancel latency
(cancel call to empty group and scratch gone, median of 10) and runner start (restore
and scratch sweep) with 100 job records, against the WP1 restore that killed nothing.
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

READS = 200
SPAWNS = 20
RUNS = 8


def _settings(root: Path) -> object:
    from b2p_api.app import RECORDINGS, SAMPLE_LABEL, SUMMARY_RECORDINGS, Settings

    return Settings(
        workspace=root,
        sample=True,
        data_dir=root / "data",
        layers_dir=root / "layers",
        assumptions=root / "data" / "test-inputs" / "illustrative.yaml",
        origins=("http://localhost:5173",),
        env_file=root / "no-such.env",
        counties=(11,),
        label=SAMPLE_LABEL,
        statute_cache=root / "data" / "statutes",
        recordings_dir=RECORDINGS,
        summary_recordings_dir=SUMMARY_RECORDINGS,
    )


def _pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def read_p95(draws: int) -> dict[str, float]:
    """Seed a temp sample, start a run of draws, time GET /api/jobs/<id> while busy."""
    from b2p_api.app import create_app, seed_sample
    from fastapi.testclient import TestClient

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        s = _settings(root)
        seed_sample(s, sample_root=root)  # type: ignore[arg-type]
        marker = json.loads((root / "state" / "seeded.json").read_text("utf-8"))
        pid = marker["project_id"]
        app = create_app(s)  # type: ignore[arg-type]
        headers = {"X-B2P-Client": "app"}
        with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
            # RUNS back-to-back runs keep the one worker busy; the last one is read,
            # so every timed read (state queued or running) overlaps a working run.
            began = time.perf_counter()
            for seed in range(100, 100 + RUNS):
                body = {"draws": draws, "seed": seed}
                job = client.post(f"/api/projects/{pid}/runs", json=body).json()
            times: list[float] = []
            state = "queued"
            while len(times) < READS and state in ("queued", "running"):
                start = time.perf_counter()
                state = client.get(f"/api/jobs/{job['id']}").json()["state"]
                if state in ("queued", "running"):  # reads that overlap a run
                    times.append(time.perf_counter() - start)
            while state in ("queued", "running"):
                time.sleep(0.05)
                state = client.get(f"/api/jobs/{job['id']}").json()["state"]
            wall = time.perf_counter() - began
            if state != "done" or len(times) < READS // 2:
                raise SystemExit(f"run ended {state} after {len(times)} timed reads")
    return {
        "p50_ms": round(_pct(times, 0.5) * 1000, 3),
        "p95_ms": round(_pct(times, 0.95) * 1000, 3),
        "reads_while_running": len(times),
        "run_mean_s": round(wall / RUNS, 4),
    }


def spawn_cold() -> dict[str, float]:
    """Median of SPAWNS starts of `python -I -c pass` to exit, with the current path."""
    argv = [sys.executable, "-I", "-c", "pass"]
    times: list[float] = []
    try:
        from b2p_api import supervisor
    except ImportError:
        supervisor = None  # type: ignore[assignment]
    for _ in range(SPAWNS):
        start = time.perf_counter()
        if supervisor is None:
            subprocess.run(argv, check=True, capture_output=True, close_fds=False)  # noqa: S603
        else:
            supervisor.run_capture(argv[1:], env=supervisor.child_env(), timeout_s=30)
        times.append(time.perf_counter() - start)
    return {
        "median_ms": round(statistics.median(times) * 1000, 3),
        "path": 0.0 if supervisor is None else 1.0,
    }


CANCELS = 10
RECORDS = 100
STARTS = 5
_HASH = "b" * 64
# A run-like child: scratch with a draft naming it, then sleep (no finally block, so
# the supervisor alone removes the scratch).
_CHILD = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from b2p.retention import write_draft\n"
    "job = sys.argv[-1].split('=', 1)[1]\n"
    f"scratch = Path(sys.argv[1]) / ('.tmp-{_HASH}-' + job)\n"
    "scratch.mkdir(parents=True)\n"
    f"write_draft(scratch, None, run_id={_HASH!r})\n"
    "print('ready', flush=True)\n"
    "time.sleep(120)\n"
)


def cancel_latency() -> dict[str, float]:
    """Median seconds from runner.cancel to an empty group and no scratch."""
    from b2p_api import supervisor
    from b2p_api.jobs import JobCancelled, JobContext, JobRunner

    times: list[float] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        out = root / "projects" / "p-abc123" / "runs"
        out.mkdir(parents=True)
        runner = JobRunner(_settings(root))  # type: ignore[arg-type]
        runner.start()

        def work(ctx: JobContext) -> dict[str, str]:
            child = supervisor.spawn(
                ["-I", "-c", supervisor.child_code(_CHILD), str(out)],
                env=supervisor.child_env(),
                stdin=True,
                job=ctx.job_id,
            )
            ctx.attach(child, out)
            supervisor.communicate(child, b"", on_line=lambda _: ctx.note_scratch())
            raise JobCancelled

        try:
            for _ in range(CANCELS):
                job = runner.submit("run", "p-abc123", work)
                while True:
                    proc = runner.get(job.id).process
                    if proc is not None and proc.scratch is not None:
                        break
                    time.sleep(0.002)
                start = time.perf_counter()
                runner.cancel(job.id)
                while supervisor.group_alive(proc.pgid) or os.path.lexists(
                    proc.scratch
                ):
                    time.sleep(0.0005)
                times.append(time.perf_counter() - start)
        finally:
            runner.stop()
    return {"median_ms": round(statistics.median(times) * 1000, 3), "n": CANCELS}


def _write_records(jobs: Path) -> None:
    """RECORDS job records: 90 done, 10 left running by a dead child (no group)."""
    import datetime as dt

    from b2p_api.jobs import Job, JobProcess

    dead = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", "import os; print(os.getpid())"],
        check=True,
        capture_output=True,
        close_fds=False,
    )
    pid = int(dead.stdout)
    jobs.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.UTC)
    for n in range(RECORDS):
        job_id = f"{n:032x}"
        running = n % 10 == 0
        job = Job(
            id=job_id,
            kind="run",
            project_id="p-abc123",
            state="running" if running else "done",
            submitted_at=now,
            result=None if running else {"run_id": _HASH},
            process=JobProcess(
                pid=pid,
                pgid=pid,
                start="darwin:1.000000",
                token=f"--b2p-job={job_id}",
                out=str(jobs.parent / "projects" / "p-abc123" / "runs"),
            ),
        )
        (jobs / f"{job_id}.json").write_text(job.model_dump_json(), "utf-8")


def restore_time() -> dict[str, float]:
    """Median runner start (restore and sweep) over 100 records, now and as WP1 had
    it (restore marked records failed and killed nothing, no sweep)."""
    from b2p_api import jobs as jobs_module

    result: dict[str, float] = {}
    real_stop, real_sweep = (
        jobs_module._stop_left_child,
        jobs_module.JobRunner.sweep_scratch,
    )
    for label, wp1 in (("wp2_median_ms", False), ("wp1_median_ms", True)):
        if wp1:
            jobs_module._stop_left_child = lambda job: None
            jobs_module.JobRunner.sweep_scratch = lambda self: []  # type: ignore[method-assign]
        times: list[float] = []
        try:
            for _ in range(STARTS):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp).resolve()
                    _write_records(root / "jobs")
                    stale = root / "projects" / "p-abc123" / "runs"
                    stale.mkdir(parents=True)
                    runner = jobs_module.JobRunner(_settings(root))  # type: ignore[arg-type]
                    start = time.perf_counter()
                    runner.start()
                    times.append(time.perf_counter() - start)
                    runner.stop()
        finally:
            jobs_module._stop_left_child = real_stop
            jobs_module.JobRunner.sweep_scratch = real_sweep  # type: ignore[method-assign]
        result[label] = round(statistics.median(times) * 1000, 3)
    result["records"] = RECORDS
    return result


def main() -> None:
    if sys.argv[1:] == ["cancel"]:
        out_wp2 = {
            "label": "synthetic",
            "load": os.getloadavg()[0],
            "cancel": cancel_latency(),
            "restore": restore_time(),
        }
        print(json.dumps(out_wp2, indent=2))
        return
    draws = int(os.environ.get("B2P_BENCH_DRAWS", "256"))
    out = {
        "label": "synthetic",
        "load": os.getloadavg()[0],
        "draws": draws,
        "read_while_run": read_p95(draws),
        "spawn": spawn_cold(),
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
