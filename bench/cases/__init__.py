"""This module defines the named bench cases: real Alachua runs, the synthetic sample
run and the ARCH-2 design scripts copied into bench/cases/arch.

Session V02 made it. Every case runs in a subprocess with this interpreter (no uv
start-up in the timings) inside a temporary folder, so no output lands in the repo.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from bench.runner import Case, Sample

REPO = Path(__file__).resolve().parents[2]
ARCH = Path(__file__).resolve().parent / "arch"
PY = sys.executable
_STAGE = re.compile(r"^(.+): (\d+(?:\.\d+)?) s$")
_CHUNK = re.compile(r"^chunk [^:]+: (.+)$")
NUM = r"(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"


def parse_run_log(text: str) -> dict[str, float]:
    """Return seconds per stage from a b2p run.log; chunk lines are summed per stage."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = _STAGE.match(line.strip())
        if not m:
            continue
        name, secs = m.group(1), float(m.group(2))
        c = _CHUNK.match(name)
        if c:
            name = c.group(1)
        out[name] = out.get(name, 0.0) + secs
    return out


def parse_metrics(text: str, patterns: dict[str, str]) -> dict[str, float]:
    """Return one number per metric (first group of its pattern); raise if absent."""
    out: dict[str, float] = {}
    for name, pat in patterns.items():
        m = re.search(pat, text)
        if not m:
            raise ValueError(f"metric {name} not found in script output")
        out[name] = float(m.group(1))
    return out


def parse_ar1(text: str) -> dict[str, float]:
    """Return the interval pass rates printed by ar1_falsepass.py, per sd and mean."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = re.match(r"\s*([\d.]+) \[(.*)\] AR\.5@0\.75: ([\d.]+)", line)
        if not m:
            continue
        sd = m.group(1)
        for mu, rate in re.findall(r"'([\d.]+):([\d.]+)'", m.group(2)):
            out[f"sd{sd}_mu{mu}"] = float(rate)
        out[f"sd{sd}_ar0.5_at0.75"] = float(m.group(3))
    if not out:
        raise ValueError("no pass rate found in ar1_falsepass output")
    return out


def parse_fit(text: str) -> dict[str, float]:
    """Return fit_bench.py's speeds and its histogram relative errors per beta."""
    out = parse_metrics(
        text,
        {
            "sigmoid_dot_ns_per_atom": rf"ns/atom median {NUM}",
            "hist2_us_per_cell": rf"hist2 eval us/cell {NUM}",
        },
    )
    for b, e0, e2 in re.findall(
        rf"beta {NUM}: rel err mean-bin {NUM}  2nd-order {NUM}", text
    ):
        out[f"beta{b}_relerr_meanbin"] = float(e0)
        out[f"beta{b}_relerr_2nd"] = float(e2)
    return out


