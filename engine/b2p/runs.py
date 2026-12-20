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
Session V21 writes the demand-limited fields of a 2.x run's state, SE and sweep rows
and the manifest's per-scenario summary (team lead decision 2026-11-22); a 1.x run's
files leave them out, so its bytes are unchanged. Session V26-sobol adds add_analysis:
a finished run's manifest lists a registered analysis it computed (F7 analyses),
rewritten whole under an exclusive lock on the manifest, never in run_hash.
"""

import dataclasses
import datetime as dt
import fcntl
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
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import (
    __version__,
    atomstore,
    ceiling,
    checkpoint,
    hazard,
    hazard_draws,
    hazard_run,
    layerset,
    numprint,
    places,
    protocol,
    retention,
    reuse,
    states,
)
from b2p import fitted as fitted_files
from b2p import io as b2p_io
from b2p import methods as registry
from b2p.aggregate import (
    DEMAND_FIELDS,
    DEMAND_LIMITED_DEFAULT,
    METRICS,
    CountyFlags,
    Metric,
    Shares,
    adu_results,
    beta_sweep_results,
    county_counts,
    county_results,
    demand_limited_share,
    new_plat_results,
    no_estimate_share,
    one_county_set,
    outcome_draws,
    partial_share,
    read_county_flags,
    read_funnel,
    se_results,
    state_results,
    tornado,
)
from b2p.analyses import REGISTRY as ANALYSES
from b2p.analyses import ref as analysis_ref
from b2p.assumptions import (
    AssumptionSet,
    assumptions_hash,
    load_assumptions,
    major,
    stochastic_keys,
)
from b2p.atoms import CAP_BYTES, AtomSet, fold_once, run_atoms
from b2p.ceiling import CeilingBasis
from b2p.datalock import lock_path, lock_sha_of, read_lock
from b2p.download import REPO, data_dir
from b2p.draws import RQMC_REPLICATES, check_draws, draw_frame, simulation_settings
from b2p.hardcost import run_fallback_shares
from b2p.histograms import Histograms, HistogramSettings, build, merge
from b2p.manifests import (
    AduBaseline,
    BuilderFloor,
    DemandLimitedSummary,
    FunnelStage,
    InputHash,
    InputRef,
    LayerSnapshotRef,
    LayerVariant,
    MethodVariant,
    RunManifest,
    ScenarioRules,
    SetAsideRent,
    footer_line,
    is_active,
    load_layer,
    load_run_manifest,
)
from b2p.outcome_draws import (
    OUTCOME_DRAWS_FILE,
    frame_hash,
    outcome_table,
    write_outcome_draws,
)
from b2p.parcels_view import universe_log
from b2p.pipeline import (
    ASSUMPTIONS,
    CAP_FIX,
    REBUILT,
    RunSettings,
    baseline_file,
    checked_counties,
    git_commit,
    git_dirty_soon,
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
from b2p.simulate import Simulated, feasible_units, frame_for_sale, simulate
from b2p.store import COUNTY_FIPS, STORE, connect
from b2p.treehash import package_tree_hash

log = logging.getLogger("b2p.runs")

RESULT_FILES: tuple[str, ...] = ("state.json", "counties.json", "funnel.json")
# V21 WP2 (D-1.41): the 2.x path also writes the ADU class, its own file, so the
# 1.x result bytes never change.
ADU_FILE = "adu.json"
NEW_PLAT_FILE = "new_plat.json"  # V21 WP2 (D-1.42): the new-plat line, 2.x only
SE_FILE = "se.json"  # V21 WP2 (D-4.7, FI-26): the RQMC standard errors, 2.x only
# V21 3b (team lead "e0 denominator and beta"): the bill minus today band at each
# sweep beta beside the headline (point beta 0), 2.x only.
BETA_SWEEP_FILE = "beta_sweep.json"
# V21 3b (lead decision (c)): the sweep job writes <runs>/<run_id>-sweep/ beside the
# run (not a run id, so run listings skip it), whole, with its own sweep.json.
SWEEP_SUFFIX = "-sweep"
SWEEP_MANIFEST = "sweep.json"
DETERMINISTIC = "deterministic"  # subfolder holding the per-chunk deterministic runs
HORIZONS: tuple[int, ...] = (5, 10)  # the run manifest allows these two
# Significant digits of every float in the results JSON: the same inputs give the same
# bytes, and a last-bit difference of summation order never shows.
FLOAT_DIGITS = 12
# A manifest input path under the data root starts with this, so no manifest holds the
# data folder (often in a home directory); reproduce reads it against its data root.
DATA_PREFIX = "$B2P_DATA_DIR/"
# V21 (D-4.10): where a 2.x run reads each county's fitted-parameter file and the
# registered protocol it was written under; read at call time, so tests point them
# at a planted folder. A manifest names the file as FITTED_SHOWN/<fips>-<sha>.json.
FITTED_DIR = fitted_files.FITTED
FITTED_PROTOCOL = (protocol.PROTOCOL, protocol.SHA_FILE)
FITTED_SHOWN = "validation/fitted"


class ReproduceError(ValueError):
    """An input changed since the run, or the run folder cannot be reproduced."""


# Outputs a run written before they existed does not record (V30 F3, G1): reproduce
# from atoms skips them when the manifest has no sha, never any other output.
# D-2.1 (V20-complete): every run's parcel universe log (parcels_view.universe_log):
# the two-way NAL anti-join by DOR_UC and the excluded 093 / 098 rows, per county; a
# run made before V20-complete lacks it, so it is optional too.
PARCEL_UNIVERSE_FILE = "parcel_universe.json"
OPTIONAL_OUTPUTS = frozenset({places.PLACE_UNIT_FILE, PARCEL_UNIVERSE_FILE})


def summary_lines(
    state: Sequence[Mapping[str, Any]],
    adu: Sequence[Mapping[str, Any]] | None,
    floor: str | None,
    metric: str,
    horizon: int = 5,
) -> list[str]:
    """The run's headline summary (V30 fresh e2e F4, F13): per state row its median
    and 80% interval; when the row is demand-limited, its label and the uncapped
    supply line (b2p.figure.uncapped_line); each county's ADU line of that scenario;
    and once, the builder-response floor label every 2.x headline carries. A 1.x row
    gives the first line only. b2p run simulate prints these and run.log records
    them."""
    from b2p.figure import metric_unit, uncapped_line

    def band(r: Mapping[str, Any]) -> str:
        if r.get("median") is None:
            return f"no estimate ({r.get('no_estimate_reason') or 'no value'})"
        return (
            f"median {r['median']:,.1f} "
            f"(80% interval {r['p10']:,.1f} to {r['p90']:,.1f})"
        )

    def fewer(r: Mapping[str, Any]) -> str:
        """V20-aduword: a negative ADU line says so in plain words (vocab)."""
        median = r.get("median")
        if median is None or not median < 0:
            return ""
        from b2p import vocab

        e = next(
            x for x in vocab.load().groups["terms"].entries
            if x.id == "adu_fewer_than_today"
        )  # fmt: skip
        return f", {e.label}: {e.gloss}"

    out: list[str] = []
    for row in state:
        out.append(f"{row['scenario']}: {metric} {band(row)}")
        if row.get("demand_limited") and row.get("demand_limited_label"):
            out.append(f"  {row['demand_limited_label']}")
            sides = [
                row.get(k)
                for k in ("uncapped_delta", "uncapped_bill", "uncapped_today")
            ]
            if all(sides):
                delta, bill, today = sides
                unit = metric_unit(metric, horizon)
                out.append("  " + uncapped_line(delta, bill, today, unit))
        for a in adu or []:
            if a.get("scenario") == row["scenario"]:
                out.append(
                    f"  county {a['county_fips']} {a['units_basis']}: {band(a)}"
                    f"{fewer(a)}; {a['label']}"
                )
    if floor:
        out.append(f"every headline: {floor}")
    return out


@dataclass(frozen=True)
class LeverPoint:
    """One lever level (V25 WP1, WP3; b2p.levers): the slider overrides, an r_dev
    quantile of each class's registered range (every draw at that r) and a position
    in the fitted beta sweep (every draw at that beta with its alpha); None keeps
    the run's own value."""

    overrides: hazard.Overrides | None = None
    r_dev_q: float | None = None
    beta_q: float | None = None


@dataclass(frozen=True)
class AtomsRun:
    """A 2.x run read back from its atom tables and replay file (load_atoms_run)."""

    path: Path
    m: RunManifest
    s: AssumptionSet
    fips: list[str]
    found: AtomSet
    ceilings: dict[str, float]
    r_ranges: tuple[list[float], list[float]] | None
    flags: dict[tuple[str, str], CountyFlags]
    counts: tuple[dict[tuple[str, str, str], float], dict[tuple[str, str, str], float]]
    funnels: dict[str, list[FunnelStage]]
    ids: list[str]
    stamp_share: Any
    loaded: Mapping[str, Any]


@dataclass(frozen=True)
class Remade:
    """A run's results made again from its atoms (remade)."""

    state: Any
    county: Any
    extras: tuple[Any, Any, Any]
    rolled: places.PlaceRollup
    merged: AtomSet
    per_draw: Any
    adu_refused: str | None
    meaningful: tuple[float, float] | None


@dataclass(frozen=True)
class ReproduceReport:
    """What reproduce compared: matches is True when every output hash is equal."""

    run_id: str
    rerun_id: str
    compared: list[str]
    mismatched: list[str]
    # Session F7 (Q1, lead decision 2026-11-22): the facts the CLI prints on a match.
    # lock_sha is set only when the re-run's store lock was compared ("lock_sha" in
    # compared), run_hash only when the re-run's run_hash was ("run_hash" in compared).
    draws: int = 0
    seed: int = 0
    lock_sha: str | None = None
    run_hash: str | None = None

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


# 2026-12-19 (statewide readiness): the counties per chunk bound the run's memory (a
# chunk's lots are all in memory at once: measured about 39 KB per parcel with the five
# benchmarks), so a machine may set them lower than the assumption set does. The size
# the run used is in its manifest (counties_per_chunk), which is what reproduce reads.
COUNTIES_CHUNK_ENV = "B2P_COUNTIES_PER_CHUNK"


def env_counties_per_chunk(env: Mapping[str, str] | None = None) -> int | None:
    """Return B2P_COUNTIES_PER_CHUNK of env (default the process environment) as a
    whole number of at least 1, or None when it is blank or unset. Another value
    raises ValueError naming the variable."""
    env = os.environ if env is None else env
    text = env.get(COUNTIES_CHUNK_ENV, "").strip()
    if not text:
        return None
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise ValueError(
            f"{COUNTIES_CHUNK_ENV}={text!r} must be a whole number of at least 1"
        )
    return int(text)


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


