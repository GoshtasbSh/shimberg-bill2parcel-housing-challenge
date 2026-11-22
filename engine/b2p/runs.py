"""This module runs a simulation into a run folder and reproduces it from its manifest.

run_simulation runs the deterministic engine per county chunk, builds the break-even
histograms, simulates the draws and writes manifest.json, state.json, counties.json,
funnel.json and run.log; reproduce re-hashes every input, fails naming each change, then
re-runs into a temporary folder and compares output hashes. Session 05 made it; its
final fix keeps data paths relative to the data root and confines reproduce's inputs.
Session V02b reads each chunk's parcels once and hands the table to the histograms.
Session V03 records the data.lock sha the store was built from (lock_sha) in the run
manifest and writes the run's draft run.json (b2p.retention) into its .tmp folder at
start, removed again before publish. Session V04 names the run folder by its run_hash
(b2p.runhash: content hashes, settings, the store's lock sha read up front, the engine
version, the tree hash and the methods map; never a path or a time). Its WP2 reuses
an existing run folder of the same run_hash after b2p.reuse verifies it, builds in
.tmp-<run_hash>-<nonce> and publishes without ever replacing a folder. Session V09
adds methods_ref and the per-scenario approved and not simulated rules to the manifest.
"""

import datetime as dt
import gc
import hashlib
import json
import logging
import math
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np

from b2p import __version__, numprint, retention, reuse, states
from b2p.aggregate import (
    METRICS,
    CountyFlags,
    Metric,
    county_results,
    no_estimate_share,
    one_county_set,
    partial_share,
    outcome_draws,
    read_county_flags,
    read_funnel,
    state_results,
    tornado,
)
from b2p.assumptions import (
    AssumptionSet,
    assumptions_hash,
    load_assumptions,
    stochastic_keys,
)
from b2p.datalock import lock_sha_of
from b2p.download import REPO, data_dir
from b2p.draws import check_draws, draw_frame, simulation_settings
from b2p.hardcost import run_fallback_shares
from b2p.histograms import Histograms, HistogramSettings, build, merge
from b2p.manifests import (
    FunnelStage,
    InputHash,
    InputRef,
    LayerSnapshotRef,
    RunManifest,
    ScenarioRules,
    footer_line,
    is_active,
    load_layer,
)
from b2p.outcome_draws import (
    OUTCOME_DRAWS_FILE,
    frame_hash,
    outcome_table,
    write_outcome_draws,
)
from b2p.pipeline import (
    ASSUMPTIONS,
    CAP_FIX,
    REBUILT,
    baseline_file,
    checked_counties,
    git_commit,
    load_scenarios,
    read_parcels,
    rules_path,
    run_deterministic_with_parcels,
    shown_path,
    table_hash,
)
from b2p.registry import layers_dir
from b2p.rules import content_hash, rules_hash
from b2p.runhash import methods_ref, resolve_methods, run_hash, run_identity
from b2p.scenario import baseline_digest
from b2p.simulate import Simulated, feasible_units, simulate
from b2p.store import COUNTY_FIPS, STORE, connect
from b2p.treehash import package_tree_hash

log = logging.getLogger("b2p.runs")

RESULT_FILES: tuple[str, ...] = ("state.json", "counties.json", "funnel.json")
DETERMINISTIC = "deterministic"  # subfolder holding the per-chunk deterministic runs
HORIZONS: tuple[int, ...] = (5, 10)  # the run manifest allows these two
# Significant digits of every float in the results JSON: the same inputs give the same
# bytes, and a last-bit difference of summation order never shows.
FLOAT_DIGITS = 12
# A manifest input path under the data root starts with this, so no manifest holds the
# data folder (often in a home directory); reproduce reads it against its data root.
DATA_PREFIX = "$B2P_DATA_DIR/"


class ReproduceError(ValueError):
    """An input changed since the run, or the run folder cannot be reproduced."""


@dataclass(frozen=True)
class ReproduceReport:
    """What reproduce compared: matches is True when every output hash is equal."""

    run_id: str
    rerun_id: str
    compared: list[str]
    mismatched: list[str]

    @property
    def matches(self) -> bool:
        return not self.mismatched


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _whole(value: object, name: str, least: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not float(value).is_integer()
        or int(value) < least
    ):
        raise ValueError(
            f"{name} must be a whole number of at least {least}: {value!r}"
        )
    return int(value)


def run_settings(s: AssumptionSet) -> tuple[int, int]:
    """Return (simulation_horizon_years, simulation_counties_per_chunk) of the set."""
    values = {a.key: a.value for a in s.assumptions}
    keys = ("simulation_horizon_years", "simulation_counties_per_chunk")
    missing = [k for k in keys if k not in values]
    if missing:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks run keys: {', '.join(missing)}"
        )
    horizon = _whole(values[keys[0]], keys[0], 1)
    if horizon not in HORIZONS:
        raise ValueError(f"simulation_horizon_years must be 5 or 10: {horizon}")
    return horizon, _whole(values[keys[1]], keys[1], 1)


