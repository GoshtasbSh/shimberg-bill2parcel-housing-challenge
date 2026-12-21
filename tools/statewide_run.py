"""The statewide run, step by step, for the server that runs Bill2Parcel on every
Florida county: check the machine, download the data, fit each county, save the fitted
files in git, add the bill projects, run them through the API and write the JSON
folder the public site reads. The team lead asked for it on 2026-12-02 so the Shimberg
server can run the whole state from one notebook (notebooks/statewide_run.ipynb).

Each step is one plain function that prints what it does and writes a log under the
work folder; a step that already finished is skipped when it runs again. From a shell:
uv run python -I tools/statewide_run.py --work <folder> --project <zip> ... all
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import zipfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
BRANCH = "statewide/server-fit"
BENCHMARKS = (
    "adu-benchmark",
    "fees-benchmark",
    "missing-middle-benchmark",
    "parking-benchmark",
    "transit-benchmark",
)
ALL_COUNTIES = tuple(range(11, 78))  # the 67 Florida DOR county numbers, 11 to 77
STORE = "b2p.duckdb"
ACTIVE = ("queued", "running")
KILLED = "KILLED by signal"  # the last log line of a command the system killed
# 2026-12-21: on the statewide server Brevard's stage 1 reached 31 GB while five other
# counties fitted beside it, and the 94 GB machine ran out of memory. The fit-year
# pairs stay at fit_workers at a time; the two write-fitted stages run at most one
# per HEAVY_GB of memory at once (a county killed anyway is fitted again alone).
# Measured peaks: Citrus 33.8 GB (147,181 parcels), Charlotte killed at 35.0 GB; the
# peak does not follow the parcel count, so 40 GB per county leaves a margin.
HEAVY_GB = 40
# The fit-year pairs of one county: Miami-Dade's reached 7.6 GB (2026-12-21).
PAIRS_GB = 8


def heavy_slots(ram_gb: float, workers: int = 1) -> int:
    """How many stage 1 or stage 2 fits may run at once on a machine of ram_gb
    while workers counties are in progress: HEAVY_GB for each of them and PAIRS_GB
    for each other county, inside 95% of the memory (at least 1, at most workers)."""
    room = 0.95 * ram_gb - PAIRS_GB * workers
    return max(1, min(workers, int(room // (HEAVY_GB - PAIRS_GB))))


_VENV = REPO / ".venv" / "bin"
# The repository's own Python (uv sync makes it); the notebook kernel may be another.
PY = str(_VENV / "python") if (_VENV / "python").exists() else sys.executable


class StepFailed(RuntimeError):
    """A step stopped; the message says why and what to do."""


@dataclass
class Settings:
    """Everything the run needs. Only work, data and projects usually change."""

    work: Path  # a folder outside the repo for logs, fits and the JSON output
    data: Path = REPO / "data"  # where the downloaded data goes (B2P_DATA_DIR)
    projects: list[Path] = field(default_factory=list)  # project zips or folders
    titles: dict[str, str] = field(default_factory=dict)  # project id -> title
    benchmarks_with: str | None = None  # project id that also runs the benchmarks
    counties: list[int] | None = None  # None means all 67 counties
    statewide: bool = True  # False only for a one-county test (Alachua, 11)
    download: bool = True  # False to use the data already in the data folder
    branch: str = BRANCH
    git_name: str = ""
    git_email: str = ""
    port: int = 8011
    poll_s: float = 30.0
    workspace: Path = REPO / "workspace" / "statewide"
    fgio_layer: str = ""  # the parcels layer in Parcels.gdb; step 1 finds it
    # fit years: the last five full BPS years, the same years as the observed-permit
    # floor of the demand ceiling (D-1.8, D-1.14; team lead 2026-12-06, option A).
    # None falls back to the tools' own default, 2016-2019.
    years: tuple[int, int] | None = (2021, 2025)
    in_process: bool = False  # tests only: call the commands in this process
    # counties fitted at once (each fit uses one core and up to about 3 GB); 0: half
    # the cores, at most one per 3 GB of memory (2026-12-03)
    workers: int = 0

    def env(self) -> dict[str, str]:
        """The environment every command of the run gets."""
        env = dict(os.environ)
        env["B2P_DATA_DIR"] = str(self.data)
        env["B2P_LAYERS_DIR"] = str(REPO / "layers")
        gdb = self.data / "Parcels.gdb"
        if gdb.is_dir():
            env.setdefault("B2P_FGIO_GDB", str(gdb))
        if self.fgio_layer:
            env["B2P_FGIO_LAYER"] = self.fgio_layer
        if self.statewide:
            env["B2P_STATEWIDE"] = "1"
            # DuckDB's engine cap is 1 GiB (b2p.store DEFAULT_MEMORY_LIMIT_BYTES, sized
            # for the 8 GB app limit); a Broward test (2026-12-06) ran out of it reading
            # one parcel year at the fit-year pairs. The statewide run gives each
            # county fitted at once an equal share of half the memory, at least 1 GiB;
            # the cap only limits, it never changes a number. A value already set wins.
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            share = max(2**30, ram // 2 // self.fit_workers())
            env.setdefault("B2P_DUCKDB_MEMORY_LIMIT", f"{share}B")
        else:
            env.pop("B2P_STATEWIDE", None)
        return env

    def fit_workers(self) -> int:
        if self.in_process:
            return 1  # tests: the commands share this process
        if self.workers > 0:
            return self.workers
        ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
        # 2026-12-21: three in four cores, since stage 1 holds one core and the pairs
        # about one and a half (measured on the statewide VM); was half the cores.
        return max(1, min((os.cpu_count() or 2) * 3 // 4, int(ram_gb // 3)))

    def wanted(self) -> list[int]:
        return sorted(self.counties) if self.counties else list(ALL_COUNTIES)


# ---------------------------------------------------------------- small helpers


def say(text: str) -> None:
    stamp = dt.datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {text}", flush=True)


def _logs(s: Settings) -> Path:
    path = s.work / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _tail(path: Path, n: int = 12) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


def _last_error(path: Path) -> str:
    """The most telling line of a failed command's log (its last non-empty line)."""
    lines = [x for x in _tail(path, 40).splitlines() if x.strip()]
    return lines[-1].strip()[:300] if lines else "no output"


def run(s: Settings, args: Sequence[str], log: str) -> bool:
    """Run one command in the repo with the run's environment; its output goes to
    <work>/logs/<log>.log. Return True when it worked."""
    path = _logs(s) / f"{log}.log"
    with path.open("w", encoding="utf-8") as out:
        out.write("$ " + " ".join(args) + "\n")
        out.flush()
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            list(args),
            cwd=REPO,
            env=s.env(),
            stdout=out,
            stderr=subprocess.STDOUT,
            check=False,
        )
        if done.returncode < 0:
            # 2026-12-19: a command the system killed (out of memory is signal 9)
            # leaves no message of its own; the log's last line must say it.
            out.write(f"\n{KILLED} {-done.returncode}: the system stopped this command"
                      " (signal 9 is usually out of memory)\n")  # fmt: skip
    return done.returncode == 0