def _place_unit_bytes(rolled: Any, per_draw: Any, data: Path, run_hash: str) -> bytes:
    """The place rollup unit of a 2.x run (places.place_unit) as canonical JSON: the
    rollup's place table, the place names of the run's data folder and the run's
    per-draw county outcomes, so every county total is checked against the run."""
    unit = places.place_unit(
        places.place_table(rolled), places.place_names(data), run_hash, per_draw.diff
    )
    return canonical_bytes(unit)


def canonical_bytes(value: Any) -> bytes:
    """Return value as canonical JSON: sorted keys, fixed floats, two-space indent."""
    text = json.dumps(
        _canonical(value), sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False
    )
    return (text + "\n").encode("utf-8")


def add_analysis(run: Path, analysis_id: str) -> bool:
    """List the registered analysis analysis_id ("id@semver", b2p.analyses.ref) in
    the finished run's manifest.json; return False when it is listed already (the
    file is not written). The lead's conditions (2026-11-22, F7): the manifest is
    read and rewritten whole (temp file, fsync, os.replace; b2p.io.atomic_write,
    mode kept) under an exclusive flock on the manifest itself, re-taken when another
    writer replaced the file while this one waited, so concurrent adds keep every
    ref; only the analyses list changes, in registry order, in the run's own byte
    form (canonical_bytes); analyses are metadata, never in run_hash, so reproduce
    and verify_run_folder still match. KeyError for an unregistered id (nothing is
    opened); a damaged manifest or a symbolic link is refused and left as it is."""
    ref = analysis_ref(analysis_id)
    order = {analysis_ref(k): i for i, k in enumerate(ANALYSES)}
    path = Path(run) / "manifest.json"
    while True:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as exc:
            raise ValueError(f"refused: {path} cannot be opened: {exc}") from exc
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            held = os.fstat(fd)
            try:
                now = os.lstat(path)
            except FileNotFoundError:
                now = None
            if now is None or (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
                continue  # replaced while this writer waited: lock the new file
            with os.fdopen(os.dup(fd), "rb") as f:
                body = f.read()
            try:
                raw = json.loads(body)
                RunManifest.model_validate(raw)
            except ValueError as exc:
                raise ValueError(
                    f"refused: {path} is not a run manifest: {exc}"
                ) from exc
            have = list(raw.get("analyses") or [])
            if ref in have:
                return False
            raw["analyses"] = sorted(
                [*have, ref], key=lambda r: order.get(r, len(order))
            )
            b2p_io.atomic_write(path, canonical_bytes(raw))
            return True
        finally:
            os.close(fd)


def ceiling_bases(
    data: Path, fips: Sequence[str], con: Any = None, origin: int | None = None
) -> dict[str, CeilingBasis]:
    """Return each county's demand ceiling basis from the store (b2p.ceiling: the
    BEBR identity floored at the observed permits of the L years before origin,
    D-1.14). A county without a ceiling (or a store without the layer) is left out.
    con is an open store connection the caller owns; None opens and closes one."""
    own = con is None
    if own:
        con = connect(data)
    try:
        return ceiling.bases(con, fips, origin)
    finally:
        if own:
            con.close()


def lock_dates(lock: Path | None = None) -> dict[str, dt.date | None]:
    """Return each data.lock source's latest last_edit_date (the vintage the store
    holds); None when any of its rows is NOT FOUND (fail closed, V20-backtest)."""
    out: dict[str, dt.date | None] = {}
    undated: set[str] = set()
    for row in read_lock(lock or lock_path()).entries:
        if not isinstance(row.last_edit_date, dt.date):
            undated.add(row.source)
            continue
        have = out.get(row.source)
        day = row.last_edit_date
        out[row.source] = day if have is None else max(have, day)
    return {**out, **dict.fromkeys(undated)}


def origin_ceiling_bases(
    data: Path,
    fips: Sequence[str],
    origin: int,
    con: Any = None,
    lock: Path | None = None,
) -> dict[str, CeilingBasis]:
    """Return each county's demand ceiling as of backtest origin t (ceiling.origin_
    bases, D-1.14 with the D-1.38 vintage rule): the floor of years <= t - 1, and the
    BEBR identity and ACS terms only when their data.lock date (lock, default the
    repo's data.lock) is before January 1 of t. con as in ceiling_bases."""
    dates = lock_dates(lock)
    own = con is None
    if own:
        con = connect(data)
    try:
        return ceiling.origin_bases(con, fips, origin, dates)
    finally:
        if own:
            con.close()


def read_ceilings(
    data: Path, fips: Sequence[str], con: Any = None, origin: int | None = None
) -> dict[str, float]:
    """Return ceiling_units_per_year per county FIPS: the BEBR identity, never below
    the observed permits of the L years before origin (ceiling_bases, D-1.14)."""
    return {c: b.annual for c, b in ceiling_bases(data, fips, con, origin).items()}


def ceiling_input_of(found: Mapping[str, CeilingBasis]) -> InputHash:
    """The run's ceilings input (D-1.38 vintage input) of the bases' ceilings."""
    return _ceiling_input({c: b.annual for c, b in found.items()})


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
        finance=frame.finance(), for_sale=frame_for_sale(frame),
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


def _fitted_name(fips: str, sha: str) -> str:
    return f"{fips}-{sha}.json"


def _fitted_inputs(
    numbers: Sequence[int], fitted: Mapping[str, str] | None, allow_planted: bool
) -> tuple[dict[str, Any], list[InputHash]]:
    """Return each run county's loaded fitted-parameter file (b2p.fitted.load:
    missing, edited, unregistered or, without allow_planted, planted files are
    refused) and its run input (role "fitted", key the county fips, sha256 the
    file's content sha, which is in its name)."""
    given = dict(fitted or {})
    loaded: dict[str, Any] = {}
    inputs: list[InputHash] = []
    for fips in sorted(COUNTY_FIPS[n] for n in numbers):
        sha = given.get(fips)
        if sha is None:
            raise ValueError(
                f"refused: a 2.x run needs the fitted-parameter file of county {fips} "
                "(fitted={fips: sha}, b2p.fitted)"
            )
        path, sha_path = FITTED_PROTOCOL
        loaded[fips] = fitted_files.load(
            fips, sha, FITTED_DIR, path, sha_path, allow_planted=allow_planted
        )
        inputs.append(
            InputHash(
                path=f"{FITTED_SHOWN}/{_fitted_name(fips, sha)}",
                role="fitted",
                key=fips,
                sha256=sha,
            )
        )
    extra = sorted(set(given) - set(loaded))
    if extra:
        raise ValueError(f"refused: fitted files of counties outside the run: {extra}")
    return loaded, inputs


def resolve_fitted(
    numbers: Sequence[int],
    given: Mapping[str, str] | None,
    *,
    allow_planted: bool = False,
) -> dict[str, str]:
    """Return {fips: sha} for a 2.x run of these counties: each county's one
    registered fitted-parameter file (b2p.fitted.registered over FITTED_DIR), or the
    given sha when it is in that registered set. Refuse (ValueError) a county with no
    registered file, several with no override, an override outside the set and an
    override for a county outside the run. Session V28b (lead F7-7): the workbench run
    job's default, the same files `b2p run simulate --fitted` would name."""
    want = dict(given or {})
    fips_of = sorted(COUNTY_FIPS[n] for n in numbers)
    extra = sorted(set(want) - set(fips_of))
    if extra:
        raise ValueError(f"refused: fitted files of counties outside the run: {extra}")
    path, sha_path = FITTED_PROTOCOL
    out: dict[str, str] = {}
    for fips in fips_of:
        shas = fitted_files.registered(
            fips, FITTED_DIR, path, sha_path, allow_planted=allow_planted
        )
        sha = want.get(fips)
        if sha is not None:
            if sha not in shas:
                raise ValueError(
                    f"refused: {sha} is not a registered fitted-parameter file of "
                    f"county {fips} ({FITTED_SHOWN})"
                )
            out[fips] = sha
        elif len(shas) == 1:
            out[fips] = shas[0]
        elif not shas:
            raise ValueError(
                f"refused: no registered fitted-parameter file of county {fips} in "
                f"{FITTED_SHOWN}"
            )
        else:
            raise ValueError(
                f"refused: {len(shas)} registered fitted-parameter files of county "
                f"{fips}; name one (fitted={{{fips!r}: sha}})"
            )
    return out


def _saved_chunk(ck: Path, run_id: str, fips: list[str]) -> dict[str, Any] | None:
    """The chunk's checkpoint (b2p.checkpoint) when it and the deterministic folder
    it names are whole and unchanged, else None (the chunk is built again)."""
    saved = checkpoint.read(ck, run_id, fips)
    if not isinstance(saved, dict):
        return None
    det = ck / DETERMINISTIC / str(saved.get("det"))
    if not det.is_dir() or checkpoint.file_shas(det) != saved.get("det_files"):
        log.warning("checkpoint of %s ignored: its deterministic folder changed", fips)
        return None
    return saved


def _rdev_ranges(
    det: Path, seen: tuple[list[float], list[float]] | None
) -> tuple[list[float], list[float]] | None:
    """The r_dev (low, high) per class of the chunk's benchmark-4 scenarios
    (<scenario>/rdev.json, D-1.43), checked equal across scenarios and chunks."""
    out = seen
    for meta_path in sorted(det.glob("*/rdev.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        got = ([float(x) for x in meta["low"]], [float(x) for x in meta["high"]])
        if out is not None and got != out:
            raise ValueError(f"refused: {meta_path} r_dev ranges differ from the run's")
        out = got
    return out


def _v2_results(
    sim: Simulated,
    flags: Mapping[tuple[str, str], CountyFlags],
    counts: Any,
    funnels: Mapping[str, Sequence[Any]],
    ids: Sequence[str],
    chosen: Metric,
    stamp_share: float | None,
    adu_refused: str | None,
    meaningful: tuple[float, float] | None,
    notes: Sequence[str] = (),
    demand_threshold: float = DEMAND_LIMITED_DEFAULT,
) -> tuple[list[Any], list[Any], list[Any], list[Any], list[Any]]:
    """The county, state, ADU, new-plat and SE results of a 2.x run from its
    simulation, its fit notes (V21) and its deterministic context; the run and
    reproduce --from-atoms (V23 WP3) both call it, so both give the same bytes.
    demand_threshold is the run's demand-limited threshold (V21, team lead decision
    2026-11-22; aggregate.demand_limited_share of the assumption set)."""
    county = county_results(sim, None, flags, chosen, counts=counts)
    # V21: the 1.x tornado moves one key at a time with others at the median; under
    # the hazard alpha is fitted per draw (D-1.3), so a median point has no alpha.
    # The group Sobol indices of D-1.25 (V26) replace it; until then no bar is
    # printed, never an invented one (STATUS "V21 WP1 answers" (2)).
    tornadoes: dict[str, list[Any]] = {sc: [] for sc in ids}
    state = state_results(
        sim, flags, funnels, tornadoes, chosen, partial_share=stamp_share,
        demand_threshold=demand_threshold,
    )  # fmt: skip
    adu_rows = adu_results(sim, list(ids), refused=adu_refused, flags=flags)
    excluded: dict[str, str] = {}
    for (c, _), f in sorted(flags.items()):
        if f.no_estimate_reason is not None:
            excluded.setdefault(c, f.no_estimate_reason)
    plat_rows = new_plat_results(sim, list(ids), refused=excluded)
    se_rows = se_results(
        sim, list(ids), meaningful=meaningful, refused=excluded, notes=list(notes),
        demand_threshold=demand_threshold,
    )  # fmt: skip
    return county, state, adu_rows, plat_rows, se_rows


def _content(
    state: Sequence[Any], county: Sequence[Any], v2: tuple[Any, Any, Any] | None
) -> dict[str, Any]:
    """The result files of a run by name, in write order (RESULT_FILES, then the
    2.x files): the run and reproduce --from-atoms (V23 WP3) both write these."""
    content: dict[str, Any] = {
        # a 1.x row has no demand field (V21): left out, so its bytes are unchanged
        "state.json": [
            r.model_dump(mode="json", exclude=None if v2 else set(DEMAND_FIELDS))
            for r in state
        ],
        "counties.json": [r.model_dump(mode="json") for r in county],
        "funnel.json": {
            r.scenario: [f.model_dump(mode="json") for f in r.funnel] for r in state
        },
    }
    out = {name: content[name] for name in RESULT_FILES}
    if v2 is not None:
        adu_rows, plat_rows, se_rows = v2
        out[ADU_FILE] = [r.model_dump(mode="json") for r in adu_rows]
        out[NEW_PLAT_FILE] = [r.model_dump(mode="json") for r in plat_rows]
        out[SE_FILE] = [r.model_dump(mode="json") for r in se_rows]
    return out


def _replay_context(
    flags: Mapping[tuple[str, str], CountyFlags],
    counts: Any,
    funnels: Mapping[str, Sequence[Any]],
    r_ranges: tuple[list[float], list[float]] | None,
    ceilings: Mapping[str, float],
    stamp_share: float | None,
    ids: Sequence[str],
    adu_refused: str | None,
    meaningful: tuple[float, float] | None,
) -> dict[str, Any]:
    """The run's deterministic context for the replay file (V23 WP3, D-4.9): no
    parcel id, only counts, reasons, ceilings and ranges."""
    feasible, affected = counts
    return {
        "flags": [
            [c, sc, f.no_estimate_reason, f.proxy_zoning, int(f.residential_parcels)]
            # V26-sobol (D-3.18): the shares ride along when the run has them, so a
            # replay without them keeps its bytes.
            + ([] if f.shares is None else [[f.shares.z, f.shares.f, f.shares.p]])
            for (c, sc), f in sorted(flags.items())
        ],
        "feasible": [[*k, float(v)] for k, v in feasible.items()],
        "affected": [[*k, float(v)] for k, v in affected.items()],
        "funnels": {
            sc: [x.model_dump(mode="json") for x in stages]
            for sc, stages in funnels.items()
        },
        "r_ranges": None if r_ranges is None else [list(x) for x in r_ranges],
        "ceilings": {k: float(v) for k, v in ceilings.items()},
        "stamp_share": stamp_share,
        "ids": list(ids),
        "adu_refused": adu_refused,
        "meaningful": None if meaningful is None else list(meaningful),
    }


@dataclass(frozen=True)
class _Hazard:
    """The 2.x hazard inputs of a run (V21 3b): one builder for the run and its
    beta sweep job, so both read the same draws, atoms and beta."""

    params: dict[str, Any]
    hd: Any
    found: AtomSet
    regrouped: tuple[Any, list[Any]]
    beta: float | None
    labels: list[str]
    prior: Any = None  # the e prior (V26-sobol: the sensitivity job builds draws)
    r_ranges: tuple[list[float], list[float]] | None = None


def _hazard_setup(
    s: AssumptionSet,
    fips: Sequence[str],
    loaded: Mapping[str, Any],
    parts: Sequence[AtomSet],
    n_draws: int,
    seed: int,
    r_ranges: tuple[list[float], list[float]] | None = None,
) -> _Hazard:
    """The fitted parameters per county, the e prior and the registered beta, the
    hazard draws and the merged, regrouped atoms of a 2.x run."""
    points = n_draws // RQMC_REPLICATES
    params = {
        c: hazard_run.params_of(
            loaded[c],
            n=n_draws,
            seed=seed,
            points=points,
            option_rule=resolve_methods(s)["option_rule"],
        )  # fmt: skip
        for c in fips
    }
    first = params[fips[0]]
    e_range = (first.e_to_beta[0][0], first.e_to_beta[-1][0])
    prior, prior_labels = hazard_run.e_prior_of(
        *FITTED_PROTOCOL, planted=hazard_run.planted_run(params),
        e_range=e_range,
    )  # fmt: skip
    beta, beta_labels = hazard_run.beta_of(
        *FITTED_PROTOCOL, planted=hazard_run.planted_run(params)
    )  # V21 3b: the registered point beta (team lead "e0 denominator and beta")
    hd = hazard_run.draws_for(
        s, fips, params, prior, seed=seed, points=points, r_dev=r_ranges, beta=beta
    )
    # D-1.32 (V20-complete): at most PATTERN_CAP rule patterns per scenario, folded
    # once on the merged atoms, so the run, its sweep and a reproduce read the same
    found = fold_once(hazard_run.merge(parts, fips))
    return _Hazard(
        params, hd, found, hazard_run.regroup(found), beta,
        prior_labels + beta_labels, prior, r_ranges,
    )  # fmt: skip


def _point_draws(
    hz: _Hazard,
    fips: Sequence[str],
    r_ranges: tuple[list[float], list[float]] | None,
    point: LeverPoint,
) -> Any:
    """Return the run's hazard draws at a lever point (V25): every draw's r_dev at
    the r_dev_q quantile of each class's registered range, and every draw at the
    beta_q position of the fitted beta sweep with that beta's own alpha (as
    hazard_run.beta_sweep does). Raise ValueError when the run has no such lever."""
    u = hz.hd.u
    if point.r_dev_q is not None:
        if u.r_dev is None or r_ranges is None:
            raise ValueError(
                "refused: lever r_dev: the run has no developer parking terms "
                "(benchmark 4 parking)"
            )
        lo = np.asarray(r_ranges[0], dtype=np.float64)
        hi = np.asarray(r_ranges[1], dtype=np.float64)
        r = lo + float(point.r_dev_q) * (hi - lo)
        u = dataclasses.replace(
            u, r_dev=np.ascontiguousarray(np.broadcast_to(r, np.shape(u.r_dev)))
        )
    if point.beta_q is not None:
        points = (
            protocol.beta_rule(*FITTED_PROTOCOL).sweep_points
            if hz.beta is not None
            else hazard_run.PLANTED_SWEEP_POINTS
        )
        inputs, _ = hazard_run.sweep_inputs(hz.params, fips, points=points)
        at = float(point.beta_q) * (len(inputs) - 1)
        if abs(at - round(at)) > 1e-9:  # never a silent snap to a neighbour beta
            raise ValueError(
                f"beta quantile {point.beta_q} is not a position of the "
                f"{len(inputs)}-point fitted beta sweep"
            )
        b, alpha = inputs[round(at)]
        u = dataclasses.replace(
            hazard_draws.with_alpha(u, alpha), beta=np.full(u.n, float(b))
        )
    return u


def _hazard_u(
    s: AssumptionSet,
    fips: Sequence[str],
    loaded: Mapping[str, Any],
    parts: Sequence[AtomSet],
    n_draws: int,
    seed: int,
    r_ranges: tuple[list[float], list[float]] | None = None,
    point: LeverPoint | None = None,
) -> tuple[_Hazard, Any, str | None, list[str]]:
    """The hazard inputs of a 2.x run and its draws with the ADU alpha (D-1.41, lead
    decision "ADU alpha": alpha_ADU per draw from the drawn rate; without a
    registered adu_rate a real run fits no ADU and publishes none), the reason no
    ADU number is published (None when fitted) and the ADU labels. V28b: one step
    for the run (_hazard_sim) and the parcel card (run_hazard). point (V25,
    b2p.levers) moves one lever: its draws are changed before the ADU fit."""
    hz = _hazard_setup(s, fips, loaded, parts, n_draws, seed, r_ranges)
    rate_prior, adu_labels = hazard_run.adu_rate_of(
        *FITTED_PROTOCOL, planted=hazard_run.planted_run(hz.params)
    )
    u = hz.hd.u if point is None else _point_draws(hz, fips, r_ranges, point)
    refused: str | None = hazard_run.ADU_NOT_FITTED
    if rate_prior is not None:
        rate = hazard_run.adu_rate_draws(hz.hd.uniforms, rate_prior)
        alpha_adu, more = hazard_run.fit_alpha_adu(
            *hz.regrouped, u, rate, county_order=fips
        )
        u = dataclasses.replace(u, alpha_adu=alpha_adu)
        adu_labels += more
        refused = None
    return hz, u, refused, adu_labels


@dataclass(frozen=True)
class RunHazard:
    """A finished 2.x run's draws for one-lot evaluation (V28b, the A1-7 parcel
    card): its manifest, county fips in draw order, the draws with the ADU alpha,
    the run's own methods (resolved from its manifest, never a default) and its
    deterministic folders (one per county chunk)."""

    manifest: RunManifest
    fips: list[str]
    u: Any
    methods: registry.Resolved
    dets: list[Path]

    @property
    def draws(self) -> int:
        return int(self.manifest.draws)

    @property
    def option_rule(self) -> str:
        return str(self.methods.methods["option_rule"])


def run_hazard(run_dir: Path, data: Path | None = None) -> RunHazard:
    """Return the draws a finished 2.x run used, made again from its own atom tables
    and replay file (as reproduce_from_atoms does; each is checked against the run
    manifest's sha), its assumption set and fitted files (checked by their input
    hashes). Refuse (ValueError) a 1.x run, a run without atom tables and an input
    that changed."""
    path = _manifest_path(run_dir)
    m = RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if m.methods is None:
        raise ValueError(f"refused: run {m.run_id} names no methods map")
    names = sorted(
        k for k in m.outputs
        if k.startswith(f"{atomstore.ATOM_DIR}/") and k.endswith(".parquet")
    )  # fmt: skip
    if atomstore.REPLAY_FILE not in m.outputs:
        raise ValueError(f"refused: run {m.run_id} has no atom tables or replay file")
    bodies: dict[str, bytes] = {}
    for name in [*names, atomstore.REPLAY_FILE]:
        body = (path.parent / name).read_bytes()
        if hashlib.sha256(body).hexdigest() != m.outputs[name]:
            raise ValueError(f"refused: {name} differs from the run manifest's sha")
        bodies[name] = body
    root = (data or data_dir()).resolve()
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        raise ValueError(f"refused: {path} must name exactly one assumption set file")
    kept = m.model_copy(
        update={"inputs": [i for i in m.inputs if i.role in ("assumptions",
                                                              "assumption_key",
                                                              "fitted")]}
    )  # fmt: skip
    changed = [
        x for x in check_inputs(kept, root) if not x.startswith("added layer_snapshot")
    ]
    if changed:
        raise ValueError(f"refused: run {m.run_id} inputs changed: {changed}")
    s = load_assumptions(resolve_input(named[0].path, root))
    if major(s) < 2:
        raise ValueError(f"refused: run {m.run_id} is not a 2.x run")
    fips = [COUNTY_FIPS[n] for n in m.counties]
    replay = json.loads(bodies[atomstore.REPLAY_FILE])
    tables = {Path(n).stem: pq.read_table(pa.BufferReader(bodies[n])) for n in names}
    found = atomstore.rebuild(tables, replay)
    ctx = replay["run"]
    r_ranges = (
        None if ctx["r_ranges"] is None
        else ([float(x) for x in ctx["r_ranges"][0]],
              [float(x) for x in ctx["r_ranges"][1]])
    )  # fmt: skip
    fitted = {str(i.key): i.sha256 for i in m.inputs if i.role == "fitted"}
    planted = any(
        json.loads((FITTED_DIR / Path(i.path).name).read_bytes()).get("planted")
        for i in m.inputs
        if i.role == "fitted"
    )
    loaded, _ = _fitted_inputs(m.counties, fitted, planted)
    _, u, _, _ = _hazard_u(s, fips, loaded, [found], m.draws, m.seed, r_ranges)
    dets = sorted(p for p in (path.parent / DETERMINISTIC).iterdir() if p.is_dir())
    if not dets:
        raise ValueError(f"refused: run {m.run_id} has no deterministic folder")
    return RunHazard(m, fips, u, registry.resolve(m.methods), dets)


def _hazard_sim(
    s: AssumptionSet,
    fips: Sequence[str],
    loaded: Mapping[str, Any],
    parts: Sequence[AtomSet],
    ceilings: Mapping[str, float],
    methods: Mapping[str, str],
    n_draws: int,
    seed: int,
    r_ranges: tuple[list[float], list[float]] | None = None,
    point: LeverPoint | None = None,
) -> tuple[
    Simulated, list[str], str | None, tuple[float, float] | None, list[str],
    places.PlaceRollup, float, AtomSet,
]:  # fmt: skip
    """Return the 2.x simulation (b2p.hazard_run), the labels the run prints, the
    reason no ADU number is published (None when the ADU class is fitted), the
    meaningful-effect thresholds, the fit notes (unfit or zero-target classes), and
    the place rollup (A2-10, V23) with its exactness-gate gap (b2p.places.check
    raises above the gate), and the merged atom set the hazard read (V23: the atom
    tables and the replay file are made from it, so no second merge; b2p.atomstore,
    V23). The beta sweep is its own job (run_sweep). point (V25, b2p.levers) moves
    one lever: its draws are changed before the ADU fit, its overrides reach the
    hazard; None is the run itself, byte for byte."""
    hz, u, refused, adu_labels = _hazard_u(
        s, fips, loaded, parts, n_draws, seed, r_ranges, point
    )
    params, hd, found, regrouped = hz.params, hz.hd, hz.found, hz.regrouped
    resolved = registry.resolve(methods)
    sim = hazard_run.simulate(
        found, u, ceilings, resolved, regrouped=regrouped,
        new_plat={c: params[c].new_plat for c in fips}, cells=True,
        overrides=None if point is None else point.overrides,
    )  # fmt: skip
    sim = dataclasses.replace(sim, replicate=hd.replicate)  # D-4.7: RQMC SEs
    # A2-10 (V23, STATUS "A2-10 rollup owner"): per place and draw, gated against
    # the county per draw before anything is written
    rolled = places.rollup(found, ceilings, resolved, sim)
    gap = places.check(rolled, sim)
    meaningful, se_labels = hazard_run.meaningful_of(*FITTED_PROTOCOL)
    labels = sorted({f"{c}: {x}" for c in fips for x in params[c].labels})
    notes = hazard_run.fit_notes(params, fips)
    return (
        sim,
        labels + hz.labels + adu_labels + se_labels,
        refused,
        meaningful,
        notes,
        rolled,
        gap,
        found,
    )


def _ledger_shas(rule_paths: Sequence[Path], data: Path) -> dict[str, str] | None:
    """Return {rules input path: sha256 of the clause ledger beside it} for each rules
    file with a regular-file ledger (b2p.compiler.ledger.ledger_paths), or None when
    none has one (V27, lead decision 2026-11-22: a recorded input, not in run_hash)."""
    from b2p.compiler.ledger import ledger_paths

    out: dict[str, str] = {}
    for p in rule_paths:
        ledger = ledger_paths(p)[0]
        if ledger.is_file() and not ledger.is_symlink():
            out[_shown_in(p, data)] = _sha256(ledger)
    return out or None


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
    fitted: Mapping[str, str] | None = None,
    allow_planted: bool = False,
    layers_off: Sequence[str] = (),
    variant_of: str | None = None,
    methods_map: Mapping[str, str] | None = None,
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
            fitted,
            allow_planted,
            layers_off,
            variant_of,
            methods_map,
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
    fitted: Mapping[str, str] | None = None,
    allow_planted: bool = False,
    layers_off: Sequence[str] = (),
    variant_of: str | None = None,
    methods_map: Mapping[str, str] | None = None,
) -> Path:
    """Run the simulation and return the run folder <out>/<run_id>.

    A 2.x assumption set runs the fitted hazard (V21, D-4.10): fitted maps each
    county fips to the sha of its fitted-parameter file (b2p.fitted), whose sha is
    a run input (role "fitted"); a planted file runs only with allow_planted. The
    outcome is the five-year permitted units (D-1.1), so the metric must be
    permits_authorized and the horizon 5.

    draws, seed and chunk default to simulation_draws, simulation_seed and
    simulation_counties_per_chunk of the assumption set (default fl-2026q3.yaml), and
    chunk to B2P_COUNTIES_PER_CHUNK before that (the machine's memory setting); the
    outcome metric is a run setting. The folder appears whole or not at all; an
    output path with a .. part is refused. Results JSON is canonical, so the same
    inputs give the same bytes. When <out>/<run_id> already exists (an earlier or a
    concurrent identical run), it is verified (b2p.reuse.verify_run_folder) and
    returned; one that does not verify raises ValueError and is never written.
    nonce names this run's scratch folder .tmp-<run_id>-<nonce>: the API passes its
    job id, else a fresh uuid4 hex is used.
    """
    started = _now()
    dirty = git_dirty_soon()  # V21 WP2: off the critical path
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
    off = layerset.check(layers_off)  # V25b: refuse before anything runs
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
        if chunk is None:  # the caller's size, else the machine's, else the set's
            chunk = env_counties_per_chunk()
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
        stamp_share, stamp_label = partial_share(s)  # V21 WP3 part 2 (D-2.6)
        # team lead decision 2026-11-22: the demand-limited threshold (2.x only)
        limit_share, limit_label = demand_limited_share(s)
        files = _file_inputs(rule_paths, ids, assumptions_path, root)
        layers, snapshots = _layer_inputs()
        methods = resolve_methods(s)
        v2 = major(s) >= 2
        if methods_map is not None:  # V25b WP2 (A2-M5): a method-variant run
            if not v2:
                raise ValueError(
                    "refused: a method variant needs a 2.x assumption set (a 1.x set "
                    "reads its methods from its switches)"
                )
            registry.resolve(methods_map)  # every slot, registered, runnable
            methods = dict(sorted(methods_map.items()))
        loaded_fitted: dict[str, Any] = {}
        if v2:
            if metric != "permits_authorized":
                raise ValueError(
                    f"refused: metric {metric} is {hazard_run.NOT_DEFINED}"
                )
            if horizon != hazard_run.PERIOD_YEARS:
                raise ValueError(
                    f"refused: horizon {horizon}; a 2.x run is the five-year total "
                    "(D-1.1)"
                )
            loaded_fitted, fitted_inputs = _fitted_inputs(
                numbers, fitted, allow_planted
            )
            files = files + fitted_inputs
        con, lock_sha, listed, stamp = opening.result()
        # V21 (lead): a fitted file fitted on another data.lock is a warning, never a
        # refusal (its inputs are the fit's only)
        fit_warnings = fit_lock_warnings(loaded_fitted, lock_sha)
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
                    # V25b (A1-4, lead Q4): only a variant holds its layer set
                    **({"layers_off": list(off)} if off else {}),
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
        # V21 WP3 (ARCH-14): the chunk checkpoints of this run, kept across a kill;
        # old checkpoint folders of other runs here are swept first.
        checkpoint.sweep(out)
        ck = checkpoint.folder(out, run_id)
        lines.append(
            f"run {run_id}: counties {_chunk_key(numbers)}, "
            f"scenarios {', '.join(ids)}, {n_draws:,} draws, seed {n_seed}, "
            f"metric {metric}, horizon {horizon} years, {size} counties per chunk"
        )
        lines.extend(f"warning: {w}" for w in fit_warnings)
        # Raises if another run holds this name; then nothing is removed. The mkdir
        # and the draft (one small file pinning the data generation while the run
        # reads it) are made under the generation lock held shared (review round 5,
        # BUG-1).
        start_sha = retention.start_run(scratch, root, run_id=run_id)
    except BaseException:
        if con is not None:
            con.close()
        raise
    ck_fd = checkpoint.hold(ck)  # identical runs share it (released below)
    published = False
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
        set_aside_rent: dict[str, dict[str, dict[str, int | None]]] = {}  # V25
        adu_counts: dict[str, dict[str, Any]] = {}  # V25 row 10 (D-1.40)
        hard_cells: list[dict[str, Any]] = []
        hard_year: Any = None
        found_parts: list[AtomSet] = []
        r_ranges: tuple[list[float], list[float]] | None = None
        det_names: list[str] = []
        for i, part in enumerate(_chunks(numbers, size)):
            _check_store(listed, stamp)  # also covers gc between open and the pin
            part_fips = [COUNTY_FIPS[n] for n in part]
            saved = _saved_chunk(ck, run_id, part_fips)
            read: Any = None
            if saved is not None:
                det = ck / DETERMINISTIC / str(saved["det"])
            else:
                det, read = run_deterministic_with_parcels(
                    part,
                    [str(p) for p in rule_paths],
                    ck / DETERMINISTIC,  # kept with the checkpoints (V21 WP3)
                    root,
                    assumptions=assumptions_path,
                    draft=False,  # this run's own draft covers its chunks
                    store_lock=lock_sha,  # read up front; the chunk refuses another
                    con=con,  # the run's one store connection (None: no stamp)
                    settings=RunSettings(layers_off=off) if off else None,
                )
            det_names.append(det.name)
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
            for f, c in (run.get("adu_baseline") or {}).items():  # V25 row 10
                have = adu_counts.setdefault(
                    f, {"use_codes": c["use_codes"], "eligible_lots": 0,
                        "not_allowed": {"lots": 0, "jurisdictions": []},
                        "unknown": {"lots": 0, "jurisdictions": []}},
                )  # fmt: skip
                have["eligible_lots"] += int(c["eligible_lots"])
                for k in ("not_allowed", "unknown"):
                    have[k]["lots"] += int(c[k]["lots"])
                    have[k]["jurisdictions"] = sorted(
                        {*have[k]["jurisdictions"], *c[k]["jurisdictions"]}
                    )
            for info in run["scenarios"]:  # V25: summed over the chunks' counties
                for f, r in (info.get("set_aside_rent") or {}).items():
                    have = set_aside_rent.setdefault(str(info["id"]), {}).setdefault(
                        f, {"parcels": 0, "measured": 0, "cap_below_market": 0}
                    )
                    for k, v in have.items():  # a chunk without measured: None
                        got = r.get(k)
                        have[k] = None if v is None or got is None else v + int(got)
            if run.get("lock_sha") != lock_sha:
                raise ValueError(REBUILT)
            found: AtomSet | None = None
            if v2:  # V21: the hazard reads the chunk's atoms (b2p.atoms)
                found = (
                    saved["atoms"]
                    if saved is not None
                    else run_atoms(
                        det, root, place_key=place_key, table=read, layers_off=off
                    )
                )
                found_parts.append(found)
                r_ranges = _rdev_ranges(det, r_ranges)
            parcels.append(_parcels_input(part, str(run["parcels"]["hash"])))
            hard = run.get("hard_cost") or {}
            hard_cells += hard.get("cells", [])
            hard_year = hard.get("year", hard_year)
            store_prints.append((run.get("store_fingerprint"), run.get("store_stamp")))
            for group, names in sorted(run["outputs"].items()):
                for name, sha in sorted(names.items()):
                    outputs[f"{DETERMINISTIC}/{i}/{group}/{name}"] = str(sha)
            if saved is None:
                chunk_ties = numprint.Ties(ties.window)
                piece = build(
                    det, ids, hsettings, root, read, place_key=place_key,
                    ties=chunk_ties,
                )  # fmt: skip
                near = chunk_ties.records()
                checkpoint.write(
                    ck, run_id, part_fips,
                    {"det": det.name, "det_files": checkpoint.file_shas(det),
                     "piece": piece, "atoms": found, "ties": near},
                )  # fmt: skip
            else:
                piece, near = saved["piece"], saved["ties"]
            ties.absorb(near)
            h = piece if h is None else merge(h, piece)
            flags.update(read_county_flags(det, ids, share))
            for sc in ids:
                funnel_parts[sc].append(read_funnel(det, sc))
            mark = tick(f"chunk {_chunk_key(part)}: deterministic and histograms", mark)
        if h is None:  # unreachable: checked_counties never returns an empty list
            raise ValueError("no county to run")
        for name in det_names:  # the published run holds its chunks' folders
            checkpoint.link_tree(
                ck / DETERMINISTIC / name, scratch / DETERMINISTIC / name
            )
        fips = [COUNTY_FIPS[n] for n in numbers]
        flags = one_county_set(flags)  # D-2.6: one county set per run
        if stamp_label is not None:
            lines.append(f"label: {stamp_label}")
        variant_labels = layerset.labels(off)  # V25b: every fallback stamped
        # V25b WP2 (A2-M5): a methods map given; [] when it is the defaults
        method_labels = (
            registry.variant_labels(methods) if methods_map is not None else []
        )
        variant_labels = [*variant_labels, *method_labels]
        lines.extend(f"label: {x}" for x in variant_labels)
        # V20-check (D-1.14): the BEBR identity floored at observed permits; the
        # basis of each county (L, window, binding side) goes into run.log
        found_ceilings = ceiling_bases(root, fips, con=con)
        ceilings = {c: b.annual for c, b in found_ceilings.items()}
        lines.extend(b.line() for _, b in sorted(found_ceilings.items()))
        # D-2.1 (V20-complete): the parcel universe log, on the run's own connection
        universe = canonical_bytes(universe_log(root, numbers, con=con))
        # Every store read is done: the files must still carry the open's stamp, so
        # all chunks and the ceilings read one generation. The chunks' store
        # fingerprint holds for this run only when no write landed since either.
        _check_store(listed, stamp)
        if con is not None:
            con.close()
        store_print = _store_print_kept(store_prints, listed)
        chosen = cast(Metric, metric)
        notes: list[str] = []  # V21: fit notes (2.x only)
        builder_floor: BuilderFloor | None = None  # V30 F1 (2.x only)
        adu_pooled: dict[str, hazard_run.Pooled] | None = None  # V25 A4 (2.x only)
        place_body = b""
        atom_bodies: dict[str, bytes] = {}
        if v2:
            (
                sim, labels, adu_refused, meaningful, notes, rolled, gap, merged,
            ) = _hazard_sim(
                s, fips, loaded_fitted, found_parts, ceilings, methods, n_draws,
                n_seed, r_ranges,
            )  # fmt: skip
            lines.extend(f"label: {x}" for x in labels)
            notes = [*notes, *variant_labels]  # V25b: beside every headline
            lines.extend(f"note: {x}" for x in notes)
            adu_pooled = hazard_run.pooled_of(labels)
            if limit_label is not None:
                lines.append(f"label: {limit_label}")
            # Lead F1 (2026-11-22, D-1.39 (d)): the option rule's registered e0
            # against the top of the fitted files' e range (their e_to_beta).
            builder_floor, no_floor = hazard_run.floor_of(
                *FITTED_PROTOCOL, methods["option_rule"],
                max(e for c in fips for e, _ in loaded_fitted[c].e_to_beta),
            )  # fmt: skip
            if builder_floor is not None:
                lines.append(f"label: {builder_floor.label}")
            if no_floor is not None:
                lines.append(f"note: {no_floor}")
            mark = tick("hazard draws and simulation", mark)
            place_body = places.table_bytes(rolled)
            place_ipc = places.ipc_bytes(rolled)
            lines.append(
                f"place rollup: {len(rolled.rows)} rows, gate gap {gap:.3e} "
                f"(<= {places.GATE_REL:g}), {place_ipc:,} IPC bytes"
            )
            # B9 (V23): the atom tables, release Parquet per county; the cap is on
            # the Arrow IPC bytes of atoms plus places (D-4.4, ARCH-10)
            tables = atomstore.county_tables(merged)
            atom_bodies = {c: atomstore.parquet_bytes(t) for c, t in tables.items()}
            by_county = {c: len(atomstore.ipc_file(t)) for c, t in tables.items()}
            over, store_layout = atomstore.layout(by_county, place_ipc)
            lines.append(
                f"atom store: {sum(t.num_rows for t in tables.values()):,} atoms, "
                f"{sum(by_county.values()):,} IPC bytes + {place_ipc:,} place bytes, "
                f"cap {CAP_BYTES:,}: {store_layout}"
                + (" (live lane refused for the shard over the cap)" if over else "")
            )
            # D-2.6 (V25 row 33): the atoms counted per county, with the timers
            lines.append(
                "atoms by county: "
                + ", ".join(f"{c}={tables[c].num_rows}" for c in sorted(tables))
            )
            mark = tick("place rollup and atom store", mark)
            cap_fix = None
            counts = county_counts(h)
            lines.append(f"label: {hazard_run.TORNADO_LABEL}")
            funnels = {sc: _merged_funnel(funnel_parts[sc], sc) for sc in ids}
            county, state, adu_rows, plat_rows, se_rows = _v2_results(
                sim, flags, counts, funnels, ids, chosen, stamp_share, adu_refused,
                meaningful, notes, limit_share,
            )  # fmt: skip
            # V23 WP3 (B15b, D-4.9): the rest of reproduce --from-atoms
            atom_bodies[atomstore.REPLAY_FILE] = atomstore.replay_bytes(
                merged, fips,
                _replay_context(
                    flags, counts, funnels, r_ranges, ceilings, stamp_share, ids,
                    adu_refused, meaningful,
                ),
            )  # fmt: skip
            mark = tick("aggregation", mark)
        else:
            frame = draw_frame(s, n_draws, n_seed, r_dev=h.rdev is not None)
            sim = simulate(h, frame, s, ceilings, horizon, ties)
            mark = tick("draws and simulation", mark)
            # No own stage timer: the cap fix count takes under 1 ms on Alachua, a
            # 3-decimal timer reads 0.000 and the bench baseline rejects a zero median;
            # its time lands in the next stage.
            cap_fix = cap_fix_report(h, frame, sim)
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
            state = state_results(
                sim, flags, funnels, tornadoes, chosen, partial_share=stamp_share
            )
            mark = tick("aggregation and tornado", mark)
        # V30 (main): the per-draw outcome table of every run, 1.x and 2.x alike
        frame_sha = frame_hash(n_seed, n_draws, stochastic_keys(s))
        per_draw = outcome_draws(sim, flags, chosen, frame_sha)
        content = _content(
            state, county, (adu_rows, plat_rows, se_rows) if v2 else None
        )
        prints: dict[str, Any] = {}
        for name in content:
            body = canonical_bytes(content[name])
            (scratch / name).write_bytes(body)
            outputs[name] = hashlib.sha256(body).hexdigest()
            prints[name] = numprint.json_print(json.loads(body))
        (scratch / PARCEL_UNIVERSE_FILE).write_bytes(universe)
        outputs[PARCEL_UNIVERSE_FILE] = hashlib.sha256(universe).hexdigest()
        prints[PARCEL_UNIVERSE_FILE] = numprint.json_print(json.loads(universe))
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
        if v2:  # A2-10 (V23): the per-place per-draw table, hashed like the others
            (scratch / places.PLACE_FILE).write_bytes(place_body)
            outputs[places.PLACE_FILE] = hashlib.sha256(place_body).hexdigest()
            # V30 (checker 2026-11-22): the unit the app reads, from the same rollup
            # and the run's own outcome draws, hashed and fingerprinted like the others
            unit_body = _place_unit_bytes(rolled, per_draw, root, run_id)
            (scratch / places.PLACE_UNIT_FILE).write_bytes(unit_body)
            outputs[places.PLACE_UNIT_FILE] = hashlib.sha256(unit_body).hexdigest()
            prints[places.PLACE_UNIT_FILE] = numprint.json_print(json.loads(unit_body))
            (scratch / atomstore.ATOM_DIR).mkdir(exist_ok=True)
            for fp, body in sorted(atom_bodies.items()):  # D-4.9: sha in the manifest
                name = (
                    fp if fp == atomstore.REPLAY_FILE
                    else f"{atomstore.ATOM_DIR}/{fp}.parquet"
                )  # fmt: skip
                (scratch / name).write_bytes(body)
                outputs[name] = hashlib.sha256(body).hexdigest()
        tick("write results", mark)
        manifest = RunManifest(
            run_id=run_id,
            engine_version=__version__,
            git_commit=git_commit(),
            git_dirty=dirty.result(),
            warnings=fit_warnings,
            fit_notes=notes,
            # F7 (Q2): a 1.x run computes the one-at-a-time tornado; a 2.x run none.
            analyses=[] if v2 else [analysis_ref("tornado_oat")],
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
            demand_limited=(
                {
                    r.scenario: DemandLimitedSummary(
                        ceiling_binds_share=r.ceiling_binds_share,
                        demand_limited=r.demand_limited,
                        demand_limited_label=r.demand_limited_label,
                        threshold=limit_share,
                        threshold_label=limit_label,
                    )
                    for r in state
                    if r.ceiling_binds_share is not None
                    and r.demand_limited is not None
                }
                if v2
                else None
            ),
            builder_floor=builder_floor,
            adu_pooled=adu_pooled,
            set_aside_rent=(
                {
                    sc: {f: SetAsideRent.model_validate(r) for f, r in rows.items()}
                    for sc, rows in set_aside_rent.items()
                }
                or None
            ),
            adu_baseline=(
                {
                    f: AduBaseline.model_validate(c)
                    for f, c in sorted(adu_counts.items())
                }
                or None
            ),
            layer_variant=(
                LayerVariant(
                    parent=variant_of,
                    layers_off=list(off),
                    labels=layerset.labels(off),
                )
                if off
                else None
            ),  # fmt: skip
            method_variant=(
                MethodVariant(
                    parent=variant_of,
                    methods={
                        k: v
                        for k, v in methods.items()
                        if v != registry.default_methods()[k]
                    },
                    labels=method_labels,
                )
                if method_labels
                else None
            ),  # fmt: skip
            ledgers=_ledger_shas(rule_paths, root),
        )
        # A 1.x manifest has no demand summary; a run off the floor (every 1.x run)
        # no builder_floor key (V30 G2), and a run with no clause ledger no ledgers
        # key (V27), so those manifests' bytes do not change.
        left_out = {
            k
            for k in (
                "demand_limited",
                "builder_floor",
                "adu_pooled",
                "set_aside_rent",
                "adu_baseline",
                "ledgers",
                "layer_variant",
                "method_variant",
            )
            if getattr(manifest, k) is None
        }
        (scratch / "manifest.json").write_bytes(
            canonical_bytes(manifest.model_dump(mode="json", exclude=left_out or None))
        )
        # V30 fresh e2e F4, F13: the headline summary b2p run simulate prints, with
        # the demand-limited, ADU and floor lines, recorded before the footer.
        lines.extend(
            f"summary: {x}"
            for x in summary_lines(
                [r.model_dump(mode="json") for r in state],
                [r.model_dump(mode="json") for r in adu_rows] if v2 else None,
                None if builder_floor is None else builder_floor.label,
                chosen,
                manifest.horizon_years,
            )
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
        published = True  # the checkpoints are done; removed below when alone
    finally:
        # A run that ends unpublished (failed, cancelled) still removes the folder
        # when the run is published (an identical twin did): nothing is left to resume.
        checkpoint.release(ck, ck_fd, remove=published or os.path.isdir(final))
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
    for item in by_role.get("fitted", []):  # V21: content-addressed by its name
        path = FITTED_DIR / Path(item.path).name
        if path.is_file():
            body = path.read_bytes()
            now.append(
                item.model_copy(update={"sha256": hashlib.sha256(body).hexdigest()})
            )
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


def load_atoms_run(
    manifest_path: Path,
    data: Path | None = None,
    tables: Mapping[str, pa.Table] | None = None,
    roots: Sequence[Path] = (),
) -> AtomsRun:
    """Read and check what a 2.x run's atom tables and replay file give back (V23
    WP3), for reproduce_from_atoms and the lever points (V25 WP1, WP3).

    No parcel, rule or store is read: the atoms (atoms/<fips>.parquet) and the
    replay file (atoms/replay.json) are checked against their sha in the run
    manifest, the assumption set and fitted files against their input hashes, and
    the replay's ceilings against the run's ceiling input. tables (the live store's
    mapped tables by release name, each checked against its release sha when it was
    mapped) replace the table reads; the replay file is always read and checked.
    roots are extra input roots the caller vouches for (_confine; V25 walk: the API's
    project folder and assumption set folder, as run_variant takes them).
    """
    path = _manifest_path(manifest_path)
    run_dir = path.parent
    try:
        m = RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ReproduceError(f"cannot read the run manifest {path}: {exc}") from exc
    tables_named = sorted(
        k for k in m.outputs
        if k.startswith(f"{atomstore.ATOM_DIR}/") and k.endswith(".parquet")
    )  # fmt: skip
    if atomstore.REPLAY_FILE not in m.outputs:  # a zero-atom run has no table
        raise ReproduceError(
            f"run {m.run_id} has no atom tables or replay file to reproduce from"
        )
    bodies: dict[str, bytes] = {}
    if tables is not None:  # the live store checked each table's release sha
        absent = [n for n in tables_named if n not in tables]
        if absent:
            raise ReproduceError(
                f"run {m.run_id}: the mapped tables lack {', '.join(absent)}"
            )
    to_read = tables_named if tables is None else []
    for name in [*to_read, atomstore.REPLAY_FILE]:
        try:
            body = (run_dir / name).read_bytes()
        except OSError as exc:
            raise ReproduceError(f"cannot read {name}: {exc}") from exc
        have = hashlib.sha256(body).hexdigest()
        if have != m.outputs[name]:
            raise ReproduceError(
                f"refused: {name} sha {have} differs from the run manifest's "
                f"{m.outputs[name]}"
            )
        bodies[name] = body
    root = (data or data_dir()).resolve()
    _confine(m, root, roots)
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        raise ReproduceError(f"{path} must name exactly one assumption set file")
    kept = m.model_copy(
        update={
            "inputs": [
                i for i in m.inputs
                if i.role in ("assumptions", "assumption_key", "fitted")
            ]
        }
    )  # fmt: skip
    changed = [  # layer snapshots are the parcels' side: not read here
        x for x in check_inputs(kept, root) if not x.startswith("added layer_snapshot")
    ]
    if changed:
        raise ReproduceError(
            f"run {m.run_id} cannot be reproduced from atoms; inputs changed:\n"
            + "\n".join(f"  {line}" for line in changed)
        )
    s = load_assumptions(resolve_input(named[0].path, root))
    if major(s) < 2:
        raise ReproduceError(f"run {m.run_id} is not a 2.x run")
    fips = [COUNTY_FIPS[n] for n in m.counties]
    try:  # a replay file without a key or with a wrong shape is refused by name
        replay = json.loads(bodies[atomstore.REPLAY_FILE])
        by_stem = {
            Path(n).stem: (
                pq.read_table(pa.BufferReader(bodies[n]))
                if tables is None
                else tables[n]
            )
            for n in tables_named
        }
        found = atomstore.rebuild(by_stem, replay)
        ctx = replay["run"]
        replay_fips = list(replay["atoms"]["fips"])
        ceilings = {str(k): float(v) for k, v in ctx["ceilings"].items()}
        r_ranges = (
            None if ctx["r_ranges"] is None
            else ([float(x) for x in ctx["r_ranges"][0]],
                  [float(x) for x in ctx["r_ranges"][1]])
        )  # fmt: skip
        flags = {
            (str(row[0]), str(row[1])): CountyFlags(
                row[2],
                bool(row[3]),
                int(row[4]),
                None if len(row) < 6 else Shares(*(float(x) for x in row[5])),
            )
            for row in ctx["flags"]
        }
        counts = (
            {(a, b, c): float(v) for a, b, c, v in ctx["feasible"]},
            {(a, b, c): float(v) for a, b, c, v in ctx["affected"]},
        )
        funnels = {
            sc: [FunnelStage.model_validate(x) for x in stages]
            for sc, stages in ctx["funnels"].items()
        }
        ids = list(ctx["ids"])
        stamp_share = ctx["stamp_share"]
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise ReproduceError(
            f"run {m.run_id}: the replay file cannot be read ({type(exc).__name__}: "
            f"{exc})"
        ) from exc
    if replay_fips != fips:
        raise ReproduceError(f"run {m.run_id}: the replay file names other counties")
    ceiling_was = [i for i in m.inputs if i.role == "ceilings"]
    if ceiling_was and _ceiling_input(ceilings).sha256 != ceiling_was[0].sha256:
        raise ReproduceError(
            f"run {m.run_id}: the replay ceilings differ from the run's ceiling input"
        )
    fitted = {str(i.key): i.sha256 for i in m.inputs if i.role == "fitted"}
    planted = any(
        json.loads((FITTED_DIR / Path(i.path).name).read_bytes()).get("planted")
        for i in m.inputs
        if i.role == "fitted"
    )
    loaded_fitted, _ = _fitted_inputs(m.counties, fitted, planted)
    return AtomsRun(
        path=path, m=m, s=s, fips=fips, found=found, ceilings=ceilings,
        r_ranges=r_ranges, flags=flags, counts=counts, funnels=funnels, ids=ids,
        stamp_share=stamp_share, loaded=loaded_fitted,
    )  # fmt: skip


def remade(a: AtomsRun, point: LeverPoint | None = None) -> Remade:
    """Return the run's results made again from its atoms (the run's own code from
    _hazard_sim), at one lever point (None: the run itself). The bytes depend only
    on the atoms, the replay and the point, never on where the tables came from."""
    m, s, fips = a.m, a.s, a.fips
    # V25b re-check (lead 2026-11-22): the run's own methods map (a method variant
    # is rebuilt with its map, never the defaults) and its variant stamps, added to
    # the fit notes as the run added them (run_simulation, "beside every headline")
    run_methods = dict(m.methods) if m.methods else resolve_methods(s)
    stamps = [
        *layerset.labels(tuple(m.layer_variant.layers_off) if m.layer_variant else ()),
        *registry.variant_labels(run_methods),
    ]
    sim, _, adu_refused, meaningful, notes, rolled, _, merged = _hazard_sim(
        s, fips, a.loaded, [a.found], a.ceilings, run_methods, m.draws,
        m.seed, a.r_ranges, point=point,
    )  # fmt: skip
    notes = [*notes, *stamps]
    chosen = cast(Metric, m.outcome_metric)
    county, state, adu_rows, plat_rows, se_rows = _v2_results(
        sim, a.flags, a.counts, a.funnels, a.ids, chosen, a.stamp_share,
        adu_refused, meaningful, notes, demand_limited_share(s)[0],
    )  # fmt: skip
    per_draw = outcome_draws(
        sim, a.flags, chosen, frame_hash(m.seed, m.draws, stochastic_keys(s))
    )
    return Remade(
        state=state, county=county, extras=(adu_rows, plat_rows, se_rows),
        rolled=rolled, merged=merged, per_draw=per_draw, adu_refused=adu_refused,
        meaningful=meaningful,
    )  # fmt: skip


def reproduce_from_atoms(
    manifest_path: Path, data: Path | None = None, out: Path | None = None
) -> ReproduceReport:
    """Re-simulate a 2.x run from its atom tables and replay file and compare every
    output they make (B15b, D-4.9, V23 WP3; load_atoms_run checks the inputs).

    The draws, the hazard, the place rollup and the results are made again (the
    run's own code, remade) and each output's sha compared. out, when given,
    receives the remade files and the run's manifest, so the Figures can be read
    from it (figure.answers_from_run).
    """
    a = load_atoms_run(manifest_path, data)
    path, m, fips, found = a.path, a.m, a.fips, a.found
    r = remade(a)
    state, county, (adu_rows, plat_rows, se_rows) = r.state, r.county, r.extras
    rolled, merged, adu_refused, meaningful = (
        r.rolled, r.merged, r.adu_refused, r.meaningful
    )  # fmt: skip
    flags, counts, funnels, r_ranges = a.flags, a.counts, a.funnels, a.r_ranges
    ceilings, stamp_share, ids = a.ceilings, a.stamp_share, a.ids
    made: dict[str, bytes] = {
        name: canonical_bytes(c)
        for name, c in _content(state, county, (adu_rows, plat_rows, se_rows)).items()
    }
    made[places.PLACE_FILE] = places.table_bytes(rolled)
    made[PARCEL_UNIVERSE_FILE] = canonical_bytes(
        universe_log((data or data_dir()).resolve(), [int(c) for c in m.counties])
    )
    for fp, t in atomstore.county_tables(merged).items():
        made[f"{atomstore.ATOM_DIR}/{fp}.parquet"] = atomstore.parquet_bytes(t)
    made[atomstore.REPLAY_FILE] = atomstore.replay_bytes(
        found, fips,
        _replay_context(
            flags, counts, funnels, r_ranges, ceilings, stamp_share, ids,
            adu_refused, meaningful,
        ),
    )  # fmt: skip
    scratch = Path(tempfile.mkdtemp(prefix="b2p-from-atoms-"))
    try:
        per_draw = r.per_draw
        draws_path = write_outcome_draws(scratch, per_draw, outcome_table(per_draw))
        made[OUTCOME_DRAWS_FILE] = draws_path.read_bytes()
        # V30: the place unit reads the place names of the run's data folder (the
        # root load_atoms_run checked the inputs against)
        root = (data or data_dir()).resolve()
        made[places.PLACE_UNIT_FILE] = _place_unit_bytes(
            rolled, per_draw, root, str(m.run_hash)
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    # V30 F3 and G1: only an output on the allow-list (OPTIONAL_OUTPUTS, added after
    # runs already existed) may be missing from an older manifest and is then not
    # compared; a missing sha of any other output made here is a mismatch.
    keys = sorted(k for k in made if k in m.outputs or k not in OPTIONAL_OUTPUTS)
    mismatched = [
        k for k in keys if m.outputs.get(k) != hashlib.sha256(made[k]).hexdigest()
    ]
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / atomstore.ATOM_DIR).mkdir(exist_ok=True)
        for name, body in made.items():
            b2p_io.atomic_write(out / name, body)
        b2p_io.atomic_write(out / "manifest.json", path.read_bytes())
    return ReproduceReport(
        run_id=m.run_id,
        rerun_id=m.run_id,
        compared=keys,
        mismatched=mismatched,
        draws=m.draws,
        seed=m.seed,
    )  # no store is opened and no run_hash remade, so neither is reported verified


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


def _confine(m: RunManifest, data: Path, extra: Sequence[Path] = ()) -> None:
    """Raise ReproduceError naming every manifest input path that lies outside the
    repo root and the data root (a layer snapshot may also lie in the layers folder),
    so a crafted manifest cannot make reproduce read or hash another file. extra adds
    roots the caller vouches for (V25b: the API's project folder and assumption set
    folder, where an API run's rules and assumptions live)."""
    roots = [REPO.resolve(), data.resolve(), *(Path(r).resolve() for r in extra)]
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


def fit_lock_warnings(loaded: Mapping[str, Any], lock_sha: str | None) -> list[str]:
    """The warnings of fitted files fitted on another data.lock than the run's
    (lead, 2026-11-16): recorded, never refused; the fit inputs are the fit's only."""
    run_on = lock_sha or "no data lock"
    return [
        f"{c}: fitted on data lock {f.data_lock_sha}, run on {run_on}"
        for c, f in sorted(loaded.items())
        if getattr(f, "data_lock_sha", None) not in (None, lock_sha)
    ]


def sweep_folder(run: Path) -> Path:
    """The beta sweep folder of a run folder: <runs>/<run_id>-sweep."""
    return run.parent / f"{run.name}{SWEEP_SUFFIX}"


def sweep_of(run: Path) -> Path | None:
    """The run's published beta sweep folder, or None while there is none (the
    sweep job has not run, or the folder is not whole and of this run)."""
    folder = sweep_folder(run)
    try:
        meta = json.loads((folder / SWEEP_MANIFEST).read_text(encoding="utf-8"))
        body = (folder / BETA_SWEEP_FILE).read_bytes()
    except (OSError, ValueError):
        return None
    if meta.get("run_id") != run.name:
        return None
    if meta.get("beta_sweep_sha256") != hashlib.sha256(body).hexdigest():
        return None
    return folder


SWEEP_MISSING = (
    "refused: the 2.x run {run_id} has no beta sweep yet; every headline carries "
    "its sensitivity to beta (team lead 'e0 denominator and beta'); run "
    "`b2p run sweep {run}` first"
)


def is_2x_run(run: Path) -> bool:
    """True when the run folder's manifest names a 2.x assumption set."""
    m = load_run_manifest(run / "manifest.json")
    return int(str(m.assumptions.version).split(".")[0]) >= 2


def require_sweep(run: Path) -> None:
    """Refuse (ValueError naming `b2p run sweep`) a 2.x run with no whole beta
    sweep: static export, publish and report call this first (lead condition 2,
    V21 3b); a 1.x run passes."""
    if is_2x_run(run) and sweep_of(run) is None:
        raise ValueError(SWEEP_MISSING.format(run_id=run.name, run=run))


@dataclass(frozen=True)
class HazardRun:
    """A published 2.x run's hazard inputs read again (V21 3b loader, shared by the
    beta sweep job and V26-sobol's sensitivity job): the manifest, assumption set,
    counties, fitted files, the store's ceilings (checked against the run's), the
    county flags, the counties with no estimate and the hazard setup (draws, atoms,
    beta) of b2p.runs, with the run's methods resolved and the new plats."""

    manifest: RunManifest
    s: AssumptionSet
    fips: list[str]
    loaded: dict[str, Any]
    ceilings: dict[str, float]
    flags: dict[tuple[str, str], CountyFlags]
    excluded: dict[str, str]
    hz: _Hazard
    methods: Any
    plat: dict[str, Any]


def load_hazard_run(run: Path, data: Path | None = None) -> HazardRun:
    """Read a 2.x run's inputs again (assumptions, fitted files, counties, draws,
    seed, methods; the store must still be the run's generation and give the run's
    ceilings), the atoms from the run's deterministic chunk folders, and set up its
    hazard draws. A 1.x run is refused (ValueError)."""
    m = load_run_manifest(run / "manifest.json")
    root = (data or data_dir()).resolve()
    by_role: dict[str, list[InputHash]] = {}
    for i in m.inputs:
        by_role.setdefault(i.role, []).append(i)
    (a_in,) = by_role["assumptions"]
    s = load_assumptions(resolve_input(a_in.path, root))
    if major(s) < 2:
        raise ValueError(
            "refused: a 1.x run has no fitted hazard to read again (the beta rule "
            "belongs to the 2.x fitted hazard)"
        )
    numbers = list(m.counties)
    fips = [COUNTY_FIPS[n] for n in numbers]
    shas = {str(i.key): i.sha256 for i in by_role.get("fitted", [])}
    loaded: dict[str, Any] = {}
    path, sha_path = FITTED_PROTOCOL
    for c in fips:
        loaded[c] = fitted_files.load(
            c, shas[c], FITTED_DIR, path, sha_path, allow_planted=True
        )  # the run itself was gated on planted files; a planted one is labelled
    con, lock_sha, _, _ = _open_store(root)
    try:
        if lock_sha != m.lock_sha:
            raise ValueError(REBUILT)
        ceilings = read_ceilings(root, fips, con=con)
    finally:
        if con is not None:
            con.close()
    (c_in,) = by_role["ceilings"]
    if _ceiling_input(ceilings).sha256 != c_in.sha256:
        raise ValueError("refused: the store's ceilings differ from the run's")
    dets = {
        tuple(int(c) for c in json.loads((d / "run.json").read_text())["counties"]): d
        for d in sorted((run / DETERMINISTIC).iterdir())
        if d.is_dir()
    }
    parts: list[AtomSet] = []
    r_ranges: tuple[list[float], list[float]] | None = None
    flags: dict[tuple[str, str], CountyFlags] = {}
    share = no_estimate_share(s)
    if m.counties_per_chunk is None or m.methods is None:
        raise ValueError("refused: the run's manifest has no chunk size or methods")
    for chunk in _chunks(numbers, m.counties_per_chunk):
        det = dets[tuple(chunk)]
        # V23 (A2-10): the run's atoms are place-keyed, so the sweep's are too
        parts.append(
            run_atoms(
                det,
                root,
                place_key=True,
                layers_off=m.layer_variant.layers_off if m.layer_variant else (),
            )  # fmt: skip
        )  # V25b (checker B1): a variant's sweep reads its own layer set
        r_ranges = _rdev_ranges(det, r_ranges)
        flags.update(read_county_flags(det, list(m.scenarios), share))
    flags = one_county_set(flags)
    excluded: dict[str, str] = {}
    for (c, _), f in sorted(flags.items()):
        if f.no_estimate_reason is not None:
            excluded.setdefault(c, f.no_estimate_reason)
    hz = _hazard_setup(s, fips, loaded, parts, m.draws, m.seed, r_ranges)
    return HazardRun(
        m, s, fips, loaded, dict(ceilings), flags, excluded, hz,
        registry.resolve(m.methods), {c: hz.params[c].new_plat for c in fips},
    )  # fmt: skip


def run_sweep(run: Path, data: Path | None = None) -> Path:
    """Run the beta sensitivity sweep of a published 2.x run and return its folder
    (V21 3b; team lead "e0 denominator and beta", lead decision (c) + (a)).

    The run's own inputs are read again (assumptions, fitted files, counties,
    draws, seed, methods; the store must still be the run's generation and give the
    run's ceilings), the atoms from the run's deterministic chunk folders. The
    headline is simulated again (settled, the run's bytes), every other sweep beta
    in one dense pass with g priced once (within 1e-12 of settled). An existing
    whole sweep is returned as it is; a 1.x run has none (ValueError)."""
    m = load_run_manifest(run / "manifest.json")
    if not is_2x_run(run):
        raise ValueError(
            "refused: a 1.x run has no beta sweep (the beta rule belongs to the 2.x "
            "fitted hazard)"
        )
    have = sweep_of(run)
    if have is not None:
        return have
    started = time.perf_counter()
    h = load_hazard_run(run, data)
    s, fips, loaded, hz = h.s, h.fips, h.loaded, h.hz
    ceilings, run_methods, plat, excluded = h.ceilings, h.methods, h.plat, h.excluded
    head = hazard_run.simulate(
        hz.found, hz.hd.u, ceilings, run_methods, regrouped=hz.regrouped,
        new_plat=plat,
    )  # fmt: skip
    head = dataclasses.replace(head, replicate=hz.hd.replicate)
    points = (
        protocol.beta_rule(*FITTED_PROTOCOL).sweep_points
        if hz.beta is not None
        else hazard_run.PLANTED_SWEEP_POINTS
    )
    inputs, sweep_labels = hazard_run.sweep_inputs(hz.params, fips, points=points)
    sweeps = hazard_run.beta_sweep(
        hz.found, hz.hd.u, ceilings, run_methods, inputs, head,
        beta=-1.0 if hz.beta is None else hz.beta, regrouped=hz.regrouped,
        new_plat=plat,
    )  # fmt: skip
    label = (
        sweep_labels[0]
        if sweep_labels
        else str(getattr(loaded[fips[0]], "beta_sweep_label", "") or "")
    )
    rows = beta_sweep_results(sweeps, list(m.scenarios), label=label,
                              refused=excluded,
                              demand_threshold=demand_limited_share(s)[0])  # fmt: skip
    body = canonical_bytes([r.model_dump(mode="json") for r in rows])
    meta = {
        "run_id": m.run_id,
        "betas": [b for b, _ in sweeps],
        "headline_beta": hz.beta,
        "label": label,
        "note": hazard_run.SWEEP_NOTE,
        "code_id": package_tree_hash(),
        "beta_sweep_sha256": hashlib.sha256(body).hexdigest(),
        "wall_s": round(time.perf_counter() - started, 3),
    }
    final = sweep_folder(run)
    scratch = run.parent / f"{retention.TMP}sweep-{m.run_id}-{os.urandom(8).hex()}"
    scratch.mkdir()
    try:
        b2p_io.atomic_write(scratch / BETA_SWEEP_FILE, body)
        b2p_io.atomic_write(scratch / SWEEP_MANIFEST, canonical_bytes(meta))
        try:  # exclusive: an identical sweep job that published first wins
            b2p_io.move_dir_new(scratch, final)
        except FileExistsError:
            if sweep_of(run) is None:
                raise
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    log.info("beta sweep of %s written to %s", m.run_id, final)
    return final


VARIANT_INDEX = "index.json"  # V25b (A2): <runs>/index.json, every variant's row


def _append_variant(runs_dir: Path, row: dict[str, Any]) -> None:
    """Append row to <runs_dir>/index.json under an exclusive lock, written whole by
    an atomic rename; an equal row already there is not added twice."""
    import fcntl

    lock = runs_dir / (VARIANT_INDEX + ".lock")
    with open(lock, "a+b") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        path = runs_dir / VARIANT_INDEX
        body: Any = {"variants": []}
        if path.exists():
            try:
                body = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                body = None
            if not isinstance(body, dict) or not isinstance(body.get("variants"), list):
                raise ValueError(
                    f"refused: {path} is not a runs index (a JSON object with a "
                    "variants list); check it, it was left as it is"
                )
        if row not in body["variants"]:
            body["variants"].append(row)
            b2p_io.atomic_write(path, canonical_bytes(body))


def _variant_parent(m: RunManifest) -> str | None:
    """The parent a variant run records (its layer or method record), else None."""
    rec = m.layer_variant or m.method_variant
    return rec.parent if rec else None


def run_variant(
    parent: Path,
    change: str | None = None,
    data: Path | None = None,
    method: str | None = None,
    nonce: str | None = None,
    roots: Sequence[Path] = (),
) -> Path:
    """Run a variant of a published run on one axis: layers (AMENDMENT-A1 A1-4) or
    methods (AMENDMENT-A2 A2-M5); session V25b.

    parent is the run folder (or its manifest.json). change is comma separated -id
    (turn the layer off) or +id (back on) against the parent's layer set; method is
    <slot>=<id> against the parent's methods map (b2p.methods.variant_map). Exactly one
    is given; the other axis keeps the parent's value. Same rules, assumptions, seed,
    draws, counties and fitted files as the parent; the fit is not redone (lead Q3).
    The variant goes next to the parent and is appended to index.json; a change back
    to the parent's set or map returns the parent's folder (same run_hash, reused,
    never edited). nonce names the scratch folder as in run_simulation (the API passes
    its job id); roots are extra input roots the caller vouches for (_confine). Raise
    ValueError (starting "refused:") for both or neither axis, a
    change layerset or b2p.methods refuses, or a parent whose inputs changed."""
    if (change is None) == (method is None):
        raise ValueError(
            "refused: a variant changes exactly one axis: give --layers or --method"
        )
    path = _manifest_path(parent)
    m = RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if path.parent.name != m.run_id:  # the variant goes next to the parent folder
        raise ValueError(
            f"refused: {path} is not in its run folder <runs>/{m.run_id}/, so the "
            "variant has no runs folder to go in"
        )
    before = tuple(m.layer_variant.layers_off) if m.layer_variant else ()
    if m.methods is None:
        raise ValueError(f"refused: run {m.run_id} has no methods map; re-run it")
    if change is not None:
        off, chosen = layerset.changed(before, change), dict(m.methods)
    else:
        off, chosen = before, registry.variant_map(m.methods, str(method))
    root = (data or data_dir()).resolve()
    _confine(m, root, roots)
    changed = check_inputs(m, root)
    if changed:
        raise ValueError(
            f"refused: run {m.run_id} changed inputs since it ran, so no variant: "
            + "; ".join(changed)
        )
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        raise ValueError(f"refused: {path} must name exactly one assumption set file")
    fitted = {str(i.key): i.sha256 for i in m.inputs if i.role == "fitted"} or None
    planted = any(
        json.loads((FITTED_DIR / Path(i.path).name).read_bytes()).get("planted")
        for i in m.inputs
        if i.role == "fitted"
    )
    # A methods map goes on only on the methods axis or from a method-variant parent
    # (a 1.x parent keeps its switches); the 2.x default map runs as a plain run.
    given = method is not None or m.method_variant is not None
    is_variant = bool(off) or (given and bool(registry.variant_labels(chosen)))
    runs_dir = path.parent.parent
    folder = run_simulation(
        m.counties,
        [str(resolve_input(i.path, root)) for i in m.inputs if i.role == "rules"],
        runs_dir,
        draws=m.draws,
        seed=m.seed,
        metric=m.outcome_metric,
        data=root,
        chunk=m.counties_per_chunk,
        assumptions=resolve_input(named[0].path, root),
        fitted=fitted,
        allow_planted=planted,
        layers_off=off,
        variant_of=m.run_id if is_variant else None,
        methods_map=chosen if given else None,
        nonce=nonce,
    )
    if is_variant and folder != path.parent:
        row: dict[str, Any] = {
            "run_id": folder.name,
            "parent_run_hash": m.run_id,
            "variant_kind": "layers" if change is not None else "methods",
            "change": change if change is not None else method,
        }
        if change is not None:
            row["layers_off"] = list(off)
        else:
            row["methods"] = chosen
        _append_variant(runs_dir, row)
    return folder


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
    fitted = {str(i.key): i.sha256 for i in m.inputs if i.role == "fitted"} or None
    planted = any(
        json.loads((FITTED_DIR / Path(i.path).name).read_bytes()).get("planted")
        for i in m.inputs
        if i.role == "fitted"
    )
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
            fitted=fitted,
            allow_planted=planted,  # the same file the run read (checked above)
            # V25b: a layer-variant run re-runs with its own layer set
            layers_off=tuple(m.layer_variant.layers_off) if m.layer_variant else (),
            variant_of=_variant_parent(m),
            # V25b WP2: a method-variant run re-runs with its own methods map
            methods_map=m.methods if m.method_variant else None,
        )
        new = RunManifest.model_validate(
            json.loads((again / "manifest.json").read_text(encoding="utf-8"))
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    keys = sorted(set(m.outputs) | set(new.outputs))
    mismatched = [k for k in keys if m.outputs.get(k) != new.outputs.get(k)]
    if m.lock_sha is not None:  # F7 Q1: the store the re-run read has the run's lock
        keys.append("lock_sha")
        if new.lock_sha != m.lock_sha:
            mismatched.append("lock_sha")
    if m.run_hash is not None:  # V04: the re-run must name itself the same
        keys.append("run_hash")
        if new.run_hash != m.run_hash:
            mismatched.append("run_hash")
    return ReproduceReport(
        run_id=m.run_id,
        rerun_id=new.run_id,
        compared=keys,
        mismatched=mismatched,
        draws=m.draws,
        seed=m.seed,
        lock_sha=m.lock_sha,
        run_hash=m.run_hash,
    )