def _check_out(out: Path) -> None:
    """Refuse an output folder with a .. part, a symbolic link or a file there.

    An absolute folder elsewhere stays allowed: the CLI is local and the operator
    chooses it (ruling R14); an API must confine runs to its runs root itself.
    """
    if ".." in out.parts:
        raise ValueError(f"refused: the output folder {out} has a .. part")
    if out.is_symlink():
        raise ValueError(f"refused: the output folder {out} is a symbolic link")
    if out.exists() and not out.is_dir():
        raise ValueError(f"refused: the output folder {out} is not a folder")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_input(shown: str, data: Path) -> Path:
    """Return the file a manifest input path names: under the data root when it
    starts with DATA_PREFIX, else absolute or relative to the repo root."""
    if shown.startswith(DATA_PREFIX):
        return data / shown[len(DATA_PREFIX) :]
    path = Path(shown)
    return path if path.is_absolute() else REPO / path


def _shown_in(path: Path, data: Path) -> str:
    """Return how a manifest names an input file: relative to the repo root, else
    DATA_PREFIX and the path relative to the data root, else absolute."""
    resolved = path.resolve()
    for root, prefix in ((REPO.resolve(), ""), (data.resolve(), DATA_PREFIX)):
        if resolved.is_relative_to(root):
            return prefix + resolved.relative_to(root).as_posix()
    return str(path)


def _canonical(value: Any) -> Any:
    """Return value with floats at FLOAT_DIGITS significant digits, -0.0 as 0.0."""
    if isinstance(value, Mapping):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_canonical(v) for v in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"a result number is not finite: {value}")
        return float(f"{value:.{FLOAT_DIGITS}g}") + 0.0
    return value


def canonical_bytes(value: Any) -> bytes:
    """Return value as canonical JSON: sorted keys, fixed floats, two-space indent."""
    text = json.dumps(
        _canonical(value), sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False
    )
    return (text + "\n").encode("utf-8")


def read_ceilings(data: Path, fips: Sequence[str], con: Any = None) -> dict[str, float]:
    """Return ceiling_units_per_year per county FIPS from the store's projections.

    The parcels view takes the smallest ceiling of a county, so this does too; a
    county without one (or a store without the layer) is left out. con is an open
    store connection the caller owns (a simulation's one connection); None opens
    and closes one here.
    """
    own = con is None
    if own:
        con = connect(data)
    try:
        views = {
            str(r[0])
            for r in con.sql(
                "SELECT view_name FROM duckdb_views() WHERE NOT internal"
            ).fetchall()
        }
        if "bebr_projections" not in views:
            return {}
        rows = con.execute(
            "SELECT county_fips, min(ceiling_units_per_year) FROM bebr_projections "
            "WHERE ceiling_units_per_year IS NOT NULL AND county_fips IN "
            "(SELECT unnest(?)) GROUP BY 1 ORDER BY 1",
            [list(fips)],
        ).fetchall()
    finally:
        if own:
            con.close()
    return {str(c): float(v) for c, v in rows}


def _layer_inputs() -> tuple[list[InputHash], list[LayerSnapshotRef]]:
    """Return the snapshot of every active layer with one, as inputs and refs."""
    inputs: list[InputHash] = []
    refs: list[LayerSnapshotRef] = []
    for path in sorted(layers_dir().glob("*/manifest.yaml")):
        layer = load_layer(path)
        if layer.snapshot is None or not is_active(layer):
            continue
        inputs.append(
            InputHash(
                path=shown_path(path),
                role="layer_snapshot",
                key=layer.id,
                sha256=layer.snapshot.sha256,
            )
        )
        refs.append(
            LayerSnapshotRef(
                id=layer.id, date=layer.snapshot.date, sha256=layer.snapshot.sha256
            )
        )
    return inputs, refs


def _chunks(numbers: list[int], size: int) -> list[list[int]]:
    return [numbers[i : i + size] for i in range(0, len(numbers), size)]


# Atoms x draws above which the old-method count of the cap fix log is skipped (one
# more exact feasibility pass); a speed setting, not an assumption.
CAP_FIX_OLD_MAX = 200_000_000