def b2p(s: Settings, args: Sequence[str], log: str) -> bool:
    """Run one b2p command (the engine command line) and log it."""
    if s.in_process:
        return _in_process(s, lambda: _cli_main(list(args)), log)
    exe = _VENV / "b2p"
    cmd = [str(exe)] if exe.exists() else [PY, "-m", "b2p.cli"]
    return run(s, [*cmd, *args], log)


def _cli_main(argv: list[str]) -> int:
    from b2p import cli

    return cli.main(argv)


def fit_year_tool(s: Settings, args: Sequence[str], log: str) -> bool:
    """Run tools/v20_fit_year.py (the fit-year pairs of one county) and log it."""
    tool = REPO / "tools" / "v20_fit_year.py"
    if s.in_process:
        import importlib.util

        spec = importlib.util.spec_from_file_location("v20_fit_year_run", tool)
        if spec is None or spec.loader is None:
            raise StepFailed(f"cannot load {tool}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return _in_process(s, lambda: mod.main(list(args)), log)
    return run(s, [PY, "-I", str(tool), *args], log)


def _in_process(s: Settings, call: Callable[[], int], log: str) -> bool:
    """Tests only: run a command function here, its output and error in the log."""
    import contextlib
    import io
    import traceback

    buf = io.StringIO()
    ok = False
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            ok = call() == 0
        except SystemExit as exc:
            ok = exc.code in (0, None)
        except Exception:  # noqa: BLE001 - a refused county is logged, not raised
            traceback.print_exc()
    (_logs(s) / f"{log}.log").write_text(buf.getvalue(), encoding="utf-8")
    return ok


def git(*args: str) -> str:
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", *args],  # noqa: S607 - git from PATH
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise StepFailed(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def dirty_files() -> list[str]:
    """Files that make a run count as made on uncommitted code (b2p.pipeline
    .git_dirty): a changed tracked file, or an untracked file outside docs/."""
    out = []
    for line in git("status", "--porcelain=v1", "--untracked-files=all").splitlines():
        if line.startswith("?? ") and line[3:].startswith("docs/"):
            continue
        out.append(line)
    return out


def fips_of(co: int) -> str:
    from b2p.fetch_scope import county_fips

    return county_fips(co)


def name_of(co: int) -> str:
    from b2p.fetch_scope import county_name

    return county_name(co)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, default=str) + "\n", encoding="utf-8")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- step 1: check


def check(s: Settings) -> dict[str, Any]:
    """Step 1: check the machine and the settings before anything is written."""
    problems: list[str] = []
    s.work.mkdir(parents=True, exist_ok=True)
    if sys.version_info[:2] != (3, 12):
        problems.append(f"Python 3.12 is needed, this is {sys.version.split()[0]}")
    if not (REPO / ".git").exists():
        problems.append(f"{REPO} is not a git checkout (clone the repository)")
    if s.work.resolve().is_relative_to(REPO.resolve()):
        problems.append("the work folder must be outside the repository folder")
    if not s.workspace.resolve().is_relative_to(REPO.resolve()):
        problems.append("the workspace must be inside the repository folder")
    free = shutil.disk_usage(s.work).free / 1e9
    ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    for p in s.projects:
        if not p.exists():
            problems.append(f"project file not found: {p}")
    if not s.projects:
        problems.append("no bill project given (the project zip files)")
    gdb = s.data / "Parcels.gdb"
    if s.download and not gdb.is_dir():
        problems.append(
            f"the parcels geodatabase is missing: unzip it to {gdb} (see the notebook)"
        )
    elif gdb.is_dir():
        layer = _parcel_layer(gdb)
        if layer:
            s.fgio_layer = layer
        else:
            problems.append(f"no parcel polygon layer found in {gdb}")
    info = {
        "repo": str(REPO),
        "commit": git("rev-parse", "--short", "HEAD").strip(),
        "branch": git("branch", "--show-current").strip(),
        "work": str(s.work),
        "data": str(s.data),
        "parcels_layer": s.fgio_layer or "not used",
        "free_disk_gb": round(free, 1),
        "memory_gb": round(ram, 1),
        "counties": "all 67" if not s.counties else s.wanted(),
        "projects": [str(p) for p in s.projects],
        "uncommitted_files": dirty_files(),
    }
    for key, value in info.items():
        say(f"{key}: {value}")
    if problems:
        raise StepFailed("Fix these first:\n- " + "\n- ".join(problems))
    say("Step 1 OK: the machine and the settings look right.")
    return info


def _parcel_layer(gdb: Path) -> str:
    """The parcels layer of the FGIO geodatabase: CADASTRAL_DOR when present, else
    its only polygon layer; empty when there is none or more than one."""
    import warnings

    import pyogrio  # type: ignore[import-untyped]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "Measured (M) geometry types" notice
        try:
            layers = [(str(n), str(g)) for n, g in pyogrio.list_layers(gdb)]
        except Exception:  # noqa: BLE001 - an unreadable folder is reported plainly
            return ""
    names = [n for n, _ in layers]
    if "CADASTRAL_DOR" in names:
        return "CADASTRAL_DOR"
    polygons = [n for n, g in layers if "Polygon" in g]
    return polygons[0] if len(polygons) == 1 else ""


# ---------------------------------------------------------------- step 2: data