def _call(
    cmd: list[str], cwd: Path, env: dict[str, str] | None = None
) -> tuple[float, str]:
    """Run a command; return wall seconds and stdout; raise naming it on failure."""
    t = time.perf_counter()
    p = subprocess.run(  # noqa: S603
        cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    wall = time.perf_counter() - t
    if p.returncode != 0:
        tail = (p.stderr or p.stdout)[-800:]
        raise RuntimeError(
            f"{Path(cmd[1]).name} {' '.join(cmd[2:3])} exited {p.returncode}: {tail}"
        )
    return wall, p.stdout


def _b2p() -> str:
    """Return the b2p console script next to this interpreter."""
    exe = Path(PY).parent / "b2p"
    return str(exe) if exe.exists() else "b2p"


def _data_dir() -> Path:
    """Return B2P_DATA_DIR, else the repo's data folder (as make run does)."""
    env = os.environ.get("B2P_DATA_DIR")
    return Path(env) if env else REPO / "data"


class _Simulate(Case):
    """b2p run simulate into a scratch folder; stages from run.log plus process wall."""

    draws: int | None = None

    def __init__(self) -> None:
        self.last_run: Path | None = None
        self.i = 0

    def data(self, work: Path) -> Path:
        return _data_dir()

    def more_args(self, work: Path) -> list[str]:
        return []

    def run(self, work: Path) -> Sample:
        data = self.data(work)
        out = work / "runs" / str(self.i)
        self.i += 1
        cmd = [_b2p(), "run", "simulate", "--counties", "11", "--out", str(out)]
        if self.draws is not None:
            cmd += ["--draws", str(self.draws)]
        cmd += self.more_args(work)
        env = {**os.environ, "B2P_DATA_DIR": str(data)}
        wall, _ = _call(cmd, REPO, env)
        runs = [p for p in out.iterdir() if p.is_dir() and not p.name.startswith(".")]
        if len(runs) != 1:
            raise RuntimeError(f"expected one run folder, found {len(runs)}")
        stages = parse_run_log((runs[0] / "run.log").read_text(encoding="utf-8"))
        stages["process wall"] = wall
        if self.last_run is not None:
            shutil.rmtree(self.last_run.parent, ignore_errors=True)
        self.last_run = runs[0]
        return Sample(stages)


class AlachuaSimulate(_Simulate):
    """Real Alachua (county 11) simulation with 1,024 draws (A1-3)."""

    name = "alachua_simulate_1024"
    draws = 1024

    def skip_reason(self) -> str | None:
        if not (_data_dir() / "b2p.duckdb").is_file():
            return (
                "SKIPPED: no data store (b2p.duckdb not found under B2P_DATA_DIR): "
                "set B2P_DATA_DIR"
            )
        return None


class AlachuaReproduce(Case):
    """b2p reproduce of the last run the Alachua simulate case wrote."""

    name = "alachua_reproduce"
    needs = ("alachua_simulate_1024",)

    def __init__(self, sim: AlachuaSimulate) -> None:
        self.sim = sim

    def skip_reason(self) -> str | None:
        reason = self.sim.skip_reason()
        if reason is not None:
            return reason
        if self.sim.last_run is None:
            return f"SKIPPED: {self.sim.name} produced no run to reproduce"
        return None

    def run(self, work: Path) -> Sample:
        assert self.sim.last_run is not None  # noqa: S101 (skip_reason checked it)
        env = {**os.environ, "B2P_DATA_DIR": str(_data_dir())}
        wall, _ = _call([_b2p(), "reproduce", str(self.sim.last_run)], REPO, env)
        return Sample({"process wall": wall})


# V21 3b (lead condition 5): the 2.x cases read only a real fitted file (V20's writer,
# validation/fitted/<fips>-<sha>.json with planted false); none is planted here.
FITTED = REPO / "validation" / "fitted"
V2_SET = REPO / "assumptions" / "fl-2026q3-v2.yaml"


def real_fitted_sha(fips: str, folder: Path = FITTED) -> str | None:
    """The sha of the newest real (not planted) fitted file of fips, or None."""
    import json

    found: list[tuple[float, str]] = []
    for p in folder.glob(f"{fips}-*.json"):
        try:
            planted = bool(json.loads(p.read_text(encoding="utf-8")).get("planted"))
        except (OSError, ValueError):
            continue
        if not planted:
            found.append((p.stat().st_mtime, p.stem.split("-", 1)[1]))
    return max(found)[1] if found else None


class AlachuaSimulateV2(_Simulate):
    """Real Alachua 2.x run (the fitted hazard, 1,024 draws): a normal run, which
    pays nothing for the beta sweep (V21 3b)."""

    name = "alachua_simulate_v2"
    draws = 1024

    def __init__(self, fitted_dir: Path = FITTED) -> None:
        super().__init__()
        self.fitted_dir = fitted_dir

    def skip_reason(self) -> str | None:
        if not (_data_dir() / "b2p.duckdb").is_file():
            return (
                "SKIPPED: no data store (b2p.duckdb not found under B2P_DATA_DIR): "
                "set B2P_DATA_DIR"
            )
        if real_fitted_sha("12001", self.fitted_dir) is None:
            return (
                "SKIPPED: no real fitted file for 12001 in validation/fitted (V20's "
                "writer, b2p fit write-fitted)"
            )
        return None

    def more_args(self, work: Path) -> list[str]:
        sha = real_fitted_sha("12001", self.fitted_dir)
        return ["--assumptions", str(V2_SET), "--fitted", f"12001={sha}"]


class AlachuaSweepV2(Case):
    """b2p run sweep of the last run the Alachua 2.x case wrote: the beta sweep
    job's wall (V21 3b, lead decision (c) + (a)); each sample sweeps afresh."""

    name = "alachua_sweep_v2"
    needs = ("alachua_simulate_v2",)

    def __init__(self, sim: AlachuaSimulateV2) -> None:
        self.sim = sim

    def skip_reason(self) -> str | None:
        reason = self.sim.skip_reason()
        if reason is not None:
            return reason
        if self.sim.last_run is None:
            return f"SKIPPED: {self.sim.name} produced no run to sweep"
        return None

    def run(self, work: Path) -> Sample:
        assert self.sim.last_run is not None  # noqa: S101 (skip_reason checked it)
        run = self.sim.last_run
        shutil.rmtree(run.parent / f"{run.name}-sweep", ignore_errors=True)
        env = {**os.environ, "B2P_DATA_DIR": str(_data_dir())}
        wall, _ = _call([_b2p(), "run", "sweep", str(run)], REPO, env)
        return Sample({"process wall": wall})


# V27 (lead GO 2026-11-22): publish of the real Alachua 2.x run the sweep case swept.
PUBLISH_FIXTURE_K = 5  # fixture value only, never the published k (NOT FOUND)


def publish_bytes(out: Path, run_id: str) -> dict[str, float]:
    """Return the byte counts of one published run's site: its run.json, beta sweep
    and place unit (0 when absent), the whole site and the first load (bills.json,
    publish.json and run.json)."""
    from b2p.publish import (
        BILLS_FILE,
        MANIFEST_FILE,
        PLACES_UNIT_FILE,
        RUN_FILE,
        RUNS_DIR,
    )
    from b2p.runs import BETA_SWEEP_FILE

    def size(p: Path) -> float:
        return float(p.stat().st_size) if p.is_file() else 0.0

    run = out / RUNS_DIR / run_id
    head = size(out / BILLS_FILE) + size(out / MANIFEST_FILE)
    return {
        "run_json_bytes": size(run / RUN_FILE),
        "beta_sweep_bytes": size(run / BETA_SWEEP_FILE),
        "places_unit_bytes": size(run / PLACES_UNIT_FILE),
        "site_bytes": float(
            sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
        ),
        "first_load_bytes": head + size(run / RUN_FILE),
    }


class AlachuaPublishV2(Case):
    """b2p publish of the last run the Alachua 2.x case wrote and the sweep case
    swept: the publish wall and the static bytes (RUNBOOK-v2 V27 Bench). The run and
    its sweep are linked into a temp workspace, never copied; k is a fixture."""

    name = "alachua_publish_v2"
    needs = ("alachua_simulate_v2", "alachua_sweep_v2")

    def __init__(self, sim: AlachuaSimulateV2) -> None:
        self.sim = sim

    def skip_reason(self) -> str | None:
        reason = self.sim.skip_reason()
        if reason is not None:
            return reason
        run = self.sim.last_run
        if run is None:
            return f"SKIPPED: {self.sim.name} produced no run to publish"
        if not (run.parent / f"{run.name}-sweep").is_dir():
            return f"SKIPPED: run {run.name} has no beta sweep (run alachua_sweep_v2)"
        return None

    def setup(self, work: Path) -> None:
        assert self.sim.last_run is not None  # noqa: S101 (skip_reason checked it)
        import json

        run = self.sim.last_run
        project = work / "workspace" / "projects" / "bench"
        runs = project / "runs"
        runs.mkdir(parents=True)
        (runs / run.name).symlink_to(run.resolve(), target_is_directory=True)
        sweep = run.parent / f"{run.name}-sweep"
        (runs / sweep.name).symlink_to(sweep.resolve(), target_is_directory=True)
        body = {
            "id": "bench",
            "title": "Bench: real Alachua 2.x run",
            "label": "bench only, fixture k",
            "published_run_id": run.name,
            "archived_run_ids": [],
        }
        (project / "project.json").write_text(json.dumps(body), encoding="utf-8")
        (work / "publish.yaml").write_text(
            f"k: {PUBLISH_FIXTURE_K}\n", encoding="utf-8"
        )

    def run(self, work: Path) -> Sample:
        assert self.sim.last_run is not None  # noqa: S101 (skip_reason checked it)
        out = work / "site"
        cmd = [_b2p(), "publish", "--workspace", str(work / "workspace"),
               "--out", str(out), "--config", str(work / "publish.yaml")]  # fmt: skip
        wall, _ = _call(cmd, REPO)
        return Sample(
            {"process wall": wall}, publish_bytes(out, self.sim.last_run.name)
        )


class SampleSimulate(_Simulate):
    """The synthetic store of make reproduce-sample, simulated with default draws."""

    name = "sample_simulate"

    def setup(self, work: Path) -> None:
        store = REPO / "engine" / "tests" / "synth_store.py"
        _call(
            [
                PY,
                str(store),
                str(work / "data"),
                str(work / "data" / "illustrative.yaml"),
            ],
            REPO,
        )

    def data(self, work: Path) -> Path:
        return work / "data"

    def more_args(self, work: Path) -> list[str]:
        return ["--assumptions", str(work / "data" / "illustrative.yaml")]


_WALK_LINE = re.compile(rf"^(stage|metric) (.+) {NUM}$")


def parse_walknet(text: str) -> Sample:
    """Return the stage seconds and metrics printed by bench/cases/walknet.py."""
    stages: dict[str, float] = {}
    metrics: dict[str, float] = {}
    for line in text.splitlines():
        m = _WALK_LINE.match(line.strip())
        if m:
            (stages if m.group(1) == "stage" else metrics)[m.group(2)] = float(
                m.group(3)
            )
    if not stages:
        raise ValueError("no stage line in walknet.py output")
    return Sample(stages, metrics)


class AlachuaWalknet(Case):
    """V22 walk network stages on real Alachua (bench/cases/walknet.py, one process
    per run): graph build, snaps and class Dijkstra, the D-1.29 boundary pass and the
    whole parcel-joins transit stage, peak RSS as a metric."""

    name = "alachua_walknet"
    LAYERS = ("roads-tiger", "transit-ntad", "parcels-fgio")

    def skip_reason(self) -> str | None:
        from b2p.datalock import layer_dir  # loaded when the case is listed

        data = _data_dir()
        try:
            missing = [
                layer
                for layer in self.LAYERS
                if not (layer_dir(layer, data) / "co_no=11" / "part.parquet").is_file()
            ]
        except (OSError, ValueError) as exc:  # datalock.LockError is a ValueError
            return f"SKIPPED: data folder unreadable ({exc}): set B2P_DATA_DIR"
        if missing:
            return (
                f"SKIPPED: no {', '.join(missing)} data for county 11 under "
                "B2P_DATA_DIR: fetch it or set B2P_DATA_DIR"
            )
        return None

    def run(self, work: Path) -> Sample:
        script = Path(__file__).resolve().parent / "walknet.py"
        env = {**os.environ, "B2P_DATA_DIR": str(_data_dir())}
        _, out = _call([PY, "-I", str(script), str(_data_dir())], work, env)
        return parse_walknet(out)


class HazardEvaluate(Case):
    """V17 hazard evaluator on synthetic atoms (bench/cases/hazard.py, one process per
    run): b2p.hazard.evaluate with the default methods, then the MNL candidate."""

    name = "hazard_evaluate"

    def run(self, work: Path) -> Sample:
        script = Path(__file__).resolve().parent / "hazard.py"
        _, out = _call([PY, "-I", str(script)], work)
        return parse_walknet(out)


Step = tuple[str, list[str], Callable[[str], dict[str, float]] | None]


class ScriptCase(Case):
    """A copied ARCH-2 design script run in a scratch folder; one stage per step."""

    def __init__(self, name: str, files: list[str], steps: list[Step]) -> None:
        self.name = name
        self.files = files
        self.steps = steps

    def setup(self, work: Path) -> None:
        for f in self.files:
            shutil.copy2(ARCH / f, work / Path(f).name)

    def run(self, work: Path) -> Sample:
        stages: dict[str, float] = {}
        metrics: dict[str, float] = {}
        for stage, args, parse in self.steps:
            argv = [a.replace("{work}", str(work)) for a in args]
            wall, out = _call([PY, "-I", *argv], work)
            stages[stage] = wall
            if parse is not None:
                metrics.update(parse(out))
        return Sample(stages, metrics)


def _pat(patterns: dict[str, str]) -> Callable[[str], dict[str, float]]:
    return lambda text: parse_metrics(text, patterns)


def arch_cases() -> list[Case]:
    """Return the cases wrapping the scripts copied from 11-arch/bench."""
    return [
        ScriptCase(
            "arch_store_bench",
            ["store_bench.py"],
            [
                (
                    "build",
                    ["store_bench.py", "build"],
                    _pat(
                        {"parquet_mb": rf"parquet MB {NUM}", "ipc_mb": rf"ipc MB {NUM}"}
                    ),
                ),
                (
                    "pq",
                    ["store_bench.py", "pq"],
                    _pat(
                        {
                            "pq_read_touch_ms": rf"pq read\+touch ms {NUM}",
                            "pq_maxrss_delta_mb": rf"maxRSS delta MB {NUM}",
                        }
                    ),
                ),
                (
                    "ipc",
                    ["store_bench.py", "ipc"],
                    _pat(
                        {
                            "ipc_read_touch_ms": rf"ipc read\+touch ms {NUM}",
                            "ipc_maxrss_delta_mb": rf"maxRSS delta MB {NUM}",
                        }
                    ),
                ),
            ],
        ),
        ScriptCase(
            "arch_fit_bench",
            ["fit_bench.py"],
            [("script", ["fit_bench.py"], parse_fit)],
        ),
        ScriptCase(
            "arch_qa_sig",
            ["qa/sig.py"],
            [
                (
                    "script",
                    ["sig.py"],
                    _pat({"sigmoid_ns_per_eval": rf"sigmoid ns/eval median {NUM}"}),
                )
            ],
        ),
        ScriptCase(
            "arch_qa_store",
            ["qa/mk.py", "qa/rd.py"],
            [
                ("mk", ["mk.py", "{work}"], None),
                (
                    "rd_pq",
                    ["rd.py", "{work}", "pq"],
                    _pat({"pq_maxrss_mb": rf"pq maxrss MB {NUM}"}),
                ),
                (
                    "rd_ipc",
                    ["rd.py", "{work}", "ipc"],
                    _pat({"ipc_maxrss_mb": rf"ipc maxrss MB {NUM}"}),
                ),
            ],
        ),
        ScriptCase(
            "arch_ar1_falsepass",
            ["qa/ar1_falsepass.py"],
            [("script", ["ar1_falsepass.py"], parse_ar1)],
        ),
    ]


def default_cases() -> list[Case]:
    """Return every case in run order (reproduce right after the simulate it reuses)."""
    sim = AlachuaSimulate()
    return [
        sim,
        AlachuaReproduce(sim),
        v2 := AlachuaSimulateV2(),
        AlachuaSweepV2(v2),
        AlachuaPublishV2(v2),
        SampleSimulate(),
        AlachuaWalknet(),
        HazardEvaluate(),
        *arch_cases(),
    ]
