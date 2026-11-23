"""This script times the lever slider by scope on the synthetic store: one county
(Alachua), Alachua's regional planning council (RPC) and the whole state. It is the
B10 bench "live p95 Alachua / RPC / synthetic statewide" (D-4.6, TL6) for this Mac,
where real data is Alachua only (A3): the statewide figure is synthetic by design.

Session V25 made it (lead item 2026-11-22). It builds the engine tests' synthetic
sample store, copies it into the replica counties the scope needs (bench.scale_store,
V02b), writes planted fitted files (engine test helpers; never real), runs one 2.x
run of fees-benchmark over the scope's counties with the illustrative assumptions,
then times its points with bench.live_p95.measure (no bake). Everything goes under
--work; the engine's fitted-file and class-baseline paths are patched only while it
runs, then restored. The output is stamped synthetic: true and not judged: these are
planted counties, so the numbers size the code path only. Run it by hand:
`uv run python -m bench.live_scope --scope rpc --work <scratch folder> [--repeats N]`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from bench import live_p95, scale_store

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "engine" / "tests"
SCOPES = ("county", "rpc", "state")
Scope = Literal["county", "rpc", "state"]
SCENARIO = "fees-benchmark"
LABEL = "synthetic store (planted counties, never real); builder timing, not judged"


def scope_counties(scope: str) -> list[int]:
    """The DOR county numbers of a scope: Alachua (11), the counties of Alachua's RPC
    in the active state pack, or every county of the state."""
    from b2p import states
    from b2p.public import COUNTY_FIPS

    if scope == "county":
        return [scale_store.SOURCE_CO_NO]
    if scope == "state":
        return sorted(COUNTY_FIPS)
    if scope == "rpc":
        region = states.active().county_region
        own = region[COUNTY_FIPS[scale_store.SOURCE_CO_NO]]
        return sorted(no for no, f in COUNTY_FIPS.items() if region.get(f) == own)
    raise ValueError(f"scope must be one of {SCOPES}, got {scope!r}")


def _helpers() -> Any:
    """The engine test fixtures (synthetic store, planted fitted files)."""
    if str(FIXTURES) not in sys.path:
        sys.path.insert(0, str(FIXTURES))
    import class_baseline  # type: ignore[import-not-found]
    import synth_store  # type: ignore[import-not-found]
    import test_fitted  # type: ignore[import-not-found]
    import test_v21_run_v2 as v21  # type: ignore[import-not-found]

    return class_baseline, synth_store, test_fitted, v21


@contextmanager
def planted(work: Path) -> Iterator[dict[str, Path]]:
    """Point the engine at planted fitted files and the fixture class baseline under
    work while the block runs; restore both after."""
    from b2p import pipeline, runs

    class_baseline, _, test_fitted, _ = _helpers()
    protocol, sha = test_fitted._protocol(work, 0.12)
    reg = {"dir": work / "fitted", "protocol": protocol, "sha": sha}
    was = (runs.FITTED_DIR, runs.FITTED_PROTOCOL, pipeline.BASELINE)
    runs.FITTED_DIR, runs.FITTED_PROTOCOL = reg["dir"], (protocol, sha)
    pipeline.BASELINE = class_baseline.FIXTURE
    try:
        yield reg
    finally:
        runs.FITTED_DIR, runs.FITTED_PROTOCOL, pipeline.BASELINE = was


def _assumptions(data: Path) -> Path:
    """The illustrative v2 assumption set, written under the data root (reproduce
    reads a run's inputs only from the repo or the data root)."""
    import yaml
    from b2p.rules import read_yaml  # the guarded loader (test_yaml_guarded_sites)

    _, synth_store, _, v21 = _helpers()
    content: Any = read_yaml(v21.V2)
    for item in content["assumptions"]:
        change = synth_store.ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = data / "test-inputs" / "illustrative-v2.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def prepare(work: Path, scope: str, reg: dict[str, Path]) -> tuple[Path, Path, float]:
    """Build the replica store of the scope and one planted 2.x run over it; return
    (run folder, data folder, run wall seconds)."""
    from b2p.public import COUNTY_FIPS
    from b2p.runs import run_simulation

    _, synth_store, _, v21 = _helpers()
    counties = scope_counties(scope)
    src = synth_store.build_sample(work / "src" / "data")
    n = max(counties) - scale_store.SOURCE_CO_NO + 1
    replica = scale_store.ensure_replica(src, n, cache=work / "replica")
    shas = {
        COUNTY_FIPS[c]: v21.write(reg, v21.planted(COUNTY_FIPS[c])) for c in counties
    }
    started = time.perf_counter()
    run = run_simulation(
        counties, [SCENARIO], work / "runs", draws=v21.DRAWS, seed=7,
        metric="permits_authorized", data=replica.path,
        assumptions=_assumptions(replica.path), fitted=shas, allow_planted=True,
    )  # fmt: skip
    return run, replica.path, time.perf_counter() - started


def measure_scope(work: Path, scope: str, repeats: int, reads: int) -> dict[str, Any]:
    """Build the scope's planted run under work (emptied first) and time its slider."""
    scope_counties(scope)  # refuses an unknown scope before anything is written
    work = work.resolve()  # the run refuses an output path with a .. part
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    with planted(work) as reg:
        run, data, wall = prepare(work, scope, reg)
        out = live_p95.measure(run, data, repeats, reads, bake=False)
    out.update(
        scope=scope, counties=len(scope_counties(scope)), run_wall_s=round(wall, 3),
        synthetic=True, label=LABEL,
    )  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scope", choices=SCOPES, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=live_p95.REPEATS)
    parser.add_argument("--reads", type=int, default=live_p95.READS)
    args = parser.parse_args(argv)
    if args.repeats < 1 or args.reads < 2:
        parser.error("--repeats must be at least 1 and --reads at least 2")
    out = measure_scope(args.work, args.scope, args.repeats, args.reads)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