def download(s: Settings) -> dict[str, int]:
    """Step 2: download every layer for the counties, build the parcel store and
    count the parcels of each county. A layer that is expected to be missing (see
    EXPECTED) is noted and the run goes on; any other failed layer is tried once more
    on its own (some need another layer first); one that still fails stops the step."""
    mark = s.work / "download_done.json"
    if s.download and _read_json(mark, {}).get("counties") == s.wanted():
        # 2026-12-19: running the step again after a later step stopped must not
        # download the whole state again; the data is still checked below.
        say(f"Already downloaded (delete {mark} to download again).")
    elif s.download:
        scope = ["--counties", ",".join(map(str, s.wanted()))] if s.counties else []
        earlier = _earlier_failures(s)
        if earlier is not None:
            # 2026-12-20: the whole-state download took over four hours and stopped on
            # four layers; a later try fetches only the layers that failed, since the
            # others are already in the data folder (data verify below checks them).
            say(
                "The earlier download finished every other layer; fetching again "
                f"only: {', '.join(sorted(earlier)) or 'none'}"
            )
            failed = dict(earlier)
        else:
            say(
                "Downloading every layer (this is the longest wait of the data step)..."
            )
            ok = b2p(s, ["data", "fetch", "--all", "--allow-large", *scope], "2-fetch")
            failed = fetch_failures(_logs(s) / "2-fetch.log")
            if not ok and not failed:
                raise StepFailed(
                    "The download stopped. Last lines of the log "
                    f"{_logs(s) / '2-fetch.log'}:\n{_tail(_logs(s) / '2-fetch.log')}"
                )
        expected, retry = _sort_failures(s, failed)
        still: dict[str, str] = {}
        for layer in sorted(retry):
            say(f"Trying {layer} once more on its own...")
            log = f"2-fetch-{layer}"
            args = ["data", "fetch", layer, "--allow-large", *scope]
            if not b2p(s, args, log):
                why = fetch_failures(_logs(s) / f"{log}.log").get(layer)
                still[layer] = why or _last_error(_logs(s) / f"{log}.log")
        _write_json(
            s.work / "download_report.json",
            {"counties": s.wanted(), "expected_missing": expected, "failed": still},
        )
        for layer, why in sorted(expected.items()):
            say(f"Not downloaded, as expected: {layer} ({why})")
        if still:
            lines = [f"- {k}: {v}" for k, v in sorted(still.items())]
            raise StepFailed(
                "These layers could not be downloaded (also in download_report.json):"
                "\n" + "\n".join(lines) + "\nIf a website was busy, run this cell "
                "again; otherwise send this message to the Bill2Parcel team."
            )
        if not (s.data / STORE).is_file():  # the fetch builds it when it fetched
            say("Building the parcel store...")
            if not b2p(s, ["data", "build-store"], "2-build-store"):
                log_path = _logs(s) / "2-build-store.log"
                raise StepFailed(f"build-store failed:\n{_tail(log_path)}")
    else:
        say("Download skipped (download=False): using the data already in the folder.")
    # A run of some counties checks only their data: data.lock keeps the committed
    # rows of the other counties (Alachua's) whose data is not in this data folder.
    scope = ["--counties", ",".join(map(str, s.wanted()))] if s.counties else []
    if not b2p(s, ["data", "verify", *scope], "2-verify"):
        if s.download and not _read_json(mark, {}):
            # a later try must fetch every layer, not trust the earlier report
            (s.work / "download_report.json").unlink(missing_ok=True)
        raise StepFailed(f"data verify failed:\n{_tail(_logs(s) / '2-verify.log')}")
    b2p(s, ["data", "status"], "2-status")
    counts = parcel_counts(s)
    _write_json(s.work / "parcel_counts.json", counts)
    missing = [co for co in s.wanted() if not counts.get(str(co))]
    say(f"Parcels in the store: {sum(counts.values()):,} in {len(counts)} counties.")
    if missing:
        say("No parcels for: " + ", ".join(f"{co} {name_of(co)}" for co in missing))
    if s.download:
        _write_json(mark, {"counties": s.wanted()})
    say("Step 2 OK.")
    return counts


# Layers a run is expected to miss: the text of their fetch failure and why. Alachua's
# runs were made without them too (none of them is in data.lock).
EXPECTED = (
    ("fail closed", "its licence is not cleared for data.lock; never used"),
    ("no GTFS feed is listed", "no transit feed is listed for this county"),
    # No zoning table of the county's own: its parcels read the labelled statewide
    # zoning estimate (assumptions/baseline-zoning.yaml estimate block, team lead
    # 2026-12-03, D1).
    (
        "has no table for counties",
        "no zoning table for this county; the labelled "
        "statewide zoning estimate is used",
    ),
    (
        "no zoning map was written",
        "no zoning map for this county; the labelled statewide zoning estimate is used",
    ),
    # layers/impact-fees/fees.yaml has rows for a few counties only (2026-12-03: 11,
    # 16, 23, 39, 47, 58, 62); a county without them runs with its fee a flagged
    # missing part (fee_complete false, b2p.fees), never a made-up amount.
    (
        "no impact fee rows for county",
        "no impact fee table for this county; its fee is a flagged missing part "
        "(fee_complete false)",
    ),
)
_FAILED = re.compile(r"^([a-z0-9][a-z0-9-]*): fetch failed: (.*)$")


def fetch_failures(log: Path) -> dict[str, str]:
    """Layer id -> reason, for every 'fetch failed' line of a b2p data fetch log."""
    out: dict[str, str] = {}
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        m = _FAILED.match(line.strip())
        if m:
            out[m.group(1)] = m.group(2)[:300]
    return out


def _earlier_failures(s: Settings) -> dict[str, str] | None:
    """The layers an earlier download of these counties left failed (layer -> why),
    from <work>/download_report.json, which is written only after the whole-state
    fetch and its retries ended; None when there is no such report, so the whole
    state is fetched. A report written before 2026-12-20 names no counties and
    counts as one for every county (the statewide run is the only one that wrote
    one without them). The expected misses are sorted again by _sort_failures."""
    report = _read_json(s.work / "download_report.json", None)
    if not isinstance(report, dict) or not isinstance(report.get("failed"), dict):
        return None
    counties = report.get("counties")
    if counties is None and s.counties:
        return None
    if counties is not None and sorted(counties) != s.wanted():
        return None
    return {str(k): str(v) for k, v in report["failed"].items()}