def cap_fix_report(h: Histograms, frame: Any, sim: Simulated) -> dict[str, Any]:
    """Return the simulation manifest's cap_fix block (V13 D-1.36): the method, the
    atoms' distinct millages and, per group (county/scenario/side), the median over
    draws of feasible units by the new per-atom factor and by the old cap0 / cap
    (one extra exact pass; skipped above CAP_FIX_OLD_MAX atoms x draws)."""
    atoms = int(np.asarray(h.atom_stratum).size)
    n = int(np.asarray(frame.rent_mult).size)
    out: dict[str, Any] = {
        **CAP_FIX,
        "atoms": atoms,
        "distinct_atom_millages": int(np.unique(np.asarray(h.atom_millage)).size),
    }
    names = [f"{g.county_fips}/{g.scenario}/{g.side}" for g in sim.groups]
    new = np.median(sim.feasible_units, axis=1) if n else np.zeros(len(names))
    out["new_median_feasible_units"] = dict(zip(names, map(float, new), strict=True))
    if atoms * n > CAP_FIX_OLD_MAX:
        out["old_median_feasible_units"] = None
        out["old_note"] = "skipped: atoms x draws above CAP_FIX_OLD_MAX (speed)"
        return out
    units, _ = feasible_units(
        h, frame.cost_mult, frame.rent_mult, r_dev_u=frame.r_dev_u,
        finance=frame.finance(),
    )  # fmt: skip
    where = {name: i for i, name in enumerate(names)}
    by_group = np.zeros((len(names), n))
    for row, t in enumerate(h.strata):
        by_group[where[f"{t.county_fips}/{t.scenario}/{t.side}"]] += units[row]
    old = np.median(by_group, axis=1) if n else np.zeros(len(names))
    out["old_median_feasible_units"] = dict(zip(names, map(float, old), strict=True))
    return out


def _chunk_key(chunk: Sequence[int]) -> str:
    return ",".join(str(n) for n in chunk)


def _file_inputs(
    rule_paths: Sequence[Path],
    rule_ids: Sequence[str],
    assumptions: Path,
    data: Path,
) -> list[InputHash]:
    """Return the rules, assumption set (file and each key) and baseline inputs."""
    out = [
        InputHash(path=_shown_in(p, data), role="rules", key=rid, sha256=_sha256(p))
        for p, rid in zip(rule_paths, rule_ids, strict=True)
    ]
    shown = _shown_in(assumptions, data)
    out.append(InputHash(path=shown, role="assumptions", sha256=_sha256(assumptions)))
    for item in load_assumptions(assumptions).assumptions:
        out.append(
            InputHash(
                path=shown,
                role="assumption_key",
                key=item.key,
                sha256=content_hash(item.model_dump(mode="json")),
            )
        )
    # Gate round 1 of V14b: the active state pack (loan taxes, deed stamps, county
    # list) is a run input, hashed from the bytes the engine parsed.
    out.append(
        InputHash(
            path=_shown_in(states.active_path(), data),
            role="state_pack",
            key=states.active_id(),
            sha256=states.active_sha256(),
        )
    )
    baseline = baseline_file()  # the table chunks load (layer table wins)
    out.append(
        InputHash(
            path=_shown_in(baseline, data),
            role="baseline",
            sha256=baseline_digest(baseline),
        )
    )
    return out


def _ceiling_input(ceilings: Mapping[str, float]) -> InputHash:
    return InputHash(
        path=DATA_PREFIX + STORE,
        role="ceilings",
        key="bebr_projections",
        sha256=content_hash(dict(sorted(ceilings.items()))),
    )


def _parcels_input(chunk: Sequence[int], digest: str) -> InputHash:
    return InputHash(
        path=DATA_PREFIX + STORE, role="parcels", key=_chunk_key(chunk), sha256=digest
    )


def _chunk_numbers(key: str | None) -> list[int]:
    """Return the county numbers of a parcels input key such as "11,12"; raise
    ReproduceError naming the key when it is not that."""
    parts = (key or "").split(",")
    if not all(p.isdigit() and int(p) in COUNTY_FIPS for p in parts):
        raise ReproduceError(
            f"the manifest's parcels input key {key!r} is not a comma separated list "
            f"of DOR county numbers {min(COUNTY_FIPS)} to {max(COUNTY_FIPS)}"
        )
    return [int(p) for p in parts]


def _merged_funnel(
    parts: Sequence[Sequence[FunnelStage]], scenario: str
) -> list[FunnelStage]:
    """Return the per-chunk funnels of one scenario added stage by stage."""
    first = list(parts[0])
    names = [stage.name for stage in first]
    counts = [0] * len(first)
    for part in parts:
        if [stage.name for stage in part] != names:
            raise ValueError(f"chunk funnels of {scenario} name different stages")
        counts = [c + stage.count for c, stage in zip(counts, part, strict=True)]
    return [FunnelStage(name=n, count=c) for n, c in zip(names, counts, strict=True)]


def _store_print_kept(
    prints: list[tuple[Any, Any]], files: list[Path] | None
) -> str | None:
    """Return the chunks' common store fingerprint when every chunk recorded the same
    one and stamp and the store files (listed on the run's one connection) still
    carry that stamp; else None."""
    if not prints or len(set(prints)) != 1:
        return None
    digest, stamp = prints[0]
    if not isinstance(digest, str) or not isinstance(stamp, str):
        return None
    if files is None or reuse.store_stamp(files) != stamp:
        return None
    return digest


_Opened = tuple[Any, str | None, list[Path] | None, reuse.StoreStats | None]


