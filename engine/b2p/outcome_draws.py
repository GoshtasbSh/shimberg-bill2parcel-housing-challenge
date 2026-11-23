"""This module keeps a run's per-draw outcomes so a difference is taken per draw.

Each run folder gets outcome_draws.parquet: per scenario, for the state (county "")
and each county, the bill minus today outcome per draw and today's level per draw,
plus today's shared baseline, and on a 2.x run (lead 2026-11-23, audit of run
c120eab3) the uncapped five-year units of each side per draw (kinds uncapped_bill and
uncapped_today), so the uncapped headline is recomputed from the file. The Figure
builder reads it for P(effect > T), and the API's run diff pairs two runs draw by draw
(06-DESIGN D-3.1: the band of the per-draw difference, never a difference of
percentiles), but only when both runs used the same simulated futures (the frame hash).
Session V30 (WP1) made it; session V26-sobol added the uncapped kinds.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.io import atomic_write

Array = npt.NDArray[np.float64]
Key = tuple[str, str]
OUTCOME_DRAWS_FILE = "outcome_draws.parquet"
STATE = ""  # the county_fips of a state row
_PERCENTILES = (10.0, 50.0, 90.0)
# The row kinds in write order; a 1.x run has no uncapped rows, so its bytes are the
# ones written before the uncapped kinds existed.
KINDS = ("diff", "today", "uncapped_bill", "uncapped_today")


@dataclass(frozen=True)
class OutcomeDraws:
    """A run's per-draw outcomes: diff[(scenario, county)] is bill minus today per draw,
    today[(scenario, county)] today's level per draw (scenario "today" is the shared
    baseline); county "" is the state, the per-draw sum over the estimated counties.
    uncapped_bill and uncapped_today[(scenario, county)] are each side's five-year
    units before the demand ceiling (new plats included) per draw, on a 2.x run only
    (b2p.aggregate.demand_fields bands them; empty on a 1.x run)."""

    frame_hash: str
    diff: dict[Key, Array] = field(default_factory=dict)
    today: dict[Key, Array] = field(default_factory=dict)
    uncapped_bill: dict[Key, Array] = field(default_factory=dict)
    uncapped_today: dict[Key, Array] = field(default_factory=dict)

    def kind(self, name: str) -> dict[Key, Array]:
        """The groups of one row kind (KINDS); any other name is refused."""
        if name not in KINDS:
            raise ValueError(f"unknown outcome_draws kind {name!r}; known: {KINDS}")
        out: dict[Key, Array] = getattr(self, name)
        return out


def frame_hash(seed: int, draws: int, keys: Sequence[str]) -> str:
    """Return the sha of the simulated futures a run used: the Sobol seed, the draw
    count and the stochastic keys in order. Two runs with the same frame hash share
    each draw's uniforms (common random numbers), so their outcomes pair draw by draw.
    Benchmark 4's extra developer-parking column is left out: it changes no other
    key's draws (b2p.draws.draw_frame)."""
    body = json.dumps(
        {"seed": int(seed), "draws": int(draws), "keys": list(keys)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def outcome_table(d: OutcomeDraws) -> pa.Table:
    """Return d as one row per group and draw, scalar columns only (kind, scenario,
    county_fips, draw, value), so the run's numeric fingerprint and reuse check read
    it like every other Parquet output (b2p.numprint). The three key columns are taken
    from one group index (about 10x faster to build than repeated strings); they stay
    plain strings, because dictionary columns written without statistics gave other
    bytes on a rewrite, which breaks b2p reproduce. Adding 0.0 turns -0.0 into 0.0,
    which the canonical JSON of the fingerprint keeps (as b2p.aggregate does)."""
    groups: list[tuple[str, str, str, Array]] = [
        (k, s, c, v) for k in KINDS for (s, c), v in sorted(d.kind(k).items())
    ]
    sizes = np.array([len(g[3]) for g in groups], dtype=np.int64)
    index = pa.array(np.repeat(np.arange(len(groups), dtype=np.int32), sizes))

    def key(i: int) -> pa.Array:
        return pa.array([g[i] for g in groups], pa.string()).take(index)

    draw = (
        np.concatenate([np.arange(n, dtype=np.int32) for n in sizes])
        if groups
        else np.empty(0, np.int32)
    )
    value = (
        np.concatenate([np.asarray(g[3], np.float64) for g in groups]) + 0.0
        if groups
        else np.empty(0, np.float64)
    )
    return pa.table(
        {
            "kind": key(0),
            "scenario": key(1),
            "county_fips": key(2),
            "draw": pa.array(draw, pa.int32()),
            "value": pa.array(value, pa.float64()),
        },
        metadata={"frame_hash": d.frame_hash},
    )


def write_outcome_draws(
    folder: Path, d: OutcomeDraws, table: pa.Table | None = None
) -> Path:
    """Write d (or its outcome_table, when the caller built it already) to
    folder/outcome_draws.parquet (atomic) and return its path. No column statistics:
    nothing reads them, and they cost a third of the write."""
    sink = pa.BufferOutputStream()
    pq.write_table(
        outcome_table(d) if table is None else table,
        sink,
        compression="zstd",
        write_statistics=False,
    )
    path = folder / OUTCOME_DRAWS_FILE
    atomic_write(path, sink.getvalue().to_pybytes())
    return path


def read_outcome_draws(folder: Path) -> OutcomeDraws | None:
    """Return the per-draw outcomes of a run folder, or None when it has none (a run
    written before V30)."""
    path = folder / OUTCOME_DRAWS_FILE
    if not path.is_file():
        return None
    return outcome_draws_of(pq.read_table(path))


def outcome_draws_of(table: pa.Table) -> OutcomeDraws:
    """Return the per-draw outcomes held in an outcome_table (read_outcome_draws;
    V25: a lever point reads its own in memory, the same values a file gives)."""
    meta: dict[bytes, bytes] = table.schema.metadata or {}
    out = OutcomeDraws(frame_hash=meta.get(b"frame_hash", b"").decode("utf-8"))
    draw = table.column("draw").to_numpy()
    value = table.column("value").to_numpy()
    # Rows are written group by group, draws 0..n-1 in order: a group starts at draw 0,
    # so only the group starts' keys are read as Python strings.
    starts = np.flatnonzero(draw == 0)
    keys = table.select(["kind", "scenario", "county_fips"]).take(starts).to_pydict()
    ends = [*starts[1:].tolist(), len(draw)]
    for n, (i, j) in enumerate(zip(starts.tolist(), ends, strict=True)):
        target = out.kind(keys["kind"][n])
        key = (keys["scenario"][n], keys["county_fips"][n])
        target[key] = np.array(value[i:j], dtype=np.float64)
    return out


def paired_band(
    a: Array, b: Array, today: Array | None = None
) -> tuple[float, float, float]:
    """Return the median, 10th and 90th percentile of a minus b per draw (D-3.1); a
    running maximum keeps p10 <= median <= p90 exactly, as in b2p.aggregate. With
    today (V21, lead: rounding noise is not a number), a value within
    rqmc.sign_tol of the largest |today| is exactly 0, as the run's own results."""
    q = np.percentile(
        np.asarray(a, np.float64) - np.asarray(b, np.float64), _PERCENTILES
    )
    q = np.maximum.accumulate(q) + 0.0
    if today is not None:
        from b2p import rqmc

        t = np.asarray(today, dtype=np.float64)
        tol = rqmc.sign_tol(float(np.abs(t).max()) if t.size else 0.0)
        q = np.where(np.abs(q) <= tol, 0.0, q)
    return float(q[1]), float(q[0]), float(q[2])
