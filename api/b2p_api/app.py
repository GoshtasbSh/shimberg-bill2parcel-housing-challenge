"""This file holds the API settings, the error shape, the request guards and the app.

Session 08 made it. `create_app` points the engine folder variables at the settings,
adds the host, cross-site and CORS checks, mounts the routers under /api and holds the
workspace lock while the app runs. It also caps request bodies per route and keeps the
model key out of every log line. Session V09 registers the engine's Figure schema
(figure.v1.json) as the openapi Figure component. Session V05c (A1-2) takes a user's
own model key per request in the X-B2P-LLM-Key header (request_secret scopes its
redaction to that request) and puts the redaction filter on every logger's handlers.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import logging
import os
import re
import shutil
import socket
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from b2p.public import (
    MIN_KEY_CHARS,
    RUN_SHARE_BYTES,
    ProviderError,
    figure_schema,
    load_config,
    move_dir,
    read_env_file,
)
from b2p.public import __version__ as ENGINE_VERSION
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette._utils import parse_host_header
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from b2p_api import exposure, supervisor

if TYPE_CHECKING:
    from b2p_api.jobs import Job, JobRunner

REPO = Path(__file__).resolve().parents[2]
SAMPLE_ROOT = REPO / "workspace" / "sample"
RECORDINGS = REPO / "engine" / "tests" / "fixtures" / "compiler" / "recordings"
SUMMARY_RECORDINGS = REPO / "api" / "tests" / "fixtures" / "summaries"
SAMPLE_LABEL = "synthetic sample (illustrative)"
SAMPLE_TITLE = "Benchmarks (synthetic sample, illustrative)"
SAMPLE_BILL = (
    REPO / "engine" / "tests" / "fixtures" / "compiler" / "bills" / "synthetic-adu.txt"
)
SYNTH_STORE = REPO / "engine" / "tests" / "synth_store.py"
SEED_REVIEWER = "seed-sample"
# Session V09 (A2-4): the sample rules the seed approves, one PATCH each, by id and
# never by a confidence threshold. They are the ids the removed bulk approval took
# (recorded by running the seed before the removal); every other rule is rejected.
SEED_APPROVE = ("r002", "r003", "r004", "r005")
SEED_REJECT = "seed: left out of the sample"
SEED_MARKER = Path("state") / "seeded.json"
SEED_DRAWS, SEED_SEED = 16, 3
# The seed compile and run each take seconds; a job past this is reported, not awaited.
SEED_JOB_TIMEOUT_S = 900.0
REAL_LABEL = "Alachua sample"
DEFAULT_ORIGINS = ("http://localhost:5173",)
# Session V27 (ARCH-24 (e)): the default host list; B2P_API_TRUSTED_HOSTS replaces it.
TRUSTED_HOSTS = ("127.0.0.1", "localhost")
LOOPBACK_BIND = "127.0.0.1"
# Session V27 (ARCH-24 (d) and (e), lead decision 2026-11-16 Q4): per-minute limits,
# the per-user job quota and the login session length. All four are `estimate`s with no
# source, set in config (B2P_API_LOGIN_PER_MIN, B2P_API_EVALUATE_PER_MIN,
# B2P_API_JOBS_PER_USER, B2P_API_SESSION_HOURS) and declared before any launch.
# JOBS_PER_USER counts a user's queued and running jobs; 1 matches the single FIFO
# worker (JobRunner). It applies only with login on (no user without login).
LOGIN_PER_MIN = 5  # estimate
EVALUATE_PER_MIN = 60  # estimate
JOBS_PER_USER = 1  # estimate
SESSION_HOURS = 8  # estimate
CLIENT_HEADER = "x-b2p-client"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
LOCK_HELD = "Another API server is already using this workspace."
ENGINE_DIR_VARS = ("B2P_DATA_DIR", "B2P_LAYERS_DIR")
MB = 1024 * 1024
# Body caps per route (module constants, so tests can patch them). A bill upload may be
# 50 MB plus multipart overhead; a pasted bill may grow up to 6 times in JSON escaping.
BILL_CAP = 50 * MB + 64 * 1024
PASTE_CAP = 6 * 50 * MB + 64 * 1024
DEFAULT_CAP = 2 * MB
_BILL_ROUTE = re.compile(r"^/api/projects/[^/]+/bill(/text)?$")
REDACTED = "[redacted]"
# Session V08 (ARCH-16, D-2.5): memory caps of the API's children, in MB (MiB). D-2.5
# bounds peak RSS at 8 GB (10^9 bytes) summed over the run child, the API and the live
# worker. The run child's cap comes from the same model the engine sizes its default
# chunk with (b2p.budget, V06 WP3): its share MEMORY_CAP_BYTES minus API_BYTES minus
# LIVE_BYTES (V25 WP2), rounded up to whole MiB (5,930), plus RUN_MEM_MARGIN_MB
# (review round 1, HIGH-1: the old 5,120 MB estimate killed chunks over about
# 300,000 parcels the engine plans for).
# estimate: RUN_MEM_MARGIN_MB covers one model fit's error; the two V06 fits (0.418 GB
# + 15,821 B/parcel and 0.456 GB + 16,349 B/parcel) differ by about 267 MB at the
# default chunk (then 434,176 parcels), so 256 MiB (268 MB). The margin and the ingest
# child may take the sum past 8 GB beside a largest chunk (TEAM NOTE, V08 review).
# estimate: a bill reader child gets 1 GB; the seed store build runs alone at sample
# startup (no run overlaps it): 2048 MB. Each is set by B2P_CHILD_MEM_MB (run),
# B2P_INGEST_MEM_MB and B2P_SEED_MEM_MB, read in the API process only, at most
# PHYS_MB (the machine's physical memory, so a cap never overflows setrlimit); a child
# gets its cap in its -c code, never by environment.
RUN_MEM_MARGIN_MB = 256  # estimate, see above
RUN_MEM_MB = -(-RUN_SHARE_BYTES // MB) + RUN_MEM_MARGIN_MB  # 6,186
INGEST_MEM_MB = 1024  # estimate, see above
SEED_MEM_MB = 2048  # estimate, see above
PHYS_MB = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // MB
MEM_MB_MIN = 64  # a lower cap cannot start Python with the engine loaded
# Finished job records kept on disk and in memory (oldest finished go first; queued and
# running ones are never dropped). estimate: 500 records restore in milliseconds and
# cover weeks of use; set by B2P_JOB_RECORDS_MAX.
JOB_RECORDS_MAX = 500
LOGGERS_WITH_HANDLERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
# A1-2 (Session V05c): a user's own model key arrives per request in this header, is
# used in that request only and is never stored; a key longer than this is refused.
KEY_HEADER = "X-B2P-LLM-Key"
KEY_MAX = 512  # estimate: provider keys seen are under 200 characters
# V05d: a shorter key is refused (b2p MIN_KEY_CHARS, an estimate; see provider.py).
KEY_MIN = MIN_KEY_CHARS
GEOCODERS = ("photon", "off")  # B2P_GEOCODER values; the first is the default


class ApiError(BaseModel):
    """The body of every refusal: a snake case code, one plain sentence and a list."""

    code: str
    reason: str
    items: list[str] = []


class Refusal(Exception):
    """Raised by any handler to answer with an ApiError and an HTTP status."""

    def __init__(self, status: int, code: str, reason: str, items: Sequence[str] = ()):
        super().__init__(reason)
        self.status = status
        self.error = ApiError(code=code, reason=reason, items=list(items))


@dataclass(frozen=True)
class Settings:
    """Where the API keeps its files and which data it serves, fixed at startup."""

    workspace: Path
    sample: bool
    data_dir: Path
    layers_dir: Path
    assumptions: Path
    origins: tuple[str, ...]
    env_file: Path
    counties: tuple[int, ...]
    label: str
    statute_cache: Path
    recordings_dir: Path
    summary_recordings_dir: Path
    summary_timeout_s: float = 20.0
    run_mem_mb: int = RUN_MEM_MB
    ingest_mem_mb: int = INGEST_MEM_MB
    seed_mem_mb: int = SEED_MEM_MB
    job_records_max: int = JOB_RECORDS_MAX
    # Session V27 (ARCH-24): where the server binds and who may reach it.
    bind_host: str = LOOPBACK_BIND
    trusted_hosts: tuple[str, ...] = TRUSTED_HOSTS
    credentials: Path | None = None
    tls_cert: Path | None = None
    tls_key: Path | None = None
    public_origin: str | None = None
    login_per_min: int = LOGIN_PER_MIN
    evaluate_per_min: int = EVALUATE_PER_MIN
    jobs_per_user: int = JOBS_PER_USER
    session_hours: int = SESSION_HOURS
    # The lead, 2026-11-25: the parcel lookup's outside address geocoder, "photon"
    # (photon.komoot.io, loopback binds only) or "off" (B2P_GEOCODER).
    geocoder: str = "photon"


def _path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _check_origins(origins: Sequence[str]) -> None:
    if any("*" in origin for origin in origins):
        raise ValueError(
            "B2P_API_ORIGINS may not hold a wildcard (*); list each allowed origin."
        )


def _whole(
    value: str | None, name: str, default: int, least: int, most: int | None = None
) -> int:
    """Return the whole number in value (default when unset); refuse one below least
    or above most."""
    if value is None:
        return default
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"{name} must be a whole number.") from None
    if number < least:
        raise ValueError(f"{name} must be at least {least}.")
    if most is not None and number > most:
        raise ValueError(f"{name} must be at most {most} (this machine's memory).")
    return number


def label_for(data_dir: Path) -> str:
    """Return the synthetic label only for the sample data folder, else the real one."""
    return (
        SAMPLE_LABEL
        if data_dir.resolve() == (SAMPLE_ROOT / "data").resolve()
        else REAL_LABEL
    )


# ARCH-24 (f), gate 5.8 (V27 WP2b): a hosted (non-loopback) workbench never runs a
# statewide job. A job covering any county beyond Alachua (CO_NO 11, the A3 local
# scope) is refused 403 before anything is queued; a loopback statewide server
# (B2P_STATEWIDE=1) is not blocked. V25's statewide amendment route joins on its merge.
ALACHUA = frozenset({11})
STATEWIDE_CODE = "statewide_not_on_exposed_server"
STATEWIDE_REASON = (
    "Statewide and other-county jobs run only on a local statewide server, not on "
    "this hosted workbench."
)


def exposed(s: Settings) -> bool:
    """Tell whether the server binds a non-loopback host (ARCH-24)."""
    return not exposure.is_loopback(s.bind_host)


def refuse_statewide(s: Settings, counties: Iterable[int]) -> None:
    """Raise the 403 refusal when s is exposed and counties go beyond Alachua."""
    if exposed(s) and set(counties) - ALACHUA:
        raise Refusal(403, STATEWIDE_CODE, STATEWIDE_REASON)


OTHER_COUNTIES_CODE = "county_not_allowed"
OTHER_COUNTIES_REASON = (
    "This run covers counties this server does not run (Alachua only on a local "
    "machine, team lead rule A3); it is refused before anything is queued."
)


def refuse_other_counties(s: Settings, counties: Iterable[int]) -> None:
    """Raise 400 when a job would rerun a run's counties that are not all the server's
    counties (V20-alachua): the variant, sensitivity and calibrate routes take the
    run's own counties, never the request's, so the runs route check never sees them."""
    if set(counties) - set(s.counties):
        raise Refusal(400, OTHER_COUNTIES_CODE, OTHER_COUNTIES_REASON)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read the settings from env (default the process environment); refuse bad ones."""
    env = os.environ if env is None else env
    get = {k: v.strip() for k, v in env.items() if v.strip()}.get
    sample_data = (SAMPLE_ROOT / "data").resolve()
    if workspace_value := get("B2P_WORKSPACE"):
        workspace, sample = _path(workspace_value), False
        data_dir = _path(get("B2P_DATA_DIR") or str(REPO / "data"))
        # Live test 2026-11-30 BUG-30 (STATUS "V21 W1 answers" W1-4: the default
        # flips to v2): a real workspace runs the fitted 2.x set; B2P_ASSUMPTIONS
        # still overrides. A 1.x run is stamped legacy in its run payload.
        assumptions = REPO / "assumptions" / "fl-2026q3-v2.yaml"
    else:
        workspace, sample, data_dir = SAMPLE_ROOT.resolve(), True, sample_data
        if (value := get("B2P_DATA_DIR")) and _path(value) != sample_data:
            raise ValueError(
                "Sample mode uses its own data folder; unset B2P_DATA_DIR or set "
                "B2P_WORKSPACE."
            )
        assumptions = data_dir / "test-inputs" / "illustrative.yaml"
    origins = tuple(
        o.strip() for o in get("B2P_API_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
    )
    origins = tuple(o for o in origins if o)
    _check_origins(origins)
    trusted_hosts = tuple(
        h.strip()
        for h in get("B2P_API_TRUSTED_HOSTS", ",".join(TRUSTED_HOSTS)).split(",")
    )
    trusted_hosts = tuple(h for h in trusted_hosts if h)
    exposure.check_hosts(trusted_hosts)
    env_file = Path(get("B2P_API_ENV_FILE") or str(REPO / ".env")).expanduser()
    if not env_file.is_absolute():
        raise ValueError("B2P_API_ENV_FILE must be an absolute path.")
    try:
        counties = tuple(
            int(c) for c in get("B2P_API_COUNTIES", "11").split(",") if c.strip()
        )
    except ValueError:
        raise ValueError(
            "B2P_API_COUNTIES must be a comma list of county numbers."
        ) from None
    geocoder = get("B2P_GEOCODER", GEOCODERS[0]).lower()
    if geocoder not in GEOCODERS:
        raise ValueError("B2P_GEOCODER must be photon or off.")
    if set(counties) != {11} and get("B2P_STATEWIDE") != "1":
        raise ValueError(
            "B2P_API_COUNTIES: Alachua only (11) on this machine (team lead rule A3, "
            "2026-11-06); other counties need B2P_STATEWIDE=1 on the statewide server."
        )
    return Settings(
        workspace=workspace,
        sample=sample,
        data_dir=data_dir,
        layers_dir=_path(get("B2P_LAYERS_DIR") or str(workspace / "layers")),
        assumptions=_path(get("B2P_ASSUMPTIONS") or str(assumptions)),
        origins=origins,
        env_file=env_file,
        counties=counties,
        label=label_for(data_dir),
        statute_cache=data_dir / "statutes",
        recordings_dir=RECORDINGS,
        summary_recordings_dir=SUMMARY_RECORDINGS,
        run_mem_mb=_whole(
            get("B2P_CHILD_MEM_MB"), "B2P_CHILD_MEM_MB", RUN_MEM_MB, MEM_MB_MIN, PHYS_MB
        ),
        ingest_mem_mb=_whole(
            get("B2P_INGEST_MEM_MB"),
            "B2P_INGEST_MEM_MB",
            INGEST_MEM_MB,
            MEM_MB_MIN,
            PHYS_MB,
        ),
        seed_mem_mb=_whole(
            get("B2P_SEED_MEM_MB"), "B2P_SEED_MEM_MB", SEED_MEM_MB, MEM_MB_MIN, PHYS_MB
        ),
        job_records_max=_whole(
            get("B2P_JOB_RECORDS_MAX"), "B2P_JOB_RECORDS_MAX", JOB_RECORDS_MAX, 1
        ),
        bind_host=get("B2P_API_HOST", LOOPBACK_BIND),
        trusted_hosts=trusted_hosts,
        credentials=_optional_path(get("B2P_API_CREDENTIALS")),
        tls_cert=_optional_path(get("B2P_API_TLS_CERT")),
        tls_key=_optional_path(get("B2P_API_TLS_KEY")),
        public_origin=get("B2P_API_PUBLIC_ORIGIN"),
        login_per_min=_whole(
            get("B2P_API_LOGIN_PER_MIN"), "B2P_API_LOGIN_PER_MIN", LOGIN_PER_MIN, 1
        ),
        evaluate_per_min=_whole(
            get("B2P_API_EVALUATE_PER_MIN"),
            "B2P_API_EVALUATE_PER_MIN",
            EVALUATE_PER_MIN,
            1,
        ),
        jobs_per_user=_whole(
            get("B2P_API_JOBS_PER_USER"), "B2P_API_JOBS_PER_USER", JOBS_PER_USER, 1
        ),
        session_hours=_whole(
            get("B2P_API_SESSION_HOURS"), "B2P_API_SESSION_HOURS", SESSION_HOURS, 1, 24
        ),
        geocoder=geocoder,
    )


def _optional_path(value: str | None) -> Path | None:
    return None if value is None else _path(value)


def copy_layers(src: Path, dst: Path) -> None:
    """Copy the layer manifests and fetch scripts from src into a new folder dst."""
    tmp = dst.with_name(f".tmp-{dst.name}")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    move_dir(tmp, dst)


def _check_sample(s: Settings, sample_root: Path) -> None:
    """Refuse settings that would make seed_sample write outside the sample folder."""
    root = sample_root.resolve()
    if not s.sample:
        raise ValueError("seed-sample runs only in sample mode; unset B2P_WORKSPACE.")
    if s.workspace.resolve() != root:
        raise ValueError(
            f"seed-sample writes only into the sample folder {root}, not {s.workspace}."
        )
    for folder, path, var in (
        ("data", s.data_dir, "B2P_DATA_DIR"),
        ("layers", s.layers_dir, "B2P_LAYERS_DIR"),
    ):
        if path.resolve() != root / folder:
            raise ValueError(
                f"seed-sample builds only the sample {folder} folder {root / folder}, "
                f"not {path}; unset {var}."
            )


# Session V08: runs the script named by argv[1] as __main__ with the rest of argv.
# Isolated mode (-I) never puts the script's folder on sys.path, so this puts it
# there, as `python script.py` does, for the script's sibling modules.
SCRIPT_CHILD = """\
import os, runpy, sys
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(script))
runpy.run_path(script, run_name="__main__")
"""


def _build_store(s: Settings) -> None:
    """Build the synthetic store and illustrative assumptions in a child process.

    Session V08 (ARCH-16): the child starts on the supervisor (posix_spawn, never
    fork: fork after pyarrow or DuckDB threads started can crash the child on macOS),
    in its own process group, with the base environment only and the engine folders
    from s. Python opens its own descriptors non-inheritable, so none leak.
    """
    s.assumptions.parent.mkdir(parents=True, exist_ok=True)
    code = supervisor.child_code(SCRIPT_CHILD, s.seed_mem_mb)
    try:
        done = supervisor.run_capture(
            ["-I", "-c", code, str(SYNTH_STORE), str(s.data_dir), str(s.assumptions)],
            env=supervisor.child_env(s.data_dir, s.layers_dir, engine=True),
            mem_cap_mb=s.seed_mem_mb,
        )
    except supervisor.ChildOverMemory as over:
        raise ValueError(
            f"The synthetic store build used more than {over.cap_mb} MB of memory "
            "and was stopped (B2P_SEED_MEM_MB)."
        ) from None
    if done.returncode != 0:
        text = done.stderr.decode("utf-8", "replace")
        tail = text.strip().splitlines()[-5:]
        raise ValueError(
            "The synthetic store could not be built: " + " | ".join(tail)
        ) from None


def _wait(runner: JobRunner, job: Job, timeout_s: float = SEED_JOB_TIMEOUT_S) -> Job:
    """Wait for a job to end within timeout_s; refuse with its reason when it failed."""
    end = time.monotonic() + timeout_s
    while job.state not in ("done", "failed", "cancelled"):
        if time.monotonic() > end:
            raise ValueError(
                f"The seed {job.kind} job did not finish within {timeout_s:g} seconds."
            )
        time.sleep(0.02)
        job = runner.get(job.id)
    if job.state == "cancelled":
        raise ValueError(f"The seed {job.kind} job was cancelled.")
    if job.error is not None:
        raise ValueError(f"The seed {job.kind} job failed: {job.error.reason}")
    return job


def seed_sample(
    s: Settings, force: bool = False, *, sample_root: Path = SAMPLE_ROOT
) -> None:
    """Build the synthetic sample workspace: store, layers, one project and one run.

    Refuses settings that point anywhere but sample_root, takes the workspace lock
    and runs its own job worker. A finished seed leaves state/seeded.json, and a
    second call does nothing unless force, which rebuilds the sample from scratch.
    """
    _check_sample(s, sample_root)
    from b2p.public import DEFAULT_SCENARIOS

    from b2p_api import jobs, projects, review, runs, store

    s = replace(s, label=SAMPLE_LABEL)  # checked above: this is the sample data
    marker = s.workspace / SEED_MARKER
    with workspace_lock(s.workspace):
        if marker.exists() and not force:
            return
        has_projects = (s.workspace / "projects").is_dir() and any(
            (s.workspace / "projects").iterdir()
        )
        if has_projects and not force:
            raise ValueError(
                "The sample folder holds projects from an unfinished seed; run "
                "seed-sample --force to rebuild it."
            )
        for name in ("projects", "jobs", "state", "data", "layers"):
            shutil.rmtree(s.workspace / name, ignore_errors=True)
        _set_engine_dirs(s)
        copy_layers(REPO / "layers", s.layers_dir)  # the store build reads them
        _build_store(s)
        runner = jobs.JobRunner(s)
        runner.start()
        try:
            project = store.create_project(s, SAMPLE_TITLE)
            bill = projects.store_bill(
                s, project.id, SAMPLE_BILL.read_bytes(), original=SAMPLE_BILL.name
            )
            fake = projects.fixture_provider(s, bill.sha256)
            if fake is None:
                raise ValueError("The sample bill has no fixture recordings.")
            project = store.read_project(s, project.id)
            _wait(runner, projects.submit_compile(s, runner, project, fake))
            draft = review.get_draft(project.id, s)
            for rule in draft.rules_file.rules:
                if rule.status != "pending":
                    continue
                if rule.id in SEED_APPROVE:
                    patch = review.RulePatch(
                        action="approve", base_hash=draft.hash, reviewer=SEED_REVIEWER
                    )
                else:
                    patch = review.RulePatch(
                        action="reject",
                        base_hash=draft.hash,
                        reason=SEED_REJECT,
                        reviewer=SEED_REVIEWER,
                    )
                draft = review.patch_rule(project.id, rule.id, patch, s)
            commit = review.CommitRequest(
                version="1.0.0",
                note="seed: the synthetic sample's reviewed rules",
                reviewer=SEED_REVIEWER,
                base_hash=draft.hash,
            )
            review.commit_rules(project.id, commit, s)
            request = runs.RunRequest(
                benchmarks=list(DEFAULT_SCENARIOS), draws=SEED_DRAWS, seed=SEED_SEED
            )
            job = _wait(runner, runs.create_run(project.id, request, s, runner))
        finally:
            runner.stop()
        result = job.result or {}
        marker.parent.mkdir(exist_ok=True)
        store.write_json(
            marker, {"project_id": project.id, "run_id": result.get("run_id", "")}
        )


def error_response(status: int, error: ApiError) -> JSONResponse:
    """Answer with one ApiError body."""
    return JSONResponse(error.model_dump(), status_code=status)


class HostGuard(TrustedHostMiddleware):
    """TrustedHostMiddleware for exact local hosts, refusing with the ApiError shape."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            parsed = parse_host_header(Headers(scope=scope).get("host"))
            if parsed is None or parsed.host not in self.allowed_hosts:
                error = ApiError(
                    code="bad_host", reason="This host name is not served here."
                )
                await error_response(400, error)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class CrossSiteGuard:
    """Refuses a write with neither an allowed Origin nor the app client header, and
    any request a browser marks Sec-Fetch-Site: cross-site without an allowed Origin.
    V32 F10: a web page can make the browser GET any URL (an img tag, no Origin), and
    the parcel inspector GET may call the summary model and write its cache; the
    app's own requests are same-origin (or proxied) and curl sends no such header."""

    def __init__(self, app: ASGIApp, origins: Sequence[str]) -> None:
        self.app = app
        self.origins = frozenset(origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            allowed = headers.get("origin") in self.origins
            write = scope["method"] not in SAFE_METHODS
            cross = headers.get("sec-fetch-site") == "cross-site"
            if (write and not allowed and headers.get(CLIENT_HEADER) != "app") or (
                cross and not allowed
            ):
                error = ApiError(
                    code="cross_site",
                    reason="Requests from other websites are refused.",
                )
                await error_response(403, error)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def body_cap(method: str, path: str) -> tuple[int, str]:
    """Return the body cap of a route and the reason given when a body is over it."""
    found = _BILL_ROUTE.match(path) if method == "POST" else None
    if found is None:
        return DEFAULT_CAP, "The request body is larger than this address accepts."
    if found.group(1):
        return PASTE_CAP, "The text is larger than 50 MB."
    return BILL_CAP, "The file is larger than 50 MB."


class _TooLarge(Exception):
    """Raised into the inner app when the body went over its cap."""


class BodyLimitMiddleware:
    """Refuses a body over its route's cap with 413, without reading all of it.

    A Content-Length over the cap is refused before any body message is received;
    otherwise each body message is counted as it passes, and reading stops at the
    first one that goes over (chunked bodies included).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cap, reason = body_cap(scope["method"], scope["path"])
        refuse = error_response(413, ApiError(code="too_large", reason=reason))
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > cap:
            await refuse(scope, receive, send)
            return
        seen, over, started = 0, False, False

        async def counted() -> Message:
            nonlocal seen, over
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > cap:
                    over = True
                    raise _TooLarge
            return message

        async def guarded(message: Message) -> None:
            nonlocal started
            if over:
                return  # the inner app's answer to a cut body is replaced by the 413
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, guarded)
        except Exception:
            if not over:
                raise
        if over and not started:
            await refuse(scope, receive, send)


_SECRETS: set[str] = set()
# Request-scoped keys: how many open scopes hold each; the env key never leaves.
_SCOPED: dict[str, int] = {}
_PERMANENT: set[str] = set()
_SECRETS_LOCK = threading.Lock()


def register_secret(value: str | None) -> None:
    """Add a value (the model key) that KeyRedactionFilter removes from log records."""
    # V05d: the shared minimum; a shorter key is refused wherever it enters.
    if value and len(value) >= MIN_KEY_CHARS:
        with _SECRETS_LOCK:
            _PERMANENT.add(value)
            _SECRETS.add(value)


@contextlib.contextmanager
def request_secret(value: str) -> Iterator[None]:
    """Redact a per-request key from every log record while the scope is open, then
    forget it (a key also held by the env file stays registered)."""
    if len(value) < MIN_KEY_CHARS:  # refused before a scope opens (request_key)
        yield
        return
    with _SECRETS_LOCK:
        _SCOPED[value] = _SCOPED.get(value, 0) + 1
        _SECRETS.add(value)
    try:
        yield
    finally:
        with _SECRETS_LOCK:
            left = _SCOPED.pop(value, 1) - 1
            if left > 0:
                _SCOPED[value] = left
            elif value not in _PERMANENT:
                _SECRETS.discard(value)


def redact(text: str) -> str:
    """Replace every registered secret in text with [redacted]."""
    for secret in tuple(_SECRETS):
        text = text.replace(secret, REDACTED)
    return text


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, int | float | bool) or value is None:
        return value
    try:
        shown = f"{value}{value!r}"
    except Exception:  # an object whose str fails is left for logging to report
        return value
    return redact(str(value)) if redact(shown) != shown else value


class KeyRedactionFilter(logging.Filter):
    """Removes the model key from a record's msg, args, traceback and stack text.

    It sits on a handler, not a logger, so records passed up from b2p.* loggers are
    seen too. The traceback is formatted here with the handler's formatter, redacted
    into exc_text, and exc_info is cleared so no later formatter prints it raw.
    """

    def __init__(self, handler: logging.Handler | None = None) -> None:
        super().__init__()
        self.handler = handler

    def filter(self, record: logging.LogRecord) -> bool:
        if not _SECRETS:
            return True
        record.msg = _clean(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_clean(a) for a in record.args)
        elif isinstance(record.args, Mapping):
            record.args = {k: _clean(v) for k, v in record.args.items()}
        if record.exc_info and record.exc_info[0] is not None:
            formatter = (self.handler and self.handler.formatter) or logging.Formatter()
            if not record.exc_text:
                record.exc_text = formatter.formatException(record.exc_info)
            record.exc_info = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def add_redaction(handler: logging.Handler) -> None:
    """Give a handler its KeyRedactionFilter once."""
    if not any(isinstance(f, KeyRedactionFilter) for f in handler.filters):
        handler.addFilter(KeyRedactionFilter(handler))


_FACTORY_LOCK = threading.Lock()
_FACTORY_INSTALLED = False


def _redact_at_creation(record: logging.LogRecord) -> None:
    """Redact a new record's msg, args, traceback and stack text in place. The
    traceback goes to exc_text (and exc_info is cleared) only when it held a key."""
    record.msg = _clean(record.msg)
    if isinstance(record.args, tuple):
        record.args = tuple(_clean(a) for a in record.args)
    elif isinstance(record.args, Mapping):
        record.args = {k: _clean(v) for k, v in record.args.items()}
    if record.exc_info and record.exc_info[0] is not None:
        text = logging.Formatter().formatException(record.exc_info)
        clean = redact(text)
        if clean != text:
            record.exc_text, record.exc_info = clean, None
    if record.stack_info:
        record.stack_info = redact(record.stack_info)


def install_record_redaction() -> None:
    """Wrap the logging record factory once (chaining the one before it), so every
    record of every logger and handler, made before or after startup, is redacted at
    creation (Session V05d gate note); a no-op test of a set while no key is held."""
    global _FACTORY_INSTALLED
    with _FACTORY_LOCK:
        if _FACTORY_INSTALLED:
            return
        previous = logging.getLogRecordFactory()

        def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
            record = previous(*args, **kwargs)
            if _SECRETS:
                _redact_at_creation(record)
            return record

        logging.setLogRecordFactory(factory)
        _FACTORY_INSTALLED = True


def attach_redaction() -> None:
    """Filter every handler of every logger: the root and uvicorn loggers (they do not
    propagate) and any other logger that has its own handler (Session V05c). The
    record factory covers loggers and handlers made later; the handler filters stay
    as defence in depth for a record built without the factory (Session V05d)."""
    install_record_redaction()
    loggers = [logging.getLogger(name) for name in LOGGERS_WITH_HANDLERS]
    loggers += [
        lg
        for lg in list(logging.Logger.manager.loggerDict.values())
        if isinstance(lg, logging.Logger)
    ]
    for logger in loggers:
        for handler in list(logger.handlers):
            add_redaction(handler)


def register_model_key(s: Settings) -> None:
    """Register the model key from the process and the env file, even a bad config."""
    register_secret(os.environ.get("B2P_LLM_API_KEY", "").strip())
    if s.env_file.is_file():
        with contextlib.suppress(ProviderError):
            register_secret(read_env_file(s.env_file).get("B2P_LLM_API_KEY"))
    with contextlib.suppress(ProviderError):
        register_secret(load_config(env_file=s.env_file).api_key.get_secret_value())


def settings_of(request: Request) -> Settings:
    """FastAPI dependency: the Settings the app was built with."""
    return cast(Settings, request.app.state.settings)


def _set_engine_dirs(s: Settings) -> None:
    wanted = {"B2P_DATA_DIR": s.data_dir, "B2P_LAYERS_DIR": s.layers_dir}
    for name, path in wanted.items():
        current = os.environ.get(name, "").strip()
        if current and _path(current) != path.resolve():
            raise ValueError(
                f"{name} is already set to {current}, which differs from the API "
                f"settings ({path}); unset it or make them match."
            )
    for name, path in wanted.items():
        os.environ[name] = str(path)


@contextlib.contextmanager
def workspace_lock(workspace: Path) -> Iterator[None]:
    """Hold an exclusive lock on <workspace>/.api.lock; refuse when another holds it."""
    workspace.mkdir(parents=True, exist_ok=True)
    fd = os.open(workspace / ".api.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(LOCK_HELD) from None
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _add_error_handlers(app: FastAPI) -> None:
    async def refusal(_: Request, exc: Exception) -> JSONResponse:
        r = cast(Refusal, exc)
        return error_response(r.status, r.error)

    async def invalid(_: Request, exc: Exception) -> JSONResponse:
        lines = [
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" if e["loc"] else str(e["msg"])
            for e in cast(RequestValidationError, exc).errors()
        ]
        error = ApiError(
            code="bad_request", reason="The request is not valid.", items=lines
        )
        return error_response(422, error)

    async def http(_: Request, exc: Exception) -> JSONResponse:
        status = cast(StarletteHTTPException, exc).status_code
        code, reason = {
            400: ("bad_request", "The request body could not be read."),
            404: ("not_found", "There is nothing at this address."),
            405: ("method_not_allowed", "This address does not take that method."),
        }.get(status, (f"http_{status}", "The request was refused."))
        return error_response(status, ApiError(code=code, reason=reason))

    async def internal(_: Request, exc: Exception) -> JSONResponse:
        reason = "Something went wrong on the server; the log has details."
        return error_response(500, ApiError(code="internal", reason=reason))

    app.add_exception_handler(Refusal, refusal)
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(StarletteHTTPException, http)
    app.add_exception_handler(Exception, internal)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API app for settings (default load_settings()); see the file header."""
    s = settings or load_settings()
    _check_origins(s.origins)
    _set_engine_dirs(s)
    if not s.sample and not s.layers_dir.exists():
        copy_layers(REPO / "layers", s.layers_dir)
    from b2p_api import (
        amend,
        evaluate,
        exports,
        jobs,
        layers,
        lookup,
        parcels,
        placemap,
        projects,
        questions,
        review,
        runs,
    )

    projects.fixture_index(s.recordings_dir.parent)  # built once, at startup

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with workspace_lock(s.workspace):
            register_model_key(s)
            attach_redaction()
            runner = jobs.JobRunner(s)
            runner.start()
            app.state.runner = runner
            try:
                yield
            finally:
                runner.stop()
                runs.close_standby()  # V25 BN-2: no idle run child outlives the API
                evaluate.close_live(app)  # V25 WP1: nor the live worker

    # Session V27 (ARCH-24): refuse an unsafe exposure before anything starts.
    exposure.check_exposure(s)
    origins = exposure.served_origins(s)
    exposed = not exposure.is_loopback(s.bind_host)
    sessions = (
        None
        if s.credentials is None
        else exposure.Sessions(exposure.load_users(s.credentials), s.session_hours)
    )
    app = FastAPI(title="Bill2Parcel API", version=ENGINE_VERSION, lifespan=lifespan)
    app.state.settings = s
    # add_middleware puts each new one outside the last, so the host check runs first
    # and the body limit last, inside CORS, so a 413 still carries the CORS headers.
    # V27 (ARCH-24): inside CORS (so refusals carry CORS headers) the login check runs
    # before the rate limits, which key live evaluate on the logged-in user; outside
    # CORS the exposed-route 403 runs right after the host check.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        exposure.RateLimit,
        login=exposure.SlidingWindow(s.login_per_min),
        evaluate=exposure.SlidingWindow(s.evaluate_per_min),
    )
    app.add_middleware(exposure.AuthGuard, sessions=sessions)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-B2P-Client",
            KEY_HEADER,
            f"{KEY_HEADER}-Second",
            f"{KEY_HEADER}-Tiebreak",
        ],
    )
    app.add_middleware(CrossSiteGuard, origins=origins)
    app.add_middleware(
        exposure.ExposureGuard,
        exposed=exposed,
        open_loopback=not exposed and sessions is None,
    )
    app.add_middleware(
        HostGuard, allowed_hosts=list(s.trusted_hosts), www_redirect=False
    )
    if sessions is not None:
        login, logout = exposure.login_handlers(sessions, s.session_hours)
        app.add_api_route(
            exposure.LOGIN_PATH, login, methods=["POST"], include_in_schema=False
        )
        app.add_api_route(
            "/api/logout", logout, methods=["POST"], include_in_schema=False
        )
    _add_error_handlers(app)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "label": s.label, "engine_version": ENGINE_VERSION}

    app.include_router(projects.router, prefix="/api")
    app.include_router(jobs.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(layers.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(evaluate.router, prefix="/api")
    app.include_router(amend.router, prefix="/api")
    app.include_router(parcels.router, prefix="/api")
    app.include_router(lookup.router, prefix="/api")
    lookup.hide_lookup_text()  # the access log never shows what was typed
    app.include_router(exports.router, prefix="/api")
    app.include_router(questions.router, prefix="/api")
    app.include_router(placemap.router, prefix="/api")
    _register_figure_schema(app)
    return app


def _component_refs(value: Any) -> Any:
    """Return value with figure.v1.json "#/$defs/X" refs (a $ref or a discriminator
    mapping value) as component refs."""
    if isinstance(value, dict):
        return {
            k: (
                v.replace("#/$defs/", "#/components/schemas/")
                if isinstance(v, str) and v.startswith("#/$defs/")
                else _component_refs(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_component_refs(v) for v in value]
    return value


def _register_figure_schema(app: FastAPI) -> None:
    """Add the Figure models of figure.v1.json to the openapi components (V09,
    ARCH-17): no route returns a Figure yet, and the component is the engine's Figure
    schema itself, never a copy (api/tests/test_openapi.py checks equality)."""
    built = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = built()
            components = schema.setdefault("components", {}).setdefault("schemas", {})
            for name, body in figure_schema()["$defs"].items():
                body = _component_refs(body)
                if components.setdefault(name, body) != body:
                    raise RuntimeError(f"openapi component {name} clashes with Figure")
        return app.openapi_schema or {}

    app.openapi = openapi  # type: ignore[method-assign]


def port_free(port: int, host: str = LOOPBACK_BIND) -> bool:
    """Tell whether host:port can be bound the way uvicorn binds it."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def _serve_problem(s: Settings, port: int) -> str | None:
    """Return why serve cannot start (port in use, workspace held), else None."""
    if not port_free(port, s.bind_host):
        return f"port {port} is in use; stop the other server or pick another --port."
    try:
        with workspace_lock(s.workspace):
            return None
    except RuntimeError as exc:
        return str(exc)


def main(argv: Sequence[str] | None = None) -> int:
    """Run `serve` (uvicorn on B2P_API_HOST, default 127.0.0.1, one worker, no reload;
    TLS when a non-loopback bind has its files, ARCH-24), `seed-sample` or
    `openapi`; a refusal prints one plain line and returns non-zero."""
    parser = argparse.ArgumentParser(prog="b2p-api")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser(
        "serve", help="serve the API (127.0.0.1 unless B2P_API_HOST)"
    )
    serve.add_argument("--port", type=int, default=8000)
    seed = sub.add_parser("seed-sample", help="build the synthetic sample workspace")
    seed.add_argument("--force", action="store_true", help="rebuild it from scratch")
    sub.add_parser("openapi", help="print the OpenAPI schema as JSON")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        if args.command == "seed-sample":
            _check_sample(settings, SAMPLE_ROOT)
            print(f"b2p-api: seeding the synthetic sample in {settings.workspace}")
            seed_sample(settings, args.force)
            print("b2p-api: the synthetic sample is ready")
            return 0
        if args.command == "serve" and (problem := _serve_problem(settings, args.port)):
            print(f"b2p-api: {problem}", file=sys.stderr)
            return 1
        app = create_app(settings)
    except (ValueError, RuntimeError) as exc:
        print(f"b2p-api: {exc}", file=sys.stderr)
        return 2
    except Refusal as refusal:
        lines = [refusal.error.reason, *refusal.error.items]
        print(f"b2p-api: {' | '.join(lines)}", file=sys.stderr)
        return 2
    if args.command == "openapi":
        json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    import uvicorn

    tls: dict[str, Any] = {}
    if settings.tls_cert is not None and settings.tls_key is not None:
        tls = {
            "ssl_certfile": str(settings.tls_cert),
            "ssl_keyfile": str(settings.tls_key),
        }
    uvicorn.run(
        app, host=settings.bind_host, port=args.port, workers=1, reload=False, **tls
    )
    return 0


if __name__ == "__main__":
    # Run main from the imported b2p_api.app, not from this __main__ copy: the routers
    # raise b2p_api.app.Refusal, and handlers keyed on a __main__ class never match it.
    from b2p_api.app import main as package_main

    raise SystemExit(package_main())