def _open_store(root: Path) -> _Opened:
    """Open the store read-only and return (connection, lock sha, store file list,
    stamp of those files); also compute the cached engine tree hash. Runs on a side
    thread (V04 merge gate).

    The stamp (inode, size and modified time of b2p.duckdb and every Parquet file its
    views read; reuse.store_stats says why the changed time is left out) is what keeps
    one connection safe across chunks: views read Parquet by path at query time, so a
    rebuild that replaces those files would feed this connection new rows under the
    old lock sha. Each later read is preceded or followed by a
    stamp check (_check_store). b2p.duckdb's inode is taken before the open and again
    after the stamp, so the open file is the one stamped. A store whose files cannot
    be listed gets no stamp (None): the run then opens one connection per read, as
    before V04, and each chunk compares its own lock sha.
    """
    db = root / STORE
    before = _inode(db)
    con = connect(root)
    try:
        lock_sha = lock_sha_of(con)
        listed = reuse.store_files(con, root)
        stamp = None if listed is None else reuse.store_stats(listed)
        if before is None or _inode(db) != before:
            raise ValueError(REBUILT)
        package_tree_hash()
    except BaseException:
        con.close()
        raise
    return con, lock_sha, listed, stamp


def _inode(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_dev, st.st_ino


def _check_store(listed: list[Path] | None, stamp: reuse.StoreStats | None) -> None:
    """Raise ValueError(REBUILT) when the store files no longer carry the stats taken
    at open (a rebuild or any write landed); a few stat calls. Before raising it logs
    each changed file and field, so a refusal can be traced."""
    if stamp is None:
        return
    now = reuse.store_stats(cast(list[Path], listed))
    if now == stamp:
        return
    fields = ("inode", "size", "mtime")
    if now is None:
        changes = ["a store file is missing"]
    else:
        changes = [
            f"{a[0]}: "
            + ", ".join(
                f"{n} {x}->{y}"
                for n, x, y in zip(fields, a[1:], b[1:], strict=True)
                if x != y
            )
            for a, b in zip(stamp, now, strict=True)
            if a != b
        ]
    log.warning("store changed during the run: %s", "; ".join(changes))
    raise ValueError(REBUILT)


def _discard_store(opening: "Future[_Opened]") -> None:
    """Close the connection a side-thread open made, once it finishes; its own error
    (if any) is dropped because the caller is already raising another one."""
    try:
        con = opening.result()[0]
    except BaseException:  # noqa: S110 (the caller's error is the one to raise)
        return
    con.close()


# The interpreter may start with objects already frozen (375 here); a count above
# that baseline with no run of ours active means a caller froze (checker L2).
_GC_BASE = gc.get_freeze_count()
_GC_LOCK = threading.Lock()
_gc_runs = 0


def _gc_freeze() -> bool:
    """Count this run in; freeze when it is the first active run. Return False (and
    do nothing) when a caller (a server, a test) froze objects itself: its freeze is
    kept and never undone here (checker L2). Concurrent runs share one freeze, given
    back when the last of them ends."""
    global _gc_runs
    with _GC_LOCK:
        if _gc_runs == 0:
            if gc.get_freeze_count() > _GC_BASE:
                return False
            gc.freeze()
        _gc_runs += 1
        return True


def _gc_thaw() -> None:
    global _gc_runs
    with _GC_LOCK:
        _gc_runs -= 1
        if _gc_runs == 0:
            gc.unfreeze()


def run_simulation(
    counties: list[int],
    scenarios: list[str],
    out: Path,
    draws: int | None = None,
    seed: int | None = None,
    metric: str = "permits_authorized",
    data: Path | None = None,
    chunk: int | None = None,
    assumptions: Path | None = None,
    nonce: str | None = None,
) -> Path:
    """Run the simulation and return the run folder <out>/<run_id> (_run_simulation).

    The objects alive at the start (modules, the engine's tables) are frozen out of
    the cyclic garbage collector for the run and given back after it, so a full
    collection during the run scans only what the run made: on real Alachua a full
    collection of everything (15 to 28 ms) otherwise landed inside a timed stage (V04
    merge gate). Reference counting frees memory as before; freeze and unfreeze are
    constant time, and concurrent runs only lose the speed-up, never correctness.
    """
    owned = _gc_freeze()
    try:
        return _run_simulation(
            counties,
            scenarios,
            out,
            draws,
            seed,
            metric,
            data,
            chunk,
            assumptions,
            nonce,
        )
    finally:
        if owned:
            _gc_thaw()


def _run_simulation(
    counties: list[int],
    scenarios: list[str],
    out: Path,
    draws: int | None = None,
    seed: int | None = None,
    metric: str = "permits_authorized",
    data: Path | None = None,
    chunk: int | None = None,
    assumptions: Path | None = None,
    nonce: str | None = None,
) -> Path:
    """Run the simulation and return the run folder <out>/<run_id>.

    draws, seed and chunk default to simulation_draws, simulation_seed and
    simulation_counties_per_chunk of the assumption set (default fl-2026q3.yaml); the
    outcome metric is a run setting. The folder appears whole or not at all; an
    output path with a .. part is refused. Results JSON is canonical, so the same
    inputs give the same bytes. When <out>/<run_id> already exists (an earlier or a
    concurrent identical run), it is verified (b2p.reuse.verify_run_folder) and
    returned; one that does not verify raises ValueError and is never written.
    nonce names this run's scratch folder .tmp-<run_id>-<nonce>: the API passes its
    job id, else a fresh uuid4 hex is used.
    """
    started = _now()
    total = time.perf_counter()
    lines: list[str] = []

    def tick(step: str, since: float) -> float:
        now = time.perf_counter()
        lines.append(f"{step}: {now - since:.3f} s")
        log.info("%s: %.3f s", step, now - since)
        return now

    _check_out(out)
    nonce = reuse.check_nonce(nonce)
    if metric not in METRICS:
        raise ValueError(f"metric must be one of {', '.join(METRICS)}: {metric!r}")
    numbers = checked_counties(counties)
    root = (data or data_dir()).resolve()
    # V04 merge gate: the store open (with the process's first `import duckdb`, about
    # 30 ms), its lock sha and file list, and the engine tree hash run on a side
    # thread while this thread loads the inputs; the run is named after both finish.
    opener = ThreadPoolExecutor(max_workers=1, thread_name_prefix="b2p-open")
    opening = opener.submit(_open_store, root)
    opener.shutdown(wait=False)
    try:
        assumptions_path = (
            ASSUMPTIONS if assumptions is None else assumptions
        ).resolve()
        s = load_assumptions(assumptions_path)
        yaml_draws, yaml_seed = simulation_settings(s)
        horizon, yaml_chunk = run_settings(s)
        n_draws = check_draws(
            s, _whole(yaml_draws if draws is None else draws, "draws", 1)
        )
        n_seed = _whole(yaml_seed if seed is None else seed, "seed", 0)
        size = _whole(yaml_chunk if chunk is None else chunk, "counties per chunk", 1)
        rule_paths = [rules_path(name).resolve() for name in scenarios]
        loaded = load_scenarios([str(p) for p in rule_paths])
        ids = [rf.id for rf in loaded]
        hsettings = HistogramSettings.from_assumptions(s)
        # A2-10 route chosen in Session V07 (B13 bench): place_geoid is in every run's
        # geo-cell key (route a), so every city and unincorporated total is an exact
        # per-draw sum of cells. Alachua 21 cells, 1,376,256 B; statewide estimate 833
        # cells, 54,591,488 B (formula: cells x 8 sides x 1,024 draws x 8 B, not bytes
        # measured on disk), inside the D-4.4 256 MB cap; route (b) stays an option.
        place_key = True
        share = no_estimate_share(s)
        files = _file_inputs(rule_paths, ids, assumptions_path, root)
        layers, snapshots = _layer_inputs()
        methods = resolve_methods(s)
        con, lock_sha, listed, stamp = opening.result()
    except BaseException:
        _discard_store(opening)
        raise
    # The store's lock sha names the data generation the run reads; read up front (one
    # small query) so it is part of the run's name. One read-only connection serves
    # the lock sha, every chunk's parcels, the ceilings and the store file list (V04
    # merge gate: each extra open cost about 6 ms). Its views read Parquet by path at
    # query time, so the open connection alone does not pin a generation: the stamp
    # of the store files taken at open is checked before each chunk read, after the
    # ceilings read and before publish, and any change refuses the run (REBUILT).
    # Without a stamp (unlistable views) each read opens its own connection and each
    # chunk compares its own lock sha, as before V04.
    if stamp is None:
        con.close()
        con = None
    try:
        identity = run_identity(
            {
                # Content hashes and ids only: shown paths differ between machines.
                "files": [[i.role, i.key, i.sha256] for i in files + layers],
                "settings": {
                    "counties": numbers,
                    "draws": n_draws,
                    "seed": n_seed,
                    "metric": metric,
                    "horizon": horizon,
                    "chunk": size,
                },
            },
            lock_sha,
            methods,
        )
        run_id = run_hash(identity)
        final = out / run_id
        if os.path.lexists(final):  # V04 FA2': the same inputs are the same run
            if con is not None:
                con.close()
            reuse.verify_run_folder(final, run_id, root)
            log.info("run %s reused: %s", run_id, final)
            return final
        out.mkdir(parents=True, exist_ok=True)
        if final.resolve().parent != out.resolve():
            raise ValueError(f"refused: run folder {final} would leave {out}")
        scratch = reuse.scratch_path(out, run_id, nonce)
        lines.append(
            f"run {run_id}: counties {_chunk_key(numbers)}, "
            f"scenarios {', '.join(ids)}, {n_draws:,} draws, seed {n_seed}, "
            f"metric {metric}, horizon {horizon} years, {size} counties per chunk"
        )
        # Raises if another run holds this name; then nothing is removed. The mkdir
        # and the draft (one small file pinning the data generation while the run
        # reads it) are made under the generation lock held shared (review round 5,
        # BUG-1).
        start_sha = retention.start_run(scratch, root, run_id=run_id)
    except BaseException:
        if con is not None:
            con.close()
        raise
    try:
        mark = time.perf_counter()
        h: Histograms | None = None
        flags: dict[tuple[str, str], CountyFlags] = {}
        funnel_parts: dict[str, list[list[FunnelStage]]] = {sc: [] for sc in ids}
        parcels: list[InputHash] = []
        outputs: dict[str, str] = {}
        ties = numprint.Ties()  # V04 ARCH-5: option, settle and verdict near ties
        store_prints: list[Any] = []
        rules_simulated: dict[str, ScenarioRules] = {}
        hard_cells: list[dict[str, Any]] = []
        hard_year: Any = None
        for i, part in enumerate(_chunks(numbers, size)):
            _check_store(listed, stamp)  # also covers gc between open and the pin
            det, read = run_deterministic_with_parcels(
                part,
                [str(p) for p in rule_paths],
                scratch / DETERMINISTIC,
                root,
                assumptions=assumptions_path,
                draft=False,  # this run's own draft covers its chunks
                store_lock=lock_sha,  # read up front; the chunk refuses another
                con=con,  # the run's one store connection (None: no stamp)
            )
            run = json.loads((det / "run.json").read_text(encoding="utf-8"))
            if i == 0:
                retention.note_store_lock(
                    scratch, start_sha, run.get("lock_sha"), run_id=run_id
                )
                # V09 (A2-2): rule routing depends on the rules only, not the chunk.
                rules_simulated = {
                    str(info["id"]): ScenarioRules.model_validate(
                        info["rules_simulated"]
                    )
                    for info in run["scenarios"]
                }
            if run.get("lock_sha") != lock_sha:
                raise ValueError(REBUILT)
            parcels.append(_parcels_input(part, str(run["parcels"]["hash"])))
            hard = run.get("hard_cost") or {}
            hard_cells += hard.get("cells", [])
            hard_year = hard.get("year", hard_year)
            store_prints.append((run.get("store_fingerprint"), run.get("store_stamp")))
            for group, names in sorted(run["outputs"].items()):
                for name, sha in sorted(names.items()):
                    outputs[f"{DETERMINISTIC}/{i}/{group}/{name}"] = str(sha)
            piece = build(
                det, ids, hsettings, root, read, place_key=place_key, ties=ties
            )
            h = piece if h is None else merge(h, piece)
            flags.update(read_county_flags(det, ids, share))
            for sc in ids:
                funnel_parts[sc].append(read_funnel(det, sc))
            mark = tick(f"chunk {_chunk_key(part)}: deterministic and histograms", mark)
        if h is None:  # unreachable: checked_counties never returns an empty list
            raise ValueError("no county to run")
        fips = [COUNTY_FIPS[n] for n in numbers]
        ceilings = read_ceilings(root, fips, con=con)
        # Every store read is done: the files must still carry the open's stamp, so
        # all chunks and the ceilings read one generation. The chunks' store
        # fingerprint holds for this run only when no write landed since either.
        _check_store(listed, stamp)
        if con is not None:
            con.close()
        store_print = _store_print_kept(store_prints, listed)
        frame = draw_frame(s, n_draws, n_seed, r_dev=h.rdev is not None)
        sim = simulate(h, frame, s, ceilings, horizon, ties)
        mark = tick("draws and simulation", mark)
        # No own stage timer: the cap fix count takes under 1 ms on Alachua, a 3-decimal
        # timer reads 0.000 and the bench baseline rejects a zero median; its time lands
        # in the next stage.
        cap_fix = cap_fix_report(h, frame, sim)
        chosen = cast(Metric, metric)
        notes: list[str] = []  # V21: fit notes (2.x only)
        county = county_results(sim, h, flags, chosen)
        tornadoes = {
            sc: tornado(
                h,
                s,
                ceilings,
                chosen,
                horizon,
                sc,
                exclude={
                    c
                    for (c, x), f in flags.items()
                    if x == sc and f.no_estimate_reason is not None
                },
                ties=ties,
            )
            for sc in ids
        }
        funnels = {sc: _merged_funnel(funnel_parts[sc], sc) for sc in ids}
        state = state_results(sim, flags, funnels, tornadoes, chosen)
        frame_sha = frame_hash(n_seed, n_draws, stochastic_keys(s))
        per_draw = outcome_draws(sim, flags, chosen, frame_sha)
        mark = tick("aggregation and tornado", mark)
        content = {
            "state.json": [r.model_dump(mode="json") for r in state],
            "counties.json": [r.model_dump(mode="json") for r in county],
            "funnel.json": {
                r.scenario: [f.model_dump(mode="json") for f in r.funnel] for r in state
            },
        }
        prints: dict[str, Any] = {}
        for name in RESULT_FILES:
            body = canonical_bytes(content[name])
            (scratch / name).write_bytes(body)
            outputs[name] = hashlib.sha256(body).hexdigest()
            prints[name] = numprint.json_print(json.loads(body))
        draws_table = outcome_table(per_draw)
        draws_path = write_outcome_draws(scratch, per_draw, draws_table)
        outputs[OUTCOME_DRAWS_FILE] = hashlib.sha256(
            draws_path.read_bytes()
        ).hexdigest()
        # The manifest is canonical JSON (floats rounded), so the record is rounded the
        # same way before its digest, or the reuse check would find another digest.
        prints[OUTCOME_DRAWS_FILE] = json.loads(
            canonical_bytes(numprint.table_print(draws_table))
        )
        tick("write results", mark)
        manifest = RunManifest(
            run_id=run_id,
            engine_version=__version__,
            git_commit=git_commit(),
            rules=[
                InputRef(id=r.id, version=r.version, hash=rules_hash(r)) for r in loaded
            ],
            frame_hash=frame_sha,
            assumptions=InputRef(id=s.id, version=s.version, hash=assumptions_hash(s)),
            layer_snapshots=snapshots,
            data_snapshot_date=max((r.date for r in snapshots), default=started.date()),
            scenarios=ids,
            geography=f"county_fips {','.join(fips)}",
            horizon_years=cast(Any, horizon),
            draws=n_draws,
            seed=n_seed,
            outcome_metric=metric,
            started_at=started,
            duration_s=round(time.perf_counter() - total, 6),
            status="unpublished",
            counties=numbers,
            counties_per_chunk=size,
            inputs=[*files, *parcels, _ceiling_input(ceilings), *layers],
            outputs=dict(sorted(outputs.items())),
            lock_sha=lock_sha,
            run_hash=run_id,
            tree_hash=identity["tree_hash"],
            methods=identity["methods"],
            methods_ref=methods_ref(identity["methods"]),
            rules_simulated=rules_simulated,
            cap_fix=cap_fix,
            hard_cost={
                "year": hard_year,
                "fallback_share": run_fallback_shares(
                    hard_cells,
                    [(t.county_fips, t.option) for t in h.strata],
                    h.atom_stratum,
                ),
            },
            fingerprint=numprint.fingerprint(prints),
            near_ties=ties.records(),
            near_ties_window_rel=ties.window,
            store_fingerprint=store_print,
        )
        (scratch / "manifest.json").write_bytes(
            canonical_bytes(manifest.model_dump(mode="json"))
        )
        lines.append(f"total: {manifest.duration_s:.3f} s")
        lines.append(footer_line(manifest))
        (scratch / "run.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        # A published run holds no draft; the draft removal and the rename run under
        # the generation lock held shared, so gc never lists them (BUG-1). When an
        # identical run published first, its folder is verified against the store
        # hashes this run computed and returned instead (V04 FA2').
        store_now: dict[tuple[str, str | None], str] = {
            (i.role, i.key): i.sha256 for i in parcels
        }
        ceiling = _ceiling_input(ceilings)
        store_now[(ceiling.role, ceiling.key)] = ceiling.sha256
        _check_store(listed, stamp)
        reuse.publish_or_reuse(
            scratch,
            final,
            run_id,
            root,
            lock_data=root,
            drop_draft=True,
            store=store_now,
        )
    finally:
        if con is not None:  # closed once the ceilings are read; again is a no-op
            con.close()
        shutil.rmtree(scratch, ignore_errors=True)
    log.info("run %s written to %s", run_id, final)
    return final


def _current(m: RunManifest, data: Path) -> dict[tuple[str, str | None], InputHash]:
    """Return every input of the manifest's run as it is now, by (role, key)."""
    now: list[InputHash] = []
    by_role: dict[str, list[InputHash]] = {}
    for item in m.inputs:
        by_role.setdefault(item.role, []).append(item)
    for item in by_role.get("rules", []):
        path = resolve_input(item.path, data)
        if path.is_file():
            now.append(item.model_copy(update={"sha256": _sha256(path)}))
    for item in by_role.get("baseline", []):  # YAML + its pinned JSON copy (V12)
        path = resolve_input(item.path, data)
        if path.is_file():
            now.append(item.model_copy(update={"sha256": baseline_digest(path)}))
    for item in by_role.get("state_pack", []):
        path = resolve_input(item.path, data)
        if path.is_file():
            now.append(item.model_copy(update={"sha256": _sha256(path)}))
    for item in by_role.get("assumptions", []):
        path = resolve_input(item.path, data)
        if not path.is_file():
            continue
        now.append(item.model_copy(update={"sha256": _sha256(path)}))
        for a in load_assumptions(path).assumptions:
            now.append(
                InputHash(
                    path=item.path,
                    role="assumption_key",
                    key=a.key,
                    sha256=content_hash(a.model_dump(mode="json")),
                )
            )
    for item in by_role.get("parcels", []):
        chunk = _chunk_numbers(item.key)
        digest = table_hash(read_parcels(data, chunk))
        now.append(_parcels_input(chunk, digest).model_copy(update={"path": item.path}))
    if "ceilings" in by_role:
        fips = [COUNTY_FIPS[n] for n in m.counties]
        ceiling = _ceiling_input(read_ceilings(data, fips))
        now.append(ceiling.model_copy(update={"path": by_role["ceilings"][0].path}))
    now.extend(_layer_inputs()[0])
    return {(i.role, i.key): i for i in now}


def current_store_hashes(
    m: RunManifest, data: Path
) -> dict[tuple[str, str | None], str]:
    """Return the store content hashes a run recorded, as the store is now: the
    parcels table hash per chunk and the demand ceilings hash, by (role, key)."""
    now: dict[tuple[str, str | None], str] = {}
    for item in m.inputs:
        if item.role == "parcels":
            chunk = _chunk_numbers(item.key)
            now[(item.role, item.key)] = table_hash(read_parcels(data, chunk))
        elif item.role == "ceilings":
            fips = [COUNTY_FIPS[n] for n in m.counties]
            now[(item.role, item.key)] = _ceiling_input(
                read_ceilings(data, fips)
            ).sha256
    return now


def check_inputs(m: RunManifest, data: Path) -> list[str]:
    """Return one line per input changed, missing or added since the run."""
    was: dict[tuple[str, str | None], InputHash] = {
        (i.role, i.key): i for i in m.inputs
    }
    now = _current(m, data)
    lines: list[str] = []
    for key, item in was.items():
        label = item.path + (f" (key {item.key})" if item.key else "")
        if key not in now:
            lines.append(f"missing {item.role}: {label}")
        elif now[key].sha256 != item.sha256:
            lines.append(f"changed {item.role}: {label}")
    for key, item in now.items():
        if key not in was and item.role in ("assumption_key", "layer_snapshot"):
            lines.append(f"added {item.role}: {item.path} (key {item.key})")
    return lines


def _manifest_path(path: Path) -> Path:
    return path / "manifest.json" if path.is_dir() else path


def _confine(m: RunManifest, data: Path) -> None:
    """Raise ReproduceError naming every manifest input path that lies outside the
    repo root and the data root (a layer snapshot may also lie in the layers folder),
    so a crafted manifest cannot make reproduce read or hash another file."""
    roots = [REPO.resolve(), data.resolve()]
    outside: list[str] = []
    for item in m.inputs:
        allowed = roots + (
            [layers_dir().resolve()]
            if item.role in ("layer_snapshot", "baseline")  # a zoning-rules layer table
            else []
        )
        path = resolve_input(item.path, data).resolve()
        if not any(path.is_relative_to(root) for root in allowed):
            key = f" (key {item.key})" if item.key else ""
            outside.append(f"  {item.role}: {item.path}{key}")
    if outside:
        raise ReproduceError(
            f"run {m.run_id} cannot be reproduced; input paths lie outside the repo "
            f"root {REPO} and the data root {data}:\n" + "\n".join(outside)
        )


def reproduce(manifest_path: Path, data: Path | None = None) -> ReproduceReport:
    """Re-hash every input of a run, then re-run it and compare output hashes.

    manifest_path is a run's manifest.json or its run folder. Raise ReproduceError
    naming each changed input (path and key) before anything runs. The re-run goes
    to a temporary folder that is removed afterwards; the original is never written.
    """
    path = _manifest_path(manifest_path)
    try:
        m = RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ReproduceError(f"cannot read the run manifest {path}: {exc}") from exc
    if not m.inputs or not m.outputs or not m.counties:
        raise ReproduceError(f"{path} has no input or output hashes to reproduce")
    root = (data or data_dir()).resolve()
    _confine(m, root)
    for item in m.inputs:
        if item.role == "parcels":
            _chunk_numbers(item.key)
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        raise ReproduceError(f"{path} must name exactly one assumption set file")
    assumptions = resolve_input(named[0].path, root)
    try:
        check_draws(load_assumptions(assumptions), m.draws)
    except (OSError, ValueError) as exc:
        raise ReproduceError(f"run {m.run_id} cannot be reproduced: {exc}") from exc
    changed = check_inputs(m, root)
    if changed:
        raise ReproduceError(
            f"run {m.run_id} cannot be reproduced; inputs changed since the run:\n"
            + "\n".join(f"  {line}" for line in changed)
        )
    rules = [resolve_input(i.path, root) for i in m.inputs if i.role == "rules"]
    scratch = Path(tempfile.mkdtemp(prefix="b2p-reproduce-"))
    try:
        again = run_simulation(
            m.counties,
            [str(p) for p in rules],
            scratch,
            draws=m.draws,
            seed=m.seed,
            metric=m.outcome_metric,
            data=root,
            chunk=m.counties_per_chunk,
            assumptions=assumptions,
        )
        new = RunManifest.model_validate(
            json.loads((again / "manifest.json").read_text(encoding="utf-8"))
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    keys = sorted(set(m.outputs) | set(new.outputs))
    mismatched = [k for k in keys if m.outputs.get(k) != new.outputs.get(k)]
    if m.run_hash is not None:  # V04: the re-run must name itself the same
        keys.append("run_hash")
        if new.run_hash != m.run_hash:
            mismatched.append("run_hash")
    return ReproduceReport(
        run_id=m.run_id,
        rerun_id=new.run_id,
        compared=keys,
        mismatched=mismatched,
    )