def _sort_failures(
    s: Settings, failed: dict[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    """Split failed layers into expected ones (layer -> why) and ones to retry."""
    expected, retry = {}, {}
    gdb = (s.data / "Parcels.gdb").is_dir()
    for layer, reason in failed.items():
        why = next((w for text, w in EXPECTED if text in reason), None)
        if why is None and layer == "parcels-fgio-rest" and gdb:
            why = "the parcels come from Parcels.gdb"
        if why is None:
            retry[layer] = reason
        else:
            expected[layer] = why
    return expected, retry


def parcel_counts(s: Settings) -> dict[str, int]:
    import duckdb

    path = s.data / STORE
    if not path.is_file():
        raise StepFailed(f"no parcel store at {path}; run the download step first")
    con = duckdb.connect(str(path), read_only=True)
    try:
        rows = con.execute(
            "SELECT co_no, count(*) FROM parcels GROUP BY co_no ORDER BY co_no"
        ).fetchall()
    finally:
        con.close()
    return {str(int(co)): int(n) for co, n in rows}


# ---------------------------------------------------------------- step 3: fit


def fit(s: Settings) -> dict[str, Any]:
    """Step 3: fit every county with parcels (fit-year pairs, stage 1, pool, stage 2,
    shrink). A county the fit refuses is left out and listed with its reason."""
    counts = _read_json(s.work / "parcel_counts.json", None) or parcel_counts(s)
    counties = [co for co in s.wanted() if counts.get(str(co))]
    done = _read_json(s.work / "fit_result.json", {})
    if (
        done.get("asked") == counties
        and done.get("years") == (list(s.years) if s.years else None)
        and done.get("files")
        and all((s.work / "final" / name).is_file() for name in done["files"])
    ):
        # 2026-12-19: a finished fit is kept when the step runs again (pool and
        # stage 2 take as long as stage 1); delete fit_result.json to fit again.
        say(f"Already fitted: {len(done['fitted'])} counties (fit_result.json).")
        return dict(done)
    refused: dict[str, str] = {}
    pairs_dir, stage1 = s.work / "pairs", s.work / "stage1"
    first_last = (
        ["--first", str(s.years[0]), "--last", str(s.years[1])] if s.years else []
    )
    years = ["--years", f"{s.years[0]}-{s.years[1]}"] if s.years else []
    ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    heavy = threading.BoundedSemaphore(heavy_slots(ram_gb, s.fit_workers()))
    say(
        f"Fitting {len(counties)} counties. Each county takes minutes; the log of "
        f"each one is in {_logs(s)}."
    )

    def stage_one(i: int, co: int) -> str | None:
        try:
            return _stage_one(i, co)
        except Exception as err:  # noqa: BLE001 - one county never stops the run
            say(f"({i}/{len(counties)}) {co}: REFUSED ({type(err).__name__})")
            return f"stage 1: {type(err).__name__}: {err}"[:300]

    def _stage_one(i: int, co: int) -> str | None:
        """Fit-year pairs and stage 1 of one county; None or the refusal reason."""
        fips, label = fips_of(co), f"{co} {name_of(co)}"
        pairs = pairs_dir / str(co) / "pairs.json"
        if not pairs.is_file():
            t0 = time.perf_counter()
            ok = fit_year_tool(
                s,
                ["--county", str(co), "--out", str(pairs_dir / str(co)), *first_last],
                f"3-pairs-{co}",
            )
            if not ok or not pairs.is_file():
                say(f"({i}/{len(counties)}) {label}: REFUSED at the fit-year pairs")
                return "fit-year pairs: " + _last_error(_logs(s) / f"3-pairs-{co}.log")
            say(
                f"({i}/{len(counties)}) {label}: fit-year pairs done "
                f"({time.perf_counter() - t0:.0f} s)"
            )
        if not list(stage1.glob(f"{fips}-*.json")):
            t0 = time.perf_counter()
            with heavy:
                ok = b2p(
                    s,
                    [
                        "fit",
                        "write-fitted",
                        "--pairs",
                        str(pairs),
                        "--county",
                        str(co),
                        *years,
                        "--out",
                        str(stage1),
                    ],
                    f"3-stage1-{co}",
                )
            if not ok:
                say(f"({i}/{len(counties)}) {label}: REFUSED at stage 1")
                return "stage 1: " + _last_error(_logs(s) / f"3-stage1-{co}.log")
            say(
                f"({i}/{len(counties)}) {label}: stage 1 done "
                f"({(time.perf_counter() - t0) / 60:.0f} min)"
            )
        return None

    workers = s.fit_workers()
    say(
        f"{workers} counties are fitted at a time; at most "
        f"{heavy_slots(ram_gb, workers)} of them in stage 1 or 2 at once (memory)."
    )
    with ThreadPoolExecutor(max_workers=workers) as ex:
        outcome = list(
            ex.map(lambda a: stage_one(*a), enumerate(counties, 1))
        )  # one subprocess per county, so threads are enough
    for n, (co, why) in enumerate(zip(counties, outcome, strict=True)):
        if why and KILLED in why:
            # 2026-12-19: killed while other counties shared the memory; alone it
            # has the whole machine. A second kill leaves it out, with that reason.
            say(f"{co} {name_of(co)}: stopped by the system; trying it again alone...")
            outcome[n] = stage_one(n + 1, co)
    passed: list[int] = []
    for co, why in zip(counties, outcome, strict=True):
        if why is None:
            passed.append(co)
        else:
            refused[str(co)] = why
    _write_json(
        s.work / "refused_counties.json",
        {k: {"county": name_of(int(k)), "reason": v} for k, v in refused.items()},
    )
    if not passed:
        raise StepFailed("No county passed stage 1; see refused_counties.json.")
    stage2, final = s.work / "stage2", s.work / "final"
    pool = s.work / "pool.json"
    while True:
        files = [str(_newest(stage1, fips_of(co))) for co in passed]
        say(f"Pooling {len(passed)} counties (shared shock settings)...")
        if not b2p(s, ["fit", "pool", "--files", *files, "--out", str(pool)],
                   "3-pool"):  # fmt: skip
            raise StepFailed(
                f"fit pool failed for counties {', '.join(map(str, passed))}:\n"
                f"{_tail(_logs(s) / '3-pool.log')}"
            )
        for folder in (stage2, final):  # both depend on this pool
            shutil.rmtree(folder, ignore_errors=True)

        def stage_two(co: int) -> str | None:
            try:
                return _stage_two(co)
            except Exception as err:  # noqa: BLE001 - one county never stops the run
                return f"stage 2: {type(err).__name__}: {err}"[:300]

        def _stage_two(co: int) -> str | None:
            with heavy:
                return _stage_two_run(co)

        def _stage_two_run(co: int) -> str | None:
            ok = b2p(
                s,
                [
                    "fit",
                    "write-fitted",
                    "--pairs",
                    str(pairs_dir / str(co) / "pairs.json"),
                    "--county",
                    str(co),
                    *years,
                    "--pool",
                    str(pool),
                    "--out",
                    str(stage2),
                ],
                f"3-stage2-{co}",
            )
            if ok:
                say(f"{co} {name_of(co)}: stage 2 done")
                return None
            return "stage 2: " + _last_error(_logs(s) / f"3-stage2-{co}.log")

        with ThreadPoolExecutor(max_workers=workers) as ex:
            got = list(ex.map(stage_two, passed))
        for n, (co, why) in enumerate(zip(passed, got, strict=True)):
            if why and KILLED in why:  # as at stage 1: once more, alone
                say(f"{co} {name_of(co)}: stopped by the system; trying it again...")
                got[n] = stage_two(co)
        failed = {co: why for co, why in zip(passed, got, strict=True) if why}
        if not failed:
            break
        # 2026-12-03: a county that fails stage 2 is left out and listed, and the
        # others are pooled again without it, so one county never stops the run.
        for co, why in failed.items():
            refused[str(co)] = why
            passed.remove(co)
            say(f"{co} {name_of(co)}: REFUSED at stage 2 ({why[:120]})")
        _write_json(
            s.work / "refused_counties.json",
            {k: {"county": name_of(int(k)), "reason": v} for k, v in refused.items()},
        )
        if not passed:
            raise StepFailed("No county passed stage 2; see refused_counties.json.")
    say("Shrinking alpha county to region to state...")
    stage2_files = sorted(str(p) for p in stage2.glob("*.json"))
    if not b2p(
        s,
        [
            "fit",
            "shrink",
            "--pool",
            str(pool),
            "--files",
            *stage2_files,
            "--out",
            str(final),
        ],
        "3-shrink",
    ):
        raise StepFailed(f"fit shrink failed:\n{_tail(_logs(s) / '3-shrink.log')}")
    fitted = sorted(p.name for p in final.glob("*.json"))
    result = {
        "fitted": passed,
        "refused": refused,
        "files": fitted,
        "asked": counties,
        "years": list(s.years) if s.years else None,
    }
    _write_json(s.work / "fit_result.json", result)
    say(
        f"Step 3 OK: {len(passed)} counties fitted, {len(refused)} refused "
        "(listed in refused_counties.json)."
    )
    return result


# ---------------------------------------------------------------- step 4: save


def save_fit(s: Settings) -> str:
    """Step 4: put the fitted files in validation/fitted and commit them, with
    data.lock, on the branch statewide/server-fit. The engine refuses to publish a
    run made on uncommitted files, so this commit must come before the run."""
    final = sorted((s.work / "final").glob("*.json"))
    if not final:
        raise StepFailed("no fitted files in <work>/final; run step 3 first")
    if git("branch", "--show-current").strip() != s.branch:
        exists = git("branch", "--list", s.branch).strip()
        git("switch", s.branch) if exists else git("switch", "-c", s.branch)
    folder = REPO / "validation" / "fitted"
    for path in final:
        fips = path.name.split("-", 1)[0]
        for old in folder.glob(f"{fips}-*.json"):
            if old.name != path.name:
                tracked = git("ls-files", str(old.relative_to(REPO))).strip()
                git("rm", "-q", str(old.relative_to(REPO))) if tracked else old.unlink()
        folder.mkdir(parents=True, exist_ok=True)  # git rm of the last file drops it
        shutil.copy2(path, folder / path.name)
    git("add", "-A", "validation/fitted")
    git("add", "-u")  # data.lock and any other tracked file the download changed
    left = [x for x in dirty_files() if x.startswith("??")]
    if left:
        raise StepFailed(
            "These files are not saved in git and would block publishing; tell the "
            "Bill2Parcel team before going on:\n" + "\n".join(left)
        )
    if not git("diff", "--cached", "--name-only").strip():
        say("Nothing new to save: the fitted files are already committed.")
        return git("rev-parse", "--short", "HEAD").strip()
    who: list[str] = []
    if s.git_name and s.git_email:
        who = ["-c", f"user.name={s.git_name}", "-c", f"user.email={s.git_email}"]
    elif not _has_config():
        raise StepFailed("Set git_name and git_email in the settings cell first.")
    n = len(final)
    msg = (
        f"Statewide pooled fit: {n} county fitted files and the data.lock of "
        f"the statewide download (server run {dt.date.today().isoformat()})"
    )
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", *who, "commit", "-q", "-m", msg],  # noqa: S607 - git from PATH
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise StepFailed(f"git commit failed:\n{done.stdout}\n{done.stderr}")
    sha = git("rev-parse", "--short", "HEAD").strip()
    say(f"Step 4 OK: commit {sha} on branch {s.branch} holds {n} fitted files.")
    return sha


def _has_config() -> bool:
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", "config", "--get", "user.email"],  # noqa: S607 - git from PATH
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


# ---------------------------------------------------------------- step 5: projects


def add_projects(s: Settings) -> list[str]:
    """Step 5: unpack each bill project into the workspace, without old runs."""
    root = s.workspace / "projects"
    root.mkdir(parents=True, exist_ok=True)
    ids = []
    for src in s.projects:
        with tempfile.TemporaryDirectory() as tmp:
            if src.is_file() and zipfile.is_zipfile(src):
                with zipfile.ZipFile(src) as z:
                    z.extractall(tmp)
                found = [p.parent for p in Path(tmp).rglob("project.json")]
            else:
                found = [src] if (src / "project.json").is_file() else []
            if len(found) != 1:
                raise StepFailed(
                    f"{src}: expected one project folder with project.json"
                )
            folder = found[0]
            meta = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            pid = meta["id"]
            versions = meta.get("rules_versions") or []
            if not versions:
                raise StepFailed(f"{pid}: the project has no committed rules")
            dest = root / pid
            if _kept(s, pid):
                # 2026-12-19: this work folder already ran and published the bill;
                # it is not run again (delete runs.json to run every bill again).
                say(f"Project {pid}: already run and published here; kept.")
                ids.append(pid)
                continue
            _remove(dest)
            shutil.copytree(folder, dest, ignore=shutil.ignore_patterns("runs"))
        meta["published_run_id"] = None
        meta["archived_run_ids"] = []
        if pid in s.titles:
            meta["title"] = s.titles[pid]
        if s.statewide:
            meta["label"] = "Florida statewide"
        (dest / "project.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )
        rules = dest / versions[-1]["file"]
        if not rules.is_file():
            raise StepFailed(f"{pid}: its committed rules file {rules} is missing")
        ids.append(pid)
        say(f"Project {pid}: '{meta['title']}', rules {versions[-1]['version']}")
    say(f"Step 5 OK: {len(ids)} projects in {root}.")
    return ids


def _kept(s: Settings, pid: str) -> dict[str, Any] | None:
    """The record of this bill's finished run in <work>/runs.json, when the project
    in the workspace still has that run published; else None."""
    run = (_read_json(s.work / "runs.json", {}).get("runs") or {}).get(pid)
    meta = _read_json(s.workspace / "projects" / pid / "project.json", {})
    if run and run.get("run_id") and meta.get("published_run_id") == run["run_id"]:
        return dict(run)
    return None


def _remove(folder: Path) -> None:
    """Delete folder (a project left by an earlier run); a late write by a finished
    job can recreate a subfolder while it is deleted, so it is tried a few times
    (2026-12-04: a rerun of step 5 met an empty leftover folder)."""
    for _ in range(5):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(1)
    raise StepFailed(
        f"could not delete {folder}; close any program using it and run this step again"
    )


# ---------------------------------------------------------------- step 6: run


def _api(s: Settings, method: str, path: str, body: Any = None) -> tuple[int, Any]:
    """One call to the API this run started on 127.0.0.1, through the engine's HTTP
    guard (b2p.transport): loopback only, no redirect."""
    from b2p.transport import Guard, open_url

    url = f"http://127.0.0.1:{s.port}/api{path}"
    data = None if body is None else json.dumps(body).encode()
    headers = {
        "Host": "127.0.0.1",
        "X-B2P-Client": "app",
        "Content-Type": "application/json",
    }
    guard = Guard(url, None, 1 << 30, allow_local=True)
    try:
        with open_url(
            url,
            headers,
            True,
            60.0,
            guard,
            data=data,
            method=method,
            follow_redirects=False,
        ) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"null")


def _poll(s: Settings, path: str) -> tuple[int, Any]:
    """A GET that is tried again when the API is slow to answer (it shares the
    machine with the run), so one late answer does not stop a long run (2026-12-19)."""
    from b2p.transport import DownloadError

    for i in range(10):
        try:
            return _api(s, "GET", path)
        except (OSError, ValueError, DownloadError) as err:  # late, reset or cut
            say(f"The API did not answer ({type(err).__name__}); trying again...")
            time.sleep(30 * (i + 1))
    return _api(s, "GET", path)


def fitted_counties() -> list[int]:
    """The DOR counties that have a fitted file in validation/fitted."""
    from b2p.fetch_scope import county_no

    names = (REPO / "validation" / "fitted").glob("*.json")
    return sorted({county_no(p.name.split("-", 1)[0]) for p in names})


def run_projects(s: Settings, ids: Sequence[str] | None = None) -> dict[str, Any]:
    """Step 6: start the API on this machine only, run each project on every fitted
    county (the first project also runs the five benchmarks), wait for the run, its
    sweep, lever points and clause levels, then publish each run."""
    left = dirty_files()
    if left:
        raise StepFailed(
            "The repository has uncommitted files, so the runs could not be "
            "published. Run step 4 again, and keep this notebook outside the "
            "repository folder:\n" + "\n".join(left)
        )
    ids = list(
        ids
        or sorted(
            p.name
            for p in (s.workspace / "projects").iterdir()
            if (p / "project.json").is_file()
        )
    )
    counties = [co for co in fitted_counties() if co in s.wanted()]
    if not counties:
        raise StepFailed("no fitted county; run steps 3 and 4 first")
    carrier = s.benchmarks_with or ids[0]
    env = s.env() | {
        "B2P_WORKSPACE": str(s.workspace),
        "B2P_API_COUNTIES": ",".join(map(str, counties)),
        "B2P_API_ENV_FILE": "/nonexistent",  # no AI reader is needed for a run
    }
    # The run child's memory cap is 6,186 MB by default (b2p_api.app RUN_MEM_MB, sized
    # for an 8 GB laptop). A larger server gets three quarters of its memory, so a big
    # county is not stopped; the cap only limits, it never changes a number.
    phys_mb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20
    env.setdefault("B2P_CHILD_MEM_MB", str(max(6186, phys_mb * 3 // 4)))
    # One county per chunk (2026-12-19): a chunk's lots are all in memory at once, and
    # a bill with the five benchmarks took about 39 KB per parcel (measured on Clay,
    # Leon and Liberty), so four large counties together pass the cap above on a 64 GB
    # server while the largest county alone (Broward, 766,819 parcels) does not. The
    # results are the same at any size; the run's manifest records the size it used.
    env.setdefault("B2P_COUNTIES_PER_CHUNK", "1")
    # The fit's larger DuckDB share (Settings.env) is not for the runs: the run child
    # keeps the engine's own cap unless the person set one (2026-12-06, Broward).
    if "B2P_DUCKDB_MEMORY_LIMIT" not in os.environ:
        env.pop("B2P_DUCKDB_MEMORY_LIMIT", None)
    # The lever points job has a wall limit sized for one county (b2p_api.evaluate
    # LEVERS_TIME_S, 1,800 s); one run here holds every county, so it gets that much
    # per county (2026-12-19). The limit only stops a stuck worker.
    env.setdefault("B2P_LEVERS_TIME_S", str(1800 * max(1, len(counties))))
    log = (_logs(s) / "6-api.log").open("w", encoding="utf-8")
    api = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [PY, "-m", "b2p_api.app", "serve", "--port", str(s.port)],
        cwd=REPO,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    results: dict[str, Any] = {"counties": counties, "runs": {}, "failed": {}}
    before = _read_json(s.work / "runs.json", {})
    for pid in ids:  # bills this work folder already ran on the same counties
        kept = _kept(s, pid) if before.get("counties") == counties else None
        if kept:
            results["runs"][pid] = kept
            say(f"{pid}: already run and published ({kept['run_id'][:12]}); kept.")
    try:
        _wait_api(s, api)
        for pid in ids:
            if pid in results["runs"]:
                continue
            try:
                results["runs"][pid] = _run_one(
                    s, pid, counties, list(BENCHMARKS) if pid == carrier else []
                )
            except StepFailed as err:  # 2026-12-03: the next project still runs
                results["failed"][pid] = str(err)
                say(f"{pid}: FAILED, the next project goes on: {str(err)[:300]}")
            # 2026-12-19: written after every bill, so a run that is stopped later
            # (the machine, the notebook) keeps the bills it already published.
            _write_json(s.work / "runs.json", results)
    finally:
        api.terminate()
        try:
            api.wait(30)
        except subprocess.TimeoutExpired:
            api.kill()
        log.close()
    _write_json(s.work / "runs.json", results)
    if not results["runs"]:
        raise StepFailed(
            "No project run was published:\n"
            + "\n".join(f"- {k}: {v}" for k, v in results["failed"].items())
        )
    # 2026-12-06 (team lead, after a Broward test printed "Step 6 OK" with one bill
    # failed): a step that did not make every result stops, so a run that ends with
    # no STOPPED message has every bill on every fitted county, benchmarks included.
    missing = problems(s.work)
    if missing:
        raise StepFailed(
            f"Step 6 NOT COMPLETE: {len(results['runs'])} of {len(ids)} bills ran.\n"
            + "\n".join(f"- {m}" for m in missing)
            + "\nThe finished bills are kept. Run step 7 to write them, then send the "
            "zip and this message to the Bill2Parcel team."
        )
    say(
        f"Step 6 OK: all {len(ids)} bills (and the five benchmarks) made and "
        f"published on {len(counties)} counties."
    )
    return results


def problems(work: Path) -> list[str]:
    """What step 6 did not make, from runs.json: each failed bill with its reason,
    and the five benchmarks when the bill that carries them did not run."""
    runs = _read_json(work / "runs.json", {})
    out = [f"{pid} failed: {why}" for pid, why in runs.get("failed", {}).items()]
    memory = any("memory" in why for why in runs.get("failed", {}).values())
    if runs and not any(r.get("benchmarks") for r in runs.get("runs", {}).values()):
        out.append("the five benchmarks were not made (they run with the first bill)")
    if memory:
        gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
        out.append(
            f"this machine has {gb:.0f} GB of memory, too little for this county; "
            "a server with more memory is needed"
        )
    return out


def _wait_api(s: Settings, api: subprocess.Popen[bytes]) -> None:
    for i in range(1800):  # up to 30 minutes; a statewide start reads more data
        if i and i % 120 == 0:
            say(f"Still starting the API ({i // 60} min)...")
        if api.poll() is not None:
            raise StepFailed(f"The API stopped:\n{_tail(_logs(s) / '6-api.log')}")
        try:
            code, _ = _api(s, "GET", "/projects")
            if code == 200:
                say(f"API ready on 127.0.0.1:{s.port} (this machine only).")
                return
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        time.sleep(1)
    raise StepFailed(f"The API did not start:\n{_tail(_logs(s) / '6-api.log')}")


def _run_one(s: Settings, pid: str, counties: list[int], bench: list[str]) -> Any:
    say(
        f"{pid}: run on {len(counties)} counties"
        + (f" with the {len(bench)} benchmarks" if bench else "")
    )
    code, job = _api(
        s, "POST", f"/projects/{pid}/runs", {"counties": counties, "benchmarks": bench}
    )
    if code != 202:
        raise StepFailed(f"{pid}: the run was refused ({code}): {json.dumps(job)}")
    t0, last = time.perf_counter(), ""
    while True:
        code, jobs = _poll(s, f"/jobs?project_id={pid}")
        mine = [j for j in jobs if j["submitted_at"] >= job["submitted_at"]]
        line = ", ".join(f"{j['kind']} {j['state']}" for j in mine)
        if line != last or int(time.perf_counter() - t0) % 600 < s.poll_s:
            say(f"{pid}: {line} ({(time.perf_counter() - t0) / 60:.0f} min)")
            last = line
        failed = [j for j in mine if j["state"] in ("failed", "cancelled")]
        if failed:
            err = failed[0].get("error") or {}
            raise StepFailed(
                f"{pid}: {failed[0]['kind']} {failed[0]['state']}: "
                f"{err.get('reason')} {err.get('items')}"
            )
        if not any(j["state"] in ACTIVE for j in mine):
            break
        time.sleep(s.poll_s)
    run = next(j for j in mine if j["id"] == job["id"])
    run_id = (run.get("result") or {}).get("run_id")
    if not run_id:
        raise StepFailed(f"{pid}: the run finished without a run id: {run}")
    code, body = _api(s, "POST", f"/projects/{pid}/runs/{run_id}/publish")
    if code != 200 or body.get("status") != "published":
        raise StepFailed(f"{pid}: publish refused ({code}): {json.dumps(body)}")
    minutes = round((time.perf_counter() - t0) / 60, 1)
    say(f"{pid}: run {run_id[:12]} published ({minutes} min)")
    return {
        "run_id": run_id,
        "minutes": minutes,
        "benchmarks": bench,
        "jobs": [{k: j.get(k) for k in ("kind", "state", "result")} for j in mine],
    }


# ---------------------------------------------------------------- step 7: JSON


def write_json(s: Settings) -> Path:
    """Step 7: write the JSON folder of the published runs (what the public site
    reads) and zip it for the Bill2Parcel team."""
    out = s.work / "publish"
    if not b2p(
        s, ["publish", "--workspace", str(s.workspace), "--out", str(out)], "7-publish"
    ):
        raise StepFailed(f"publish refused:\n{_tail(_logs(s) / '7-publish.log')}")
    files = [p for p in out.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files)
    summary = {
        "made": dt.datetime.now().isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD").strip(),
        "branch": git("branch", "--show-current").strip(),
        "files": len(files),
        "bytes": size,
        "runs": _read_json(s.work / "runs.json", {}),
        "refused_counties": _read_json(s.work / "refused_counties.json", {}),
        "not_made": problems(s.work),  # empty when every result was made
    }
    _write_json(s.work / "summary.json", summary)
    bundle = s.work / "statewide-server-fit.bundle"
    bundle.unlink(missing_ok=True)
    # The commit of step 4 (fitted files and data.lock), so the team can add it to
    # the repository; just the new commits when main is here, else the whole branch.
    has_main = bool(git("branch", "--list", "main").strip())
    try:
        git("bundle", "create", str(bundle), s.branch, *(["^main"] if has_main else []))
    except StepFailed:
        say("No new commit on the branch to bundle (the fit is already on main).")
    tables = results_tables(out, s.work, s.titles, s.workspace)
    zpath = s.work / "bill2parcel-statewide-json.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, Path("publish") / p.relative_to(out))
        z.write(s.work / "summary.json", "summary.json")
        for path in tables:
            z.write(path, path.name)
        if bundle.is_file():
            z.write(bundle, bundle.name)
        refused = s.work / "refused_counties.json"
        if refused.is_file():
            z.write(refused, "refused_counties.json")
    missing = summary["not_made"]
    if missing:
        print(
            "\n" + "=" * 70 + "\nNOT COMPLETE: the zip holds only part of the "
            "results.\n" + "\n".join(f"- {m}" for m in missing) + "\n" + "=" * 70
        )
        say(f"Send this file AND the message above to the Bill2Parcel team: {zpath}")
    else:
        say(f"Step 7 OK: {len(files)} JSON files ({size / 1e6:.1f} MB) in {out}.")
        say("COMPLETE: every bill and the five benchmarks on every fitted county.")
        left_out = summary["refused_counties"]
        if left_out:
            names = ", ".join(str(v.get("county")) for v in left_out.values())
            say(
                f"LEFT OUT of the fit: {len(left_out)} counties ({names}); they have "
                "no results. The reasons are in refused_counties.json."
            )
        say(f"Send this one file to the Bill2Parcel team: {zpath}")
    return zpath


RESULTS_README = """Bill2Parcel statewide results

results_by_county.csv: one row per bill, scenario and county (scenario: the bill's own
project id, or one of the five benchmarks the first bill also runs). extra_homes_5yr_*
is the change in expected permitted homes (units and ADUs) over five years under the
bill against today's rules: the median and the 10th and 90th percentiles of the
model's draws.
A county the fit left out has status "left out" and the reason; it has no numbers.
A bill whose run failed has status "run failed" and the reason; it has no numbers.
note (both tables): when a 0 is not a measured effect (the bill reaches no model
input, or the model gives no response), when a headline is the demand ceiling minus
today rather than what the parcels could supply, and when a place is below today only
because the county demand ceiling shares the capped total across places.
summary.json "not_made" lists everything the run did not make (empty: complete).
results_by_place.csv: the same per city (Census place) and unincorporated area.
publish/: the JSON the public website reads (do not edit). summary.json: the run
facts. refused_counties.json: the counties left out and why.
statewide-server-fit.bundle: the git commit of the fitted files (for the team).
Values marked estimate in the model (zoning, fees or rents a county lacks) are
labelled in the run files; see MODEL_AND_ASSUMPTIONS.md in the repository.
Live Local bills outside Alachua: the "highest density allowed" lookup and the
set-aside rent cap exist for Alachua only, so there those rules are not applied and
the set-aside is not modelled (each run names the counties under rule_flags). Their
results there are a floor for the density rules and an upper bound for the set-aside.
Transit: a county with no transit stop in or within 805 m of its box has no stop
file, so its lots read "no transit-ntad data"; there it means that no stop was found.
"""


NOT_MODELLED = (
    "not modelled: none of the {n} approved clauses of this bill changes a model "
    "input, so 0 is not a measured effect"
)
NO_RESPONSE_FLOOR = (
    "no change modelled, not a measured zero: the builder response is at its floor "
    "(0), so rules that only change costs (fees, parking, rents) move no homes, and "
    "rules that change what is allowed found no parcel to act on here (beta_sweep.json "
    "shows the change at higher builder responses)"
)
NO_RESPONSE = (
    "no change modelled, not a measured zero: no parcel here meets this scenario's "
    "conditions"
)
PLACE_BELOW_CEILING = (
    "below today only because the county demand ceiling caps the bill's total and "
    "shares it across places (docs/method.md sections 21 and 24); the bill does not "
    "remove homes here"
)


def _scenario_notes(
    publish: Path, run_id: str, manifest: Path | None
) -> dict[str, dict[str, Any]]:
    """Per scenario of one published run: its demand-limited label (the state row's
    "demand-limited: ..." label), whether the builder response is at its floor, and
    the approved-clause count when no approved clause is simulated (manifest
    rules_simulated, as the API's not_modeled_of reads it)."""
    out: dict[str, dict[str, Any]] = {}
    run = _read_json(publish / "runs" / run_id / "run.json", {})
    for f in run.get("figures", []):
        if f.get("level") != "state" or f.get("scenario") == "today":
            continue
        labels = [str(x) for x in f.get("labels") or []]
        out[f["scenario"]] = {
            "demand": next((x for x in labels if x.startswith("demand-limited")), ""),
            "floor": "builder_response_at_floor" in (f.get("badges") or []),
            "not_modelled": 0,
        }
    rules = _read_json(manifest, {}).get("rules_simulated", {}) if manifest else {}
    for scen, r in rules.items():
        approved = set(r.get("approved") or [])
        skipped = {str(c.get("id")) for c in r.get("not_simulated") or []}
        if approved and approved <= skipped:
            out.setdefault(scen, {"demand": "", "floor": False})
            out[scen]["not_modelled"] = len(approved)
    return out


def _county_note(c: dict[str, Any], info: dict[str, Any]) -> str:
    """The plain note of one county row (2026-12-06, after a Clay review: a bare 0.0
    read as "no effect", and a capped headline read as supply)."""
    if info.get("not_modelled"):
        return NOT_MODELLED.format(n=info["not_modelled"])
    band = c.get("county") or {}
    if all(band.get(b) == 0 for b in ("median", "p10", "p90")):
        return NO_RESPONSE_FLOOR if info.get("floor") else NO_RESPONSE
    return str(info.get("demand") or "")


def results_tables(
    publish: Path,
    work: Path,
    titles: dict[str, str] | None = None,
    workspace: Path | None = None,
) -> list[Path]:
    """Write results_by_county.csv, results_by_place.csv and README.txt from the
    published runs (publish/bills.json and each run's places_unit.json and run.json)
    and refused_counties.json, for reading in a spreadsheet (2026-12-03). The note
    column says when a 0 is not a measured effect, when a headline is the demand
    ceiling minus today, and when a place is below today only because of that
    ceiling (2026-12-06); workspace gives the run manifests (clauses simulated)."""
    import csv

    bills = _read_json(publish / "bills.json", {}).get("bills", [])
    refused = _read_json(work / "refused_counties.json", {})
    by_county = work / "results_by_county.csv"
    by_place = work / "results_by_place.csv"
    band = ("median", "p10", "p90")
    with (
        by_county.open("w", newline="", encoding="utf-8") as fc,
        by_place.open("w", newline="", encoding="utf-8") as fp,
    ):
        wc, wp = csv.writer(fc), csv.writer(fp)
        wc.writerow(["bill", "scenario", "county_fips", "county", "status",
                     *(f"extra_homes_5yr_{b}" for b in band),
                     *(f"unincorporated_{b}" for b in band),
                     *(f"new_plat_{b}" for b in band), "run_id", "reason",
                     "note"])  # fmt: skip
        wp.writerow(["bill", "scenario", "county_fips", "county", "place_geoid",
                     "place", *(f"extra_homes_5yr_{b}" for b in band),
                     "run_id", "note"])  # fmt: skip
        for bill in bills:
            title, run_id = bill.get("title", ""), bill.get("run_id", "")
            pid = str(bill.get("project_id", ""))
            manifest = (workspace / "projects" / pid / "runs" / run_id / "manifest.json"
                        if workspace and pid and run_id else None)  # fmt: skip
            notes = _scenario_notes(publish, run_id, manifest)
            unit = _read_json(publish / "runs" / run_id / "places_unit.json", {})
            for c in unit.get("counties", []):
                fips = c["county_fips"]
                name = name_of(_county_no(fips))
                nums = [(c.get(k) or {}).get(b, "")
                        for k in ("county", "unincorporated", "new_plat")
                        for b in band]  # fmt: skip
                scen = c.get("scenario", "")
                info = notes.get(scen, {})
                wc.writerow([title, scen, fips, name, "fitted", *nums, run_id, "",
                             _county_note(c, info)])  # fmt: skip
                for pl in c.get("places", []):
                    below = info.get("demand") and (pl.get("median") or 0) < 0
                    wp.writerow([title, scen, fips, name, pl["place"],
                                 pl.get("name", ""),
                                 *(pl.get(b, "") for b in band), run_id,
                                 PLACE_BELOW_CEILING if below else ""])  # fmt: skip
            for co, item in sorted(refused.items(), key=lambda x: int(x[0])):
                wc.writerow([title, "", fips_of(int(co)), item["county"], "left out",
                             *[""] * 9, run_id, item["reason"], ""])  # fmt: skip
        # 2026-12-06: a bill whose run failed has a row per county saying so, so a
        # missing bill is never silent in the tables.
        runs = _read_json(work / "runs.json", {})
        for pid, why in sorted(runs.get("failed", {}).items()):
            for co in runs.get("counties", []):
                wc.writerow([(titles or {}).get(pid, pid), pid, fips_of(int(co)),
                             name_of(int(co)), "run failed", *[""] * 9, "",
                             why, ""])  # fmt: skip
    readme = work / "README.txt"
    readme.write_text(RESULTS_README, encoding="utf-8")
    return [by_county, by_place, readme]


def _newest(folder: Path, fips: str) -> Path:
    """The newest fitted file of a county in folder (a file left by an older run of
    other code has another sha and is older)."""
    return max(folder.glob(f"{fips}-*.json"), key=lambda p: p.stat().st_mtime_ns)


def _county_no(fips: str) -> int:
    from b2p.fetch_scope import county_no

    return county_no(fips)


# ---------------------------------------------------------------- command line


def step(fn: Callable[[Settings], Any], s: Settings) -> Any:
    """Run one step for the notebook: a stop prints its reason plainly, then raises."""
    say(f"=== {fn.__name__} ===")
    try:
        return fn(s)
    except StepFailed as err:
        print("\n" + "=" * 70 + f"\nSTOPPED at {fn.__name__}:\n{err}\n" + "=" * 70)
        raise StepFailed(f"{fn.__name__} stopped; read the message above") from None


STEPS = (
    "check",
    "download",
    "fit",
    "save_fit",
    "add_projects",
    "run_projects",
    "write_json",
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=REPO / "data")
    ap.add_argument("--project", type=Path, action="append", default=[])
    ap.add_argument(
        "--counties", default="", help="DOR numbers, e.g. 11,1; default all"
    )
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--git-name", default="")
    ap.add_argument("--git-email", default="")
    ap.add_argument("steps", nargs="+", choices=(*STEPS, "all"))
    a = ap.parse_args(argv)
    counties = [int(x) for x in a.counties.split(",") if x.strip()] or None
    s = Settings(
        work=a.work.resolve(),
        data=a.data.resolve(),
        projects=a.project,
        counties=counties,
        statewide=counties != [11],  # Alachua alone needs no statewide unlock
        download=not a.no_download,
        git_name=a.git_name,
        git_email=a.git_email,
    )
    steps = STEPS if "all" in a.steps else a.steps
    try:
        for name in steps:
            say(f"=== {name} ===")
            globals()[name](s)
    except StepFailed as err:
        say(f"STOPPED: {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
