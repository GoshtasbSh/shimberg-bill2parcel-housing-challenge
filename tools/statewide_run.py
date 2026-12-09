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
        return max(1, min((os.cpu_count() or 2) // 2, int(ram_gb // 3)))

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
    s.data.mkdir(parents=True, exist_ok=True)
    # 2026-12-08 fix: the data folder holds the downloads and the store, so its disk
    # is the one that fills (the work folder may be on another disk)
    free = shutil.disk_usage(s.data).free / 1e9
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
    elif s.download and (cloud := _online_only(gdb)):  # step 2 alone reads it
        problems.append(
            f"{len(cloud)} files of {gdb} are online-only cloud placeholders "
            f"(for example {cloud[0]}); make the folder available offline in "
            "Dropbox, OneDrive or iCloud, or copy it to a plain local folder, "
            "then rerun"
        )
    elif s.download:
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
        "free_disk_gb (data folder)": round(free, 1),
        "free_disk_gb (work folder)": round(shutil.disk_usage(s.work).free / 1e9, 1),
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


SF_DATALESS = 0x40000000  # macOS st_flags bit of a cloud file whose bytes are not local


def _online_only(gdb: Path) -> list[str]:
    """Names of the files in the geodatabase that a cloud drive keeps online only
    (macOS 'dataless'). GDAL reads them as empty and stops with a bare
    'filegdbtable.cpp' error, so step 1 names them instead. Empty off macOS."""
    return sorted(
        f.name
        for f in gdb.iterdir()
        if getattr(f.stat(follow_symlinks=True), "st_flags", 0) & SF_DATALESS
    )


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
    if s.download:
        scope = ["--counties", ",".join(map(str, s.wanted()))] if s.counties else []
        say("Downloading every layer (this is the longest wait of the data step)...")
        ok = b2p(s, ["data", "fetch", "--all", "--allow-large", *scope], "2-fetch")
        failed = fetch_failures(_logs(s) / "2-fetch.log")
        if not ok and not failed:
            raise StepFailed(
                "The download stopped. Last lines of the log "
                f"{_logs(s) / '2-fetch.log'}:\n{_tail(_logs(s) / '2-fetch.log')}"
            )
        if _store_failed(_logs(s) / "2-fetch.log"):
            # the fetch rebuilds the store; an old store must not stand in for it
            say("Building the parcel store again (it failed after the download)...")
            if not b2p(s, ["data", "build-store"], "2-build-store"):
                log_path = _logs(s) / "2-build-store.log"
                raise StepFailed(f"build-store failed:\n{_tail(log_path)}")
        expected, retry = _sort_failures(s, failed)
        still: dict[str, str] = {}
        for layer in sorted(retry):
            say(f"Trying {layer} once more on its own...")
            log = f"2-fetch-{layer}"
            args = ["data", "fetch", layer, "--allow-large", *scope]
            if not b2p(s, args, log) or _store_failed(_logs(s) / f"{log}.log"):
                why = fetch_failures(_logs(s) / f"{log}.log").get(layer)
                still[layer] = why or _last_error(_logs(s) / f"{log}.log")
        _write_json(
            s.work / "download_report.json",
            {"expected_missing": expected, "failed": still},
        )
        for layer, why in sorted(expected.items()):
            say(f"Not downloaded, as expected: {layer} ({why})")
        if still:
            lines = [f"- {k}: {v}" for k, v in sorted(still.items())]
            gdb = s.data / "Parcels.gdb"
            if "parcels-fgio" in still and gdb.is_dir() and _online_only(gdb):
                lines.append(
                    f"- {gdb} has online-only cloud files again: make it available "
                    "offline (or copy it to a plain local folder), then rerun"
                )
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
        raise StepFailed(f"data verify failed:\n{_tail(_logs(s) / '2-verify.log')}")
    b2p(s, ["data", "status"], "2-status")
    counts = parcel_counts(s)
    _write_json(s.work / "parcel_counts.json", counts)
    missing = [co for co in s.wanted() if not counts.get(str(co))]
    say(f"Parcels in the store: {sum(counts.values()):,} in {len(counts)} counties.")
    if missing:
        say(
            "No parcels with DOR attributes for: "
            + ", ".join(f"{co} {name_of(co)}" for co in missing)
            + ". Step 3 lists them in refused_counties.json; tell the team."
        )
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


# A layer problem line of `b2p data fetch`: "fetch failed: ..." or "manual steps
# needed: ..." (registry.MANUAL). 2026-12-08 fix: a manual-steps layer (for example
# the DOR portal moved its folders) was not read, so step 2 said OK without it.
def _store_failed(log: Path) -> bool:
    """True when a fetch log shows the store rebuild after the fetch failed."""
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(x.startswith("b2p data build-store:") for x in text.splitlines())


_FAILED = re.compile(
    r"^([a-z0-9][a-z0-9-]*): ((?:fetch failed|manual steps needed): .*)$"
)


def fetch_failures(log: Path) -> dict[str, str]:
    """Layer id -> reason, for every 'fetch failed' or 'manual steps needed' line
    of a b2p data fetch log."""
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
            # parcels with DOR attributes (nal-dor) only: a county whose polygons
            # loaded but whose NAL file is missing counts as none (2026-12-08 fix)
            "SELECT co_no, count(use_code) FROM parcels GROUP BY co_no ORDER BY co_no"
        ).fetchall()
    finally:
        con.close()
    return {str(int(co)): int(n) for co, n in rows if n}


# ---------------------------------------------------------------- step 3: fit


def fit(s: Settings) -> dict[str, Any]:
    """Step 3: fit every county with parcels (fit-year pairs, stage 1, pool, stage 2,
    shrink). A county the fit refuses is left out and listed with its reason."""
    counts = _read_json(s.work / "parcel_counts.json", None) or parcel_counts(s)
    counties = [co for co in s.wanted() if counts.get(str(co))]
    # 2026-12-08 fix: a county with no parcels is listed, never dropped silently
    refused: dict[str, str] = {
        str(co): "no parcels with DOR attributes in the parcel store (step 2)"
        for co in s.wanted()
        if not counts.get(str(co))
    }
    (s.work / "fit_result.json").unlink(missing_ok=True)  # step 4 needs this run's
    pairs_dir, stage1 = s.work / "pairs", s.work / "stage1"
    first_last = (
        ["--first", str(s.years[0]), "--last", str(s.years[1])] if s.years else []
    )
    years = ["--years", f"{s.years[0]}-{s.years[1]}"] if s.years else []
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
        for old in stage1.glob(f"{fips}-*.json"):
            if not _usable(old):  # made by older code (another label): fit again
                say(f"({i}/{len(counties)}) {label}: old stage 1 file, fitting again")
                old.unlink()
        if not list(stage1.glob(f"{fips}-*.json")):
            t0 = time.perf_counter()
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
    say(f"{workers} counties are fitted at a time.")
    with ThreadPoolExecutor(max_workers=workers) as ex:
        outcome = list(
            ex.map(lambda a: stage_one(*a), enumerate(counties, 1))
        )  # one subprocess per county, so threads are enough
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
    result = {"fitted": passed, "refused": refused, "files": fitted}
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
    # 2026-12-08 fix: only the files of a finished step 3, each one the engine of
    # this checkout accepts (a step 3 stopped while writing leaves a part of them)
    done = _read_json(s.work / "fit_result.json", {})
    bad = [p.name for p in final if not _usable(p)]
    if sorted(done.get("files", [])) != [p.name for p in final] or bad:
        raise StepFailed(
            "The fitted files in <work>/final are not those of a finished step 3"
            + (f" ({', '.join(bad)} refused)" if bad else "")
            + ". Run step 3 again, then this step."
        )
    _switch_branch(s.branch)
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
    """True when git has both user.name and user.email (a commit needs both)."""
    for key in ("user.name", "user.email"):
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "config", "--get", key],  # noqa: S607 - git from PATH
            cwd=REPO,
            capture_output=True,
            check=False,
        )
        if done.returncode != 0 or not done.stdout.strip():
            return False
    return True


def _switch_branch(branch: str) -> None:
    """Go to the fit branch on the code that made the fit (this HEAD). 2026-12-08
    fix: an existing branch of an earlier run carried older code; now it moves to
    this HEAD when it is behind it, else it is kept under a dated name, never lost."""
    if git("branch", "--show-current").strip() == branch:
        return
    if git("branch", "--list", branch).strip():
        behind = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "merge-base", "--is-ancestor", branch, "HEAD"],  # noqa: S607
            cwd=REPO,
            capture_output=True,
            check=False,
        )
        if behind.returncode != 0:
            keep = f"{branch}-old-{dt.datetime.now():%Y%m%d-%H%M%S}"
            git("branch", "-m", branch, keep)
            say(f"The old branch {branch} is kept as {keep}.")
    git("switch", "-C", branch)


# ---------------------------------------------------------------- step 5: projects


def add_projects(s: Settings) -> list[str]:
    """Step 5: unpack each bill project into the workspace, without old runs. A bill
    already run and published on this commit with the same rules is kept (2026-12-08
    fix: a second Run All deleted finished bills). A project folder of an earlier test
    that is not one of these bills is set aside, so it is neither run nor published."""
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
            rules_new = (folder / versions[-1]["file"]).read_bytes()
            kept = _published_on_head(dest, rules_new)
            if kept:
                meta = json.loads((dest / "project.json").read_text(encoding="utf-8"))
                say(f"Project {pid}: run {kept[:12]} published on this commit; kept")
            else:
                _remove(dest)
                shutil.copytree(folder, dest, ignore=shutil.ignore_patterns("runs"))
        if not kept:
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
    from b2p.io import move_dir_new

    aside = s.workspace / "set-aside"
    for other in sorted(p for p in root.iterdir() if p.is_dir() and p.name not in ids):
        aside.mkdir(parents=True, exist_ok=True)
        target = aside / f"{other.name}-{dt.datetime.now():%Y%m%d-%H%M%S}"
        move_dir_new(other, target)
        say(f"Set aside an old project not in the settings: {other.name} -> {target}")
    _write_json(s.work / "projects.json", ids)
    say(f"Step 5 OK: {len(ids)} projects in {root}.")
    return ids


def _published_on_head(dest: Path, rules: bytes) -> str | None:
    """The published run id of an unpacked project when that run was made on this
    commit (clean tree) with the same committed rules file; else None."""
    meta = _read_json(dest / "project.json", {})
    rid = meta.get("published_run_id")
    versions = meta.get("rules_versions") or []
    if not rid or not versions:
        return None
    try:
        same = (dest / versions[-1]["file"]).read_bytes() == rules
    except OSError:
        return None
    man = _read_json(dest / "runs" / str(rid) / "manifest.json", {})
    head = git("rev-parse", "HEAD").strip()
    if same and man.get("git_commit") == head and man.get("git_dirty") is False:
        return str(rid)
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


# 2026-12-09: the memory a run needs, for the check before step 6. estimate, measured
# on 2026-12-09 (phys_footprint, the number the API's cap reads) with Clay, Leon and
# Liberty: 2,289 MB for 110,957 parcels x 2 tables (the bill and today), 6,847 MB for
# 110,957 x 7 (the bill, the five benchmarks and today), 4,549 MB for 221,750 x 2
# and 13,180 MB for 221,750 x 7. RUN_BASE_MB + RUN_BYTES_PER_PARCEL_TABLE x parcels x
# tables of the largest county chunk lies above every one (5 % above the largest).
RUN_BASE_MB = 1024  # estimate, see above
RUN_BYTES_PER_PARCEL_TABLE = 8_700  # estimate, see above
# estimate: memory left to the system, the API and the live worker beside a run
RESERVE_MB = 2048
RUN_MEM_MIN_MB = 6186  # b2p_api.app RUN_MEM_MB, the API's own default


def run_cap_mb(phys_mb: int) -> int:
    """The run child's memory cap on a machine of phys_mb MB: all but RESERVE_MB,
    never below the API's own default."""
    return max(RUN_MEM_MIN_MB, phys_mb - RESERVE_MB)


def counties_per_chunk() -> int:
    """simulation_counties_per_chunk of the fitted assumption set the API runs."""
    from b2p.assumptions import load_assumptions
    from b2p.runs import run_settings

    path = REPO / "assumptions" / "fl-2026q3-v2.yaml"
    return run_settings(load_assumptions(path))[1]


def run_memory_mb(counts: dict[str, int], chunk: Sequence[int], tables: int) -> int:
    """The estimated peak memory (MB) of one county chunk of a run with this many
    scenario tables (the bill, its benchmarks and today)."""
    parcels = sum(int(counts.get(str(co), 0)) for co in chunk)
    return RUN_BASE_MB + -(-parcels * tables * RUN_BYTES_PER_PARCEL_TABLE // 2**20)


def memory_problems(
    counts: dict[str, int],
    counties: Sequence[int],
    tables: dict[str, int],
    per_chunk: int,
    cap_mb: int,
) -> list[str]:
    """One line per project whose largest county chunk (the engine's own split: the
    counties in order, per_chunk at a time) needs more than cap_mb; [] when all fit."""
    order = sorted(set(counties))
    chunks = [order[i : i + per_chunk] for i in range(0, len(order), per_chunk)]
    out: list[str] = []
    for pid, n in tables.items():
        need, worst = max((run_memory_mb(counts, c, n), c) for c in chunks)
        if need > cap_mb:
            names = ", ".join(f"{co} {name_of(co)}" for co in worst)
            out.append(
                f"{pid}: the counties {names} need about {need:,} MB of memory in "
                f"one run ({n} scenario tables), more than the {cap_mb:,} MB this "
                f"machine allows (B2P_CHILD_MEM_MB). Use a machine with at least "
                f"{need + RESERVE_MB:,} MB of memory, or fewer counties."
            )
    return out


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
    ids = list(ids or _read_json(s.work / "projects.json", None) or [])
    if not ids:
        raise StepFailed("no bill project; run step 5 first")
    # 2026-12-08 fix: the counties step 3 fitted (fit_result.json), not every file in
    # validation/fitted: an old file of a county not fitted again (Alachua's reference
    # file of older code) made the API refuse every run.
    fitted = _read_json(s.work / "fit_result.json", {}).get("fitted")
    have = set(fitted_counties())
    counties = [co for co in (fitted or []) if co in have and co in s.wanted()]
    if not counties:
        raise StepFailed("no fitted county; run steps 3 and 4 first")
    carrier = s.benchmarks_with or ids[0]
    env = s.env() | {
        "B2P_WORKSPACE": str(s.workspace),
        "B2P_API_COUNTIES": ",".join(map(str, counties)),
        "B2P_API_ENV_FILE": "/nonexistent",  # no AI reader is needed for a run
    }
    # The run child's memory cap is 6,186 MB by default (b2p_api.app RUN_MEM_MB, sized
    # for an 8 GB laptop). Here it is the machine's memory less RESERVE_MB (2026-12-09:
    # three quarters, 12,288 MB on a 16 GB Mac, stopped a 3-county run with the five
    # benchmarks at about 13,200 MB); the cap only limits, it never changes a number.
    phys_mb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20
    env.setdefault("B2P_CHILD_MEM_MB", str(run_cap_mb(phys_mb)))
    # 2026-12-09: a run too big for the cap stops here, before any run, with what
    # it needs, instead of hours later when the cap kills it.
    counts = _read_json(s.work / "parcel_counts.json", None) or parcel_counts(s)
    too_big = memory_problems(
        counts,
        counties,
        {pid: 2 + (len(BENCHMARKS) if pid == carrier else 0) for pid in ids},
        counties_per_chunk(),
        int(env["B2P_CHILD_MEM_MB"]),
    )
    if too_big:
        raise StepFailed("\n".join(too_big))
    # The fit's larger DuckDB share (Settings.env) is not for the runs: the run child
    # keeps the engine's own cap unless the person set one (2026-12-06, Broward).
    if "B2P_DUCKDB_MEMORY_LIMIT" not in os.environ:
        env.pop("B2P_DUCKDB_MEMORY_LIMIT", None)
    s.port = _free_port(s.port)
    log = (_logs(s) / "6-api.log").open("w", encoding="utf-8")
    api = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [PY, "-m", "b2p_api.app", "serve", "--port", str(s.port)],
        cwd=REPO,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    results: dict[str, Any] = {
        "projects": ids,
        "counties": counties,
        "runs": {},
        "failed": {},
        "finished": False,
    }
    (s.work / "runs.json").unlink(missing_ok=True)
    try:
        _wait_api(s, api)
        for pid in ids:
            bench = list(BENCHMARKS) if pid == carrier else []
            done = _done_run(s, pid, counties, bench)
            if done:
                say(f"{pid}: run {done['run_id'][:12]} already published here; kept")
                results["runs"][pid] = done
                continue
            try:
                results["runs"][pid] = _run_one(s, pid, counties, bench)
            except Exception as err:  # noqa: BLE001 - 2026-12-03: the next one runs
                why = str(err) if isinstance(err, StepFailed) else repr(err)
                results["failed"][pid] = why[:1000]
                say(f"{pid}: FAILED, the next project goes on: {why[:300]}")
        results["finished"] = True
    finally:
        api.terminate()
        try:
            api.wait(30)
        except subprocess.TimeoutExpired:
            api.kill()
        log.close()
        # 2026-12-08 fix: written even when the step stops, so step 7 never calls a
        # stopped step 6 COMPLETE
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
    a bill not run, a step 6 that stopped or never ran, and the five benchmarks when
    the bill that carries them did not run."""
    runs = _read_json(work / "runs.json", {})
    if not runs:
        return ["step 6 did not run or did not finish (no runs.json)"]
    out = [f"{pid} failed: {why}" for pid, why in runs.get("failed", {}).items()]
    if runs.get("finished") is False:
        out.append("step 6 stopped before every bill was tried; run step 6 again")
    for pid in runs.get("projects", []):
        if pid not in runs.get("runs", {}) and pid not in runs.get("failed", {}):
            out.append(f"{pid} was not run")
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


def _free_port(first: int) -> int:
    """The first port from first on that nothing on this machine listens on. 2026-12-08
    fix: an API left by an earlier run answered on 8011, so the run used old code."""
    import socket

    for port in range(first, first + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                if port != first:
                    say(f"Port {first} is in use (an old API?); using port {port}.")
                return port
    raise StepFailed(f"no free port from {first} to {first + 49} on 127.0.0.1")


def _done_run(
    s: Settings, pid: str, counties: list[int], bench: list[str]
) -> dict[str, Any] | None:
    """The record of a bill already published on this commit, these counties and
    these benchmarks (a step 6 run again after a stop); None when it must run."""
    dest = s.workspace / "projects" / pid
    meta = _read_json(dest / "project.json", {})
    rid = meta.get("published_run_id")
    if not rid:
        return None
    man = _read_json(dest / "runs" / str(rid) / "manifest.json", {})
    scen = set(man.get("scenarios") or [])
    if (
        man.get("git_commit") == git("rev-parse", "HEAD").strip()
        and man.get("git_dirty") is False
        and sorted(man.get("counties") or []) == sorted(counties)
        and set(bench) <= scen
    ):
        return {"run_id": str(rid), "minutes": 0, "benchmarks": bench, "kept": True}
    return None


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
        code, jobs = _api(s, "GET", f"/jobs?project_id={pid}")
        if code != 200 or not isinstance(jobs, list):
            raise StepFailed(f"{pid}: the job list was refused ({code}): {jobs}"[:500])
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
labelled in the run files; see docs/MODEL_AND_ASSUMPTIONS.md in the repository.
Live Local bills outside Alachua: the "highest density allowed" lookup and the
set-aside rent cap exist for Alachua only, so there those rules are not applied and
the set-aside is not modelled (each run names the counties under rule_flags). Their
results there are a floor for the density rules and an upper bound for the set-aside.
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
    sweep = _read_json(publish / "runs" / run_id / "beta_sweep.json", [])
    # the run's own beta (sweep.json headline_beta, beside the run in the workspace)
    meta = (
        _read_json(manifest.parent.parent / f"{run_id}-sweep" / "sweep.json", {})
        if manifest
        else {}
    )
    beta = meta.get("headline_beta")
    unit = _read_json(publish / "runs" / run_id / "places_unit.json", {})
    n_counties = len(
        {str(c.get("county_fips")) for c in unit.get("counties", [])}
        or {str(p.get("fips")) for p in run.get("places") or []}
    )
    for f in run.get("figures", []):
        if f.get("level") != "state" or f.get("scenario") == "today":
            continue
        labels = [str(x) for x in f.get("labels") or []]
        demand = next((x for x in labels if x.startswith("demand-limited")), "")
        out[f["scenario"]] = {
            "demand": demand,
            "county_demand": _county_demand(sweep, f, demand, n_counties, beta),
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


def _county_demand(
    sweep: list[Any],
    state: dict[str, Any],
    demand: str,
    n_counties: int,
    beta: float | None = None,
) -> dict[str, str]:
    """County fips -> that county's own demand-limited label (empty: not limited).
    2026-12-08 fix: the state label is "binds in any county", so on a run of many
    counties it was put on every county row. Each county's own share is in the
    published beta_sweep.json, at the run's beta: the sweep beta whose state row has
    the run's state median and binding share. A one-county run uses the state label
    (the same number); with no matching sweep row the counties get no label. When
    the run's headline beta is known (sweep.json) it is used, not the median match:
    a capped median can be the same at several betas (review, 2026-12-08)."""
    scen, median = state.get("scenario"), state.get("median")
    rows = [r for r in sweep if isinstance(r, dict) and r.get("scenario") == scen]
    if beta is not None and any(r.get("beta") == beta for r in rows):
        return {
            str(r.get("county_fips")): str(r.get("demand_limited_label") or "")
            for r in rows
            if r.get("level") == "county" and r.get("beta") == beta
        }
    betas = [
        r.get("beta")
        for r in rows
        if r.get("level") == "state"
        and median is not None
        and r.get("median") is not None
        and abs(float(r["median"]) - float(median)) <= 1e-6 * max(1.0, abs(median))
        and bool(r.get("demand_limited")) == bool(demand)
    ]
    if len(set(betas)) == 1:
        return {
            str(r.get("county_fips")): str(r.get("demand_limited_label") or "")
            for r in rows
            if r.get("level") == "county" and r.get("beta") == betas[0]
        }
    if n_counties == 1:
        return {"*": demand}
    return {}


def _county_note(c: dict[str, Any], info: dict[str, Any]) -> str:
    """The plain note of one county row (2026-12-06, after a Clay review: a bare 0.0
    read as "no effect", and a capped headline read as supply)."""
    if info.get("not_modelled"):
        return NOT_MODELLED.format(n=info["not_modelled"])
    band = c.get("county") or {}
    if all(band.get(b) == 0 for b in ("median", "p10", "p90")):
        return NO_RESPONSE_FLOOR if info.get("floor") else NO_RESPONSE
    return _demand_of(info, str(c.get("county_fips", "")))


def _demand_of(info: dict[str, Any], fips: str) -> str:
    """The county's own demand-limited label (see _county_demand)."""
    by = info.get("county_demand") or {}
    return str(by.get(fips, by.get("*", "")))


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
                    below = _demand_of(info, fips) and (pl.get("median") or 0) < 0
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


def _usable(path: Path) -> bool:
    """True when the engine of this checkout accepts a fitted file (its sha, protocol
    and smooth label); a file of older code is refused and must be fitted again."""
    from b2p import fitted

    fips, sha = path.stem.split("-", 1)
    try:
        fitted.load(fips, sha, folder=path.parent, allow_planted=True)
    except Exception:  # noqa: BLE001 - any refusal means: fit it again
        return False
    return True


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
