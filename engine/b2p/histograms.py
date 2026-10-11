"""This module builds the break-even histograms the simulation reads instead of parcels.

After choosing one option per parcel and side, it counts parcels and units per stratum
(county, scenario, side, option, use class) in log-spaced bins of the Session 04
break-even cost and rent multipliers. Session 05 made it.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet
from b2p.pipeline import RUN_OPTIONS, read_parcels
from b2p.proforma import CLIP_FLAGS
from b2p.scenario import setting_values
from b2p.store import COUNTY_FIPS

Array = npt.NDArray[Any]
Side = Literal["today", "bill"]

# Today is the same for every scenario, so its strata are stored once under this label.
TODAY = "today"
# Use class of a parcel from its DOR use code: in vacant_use_codes, another code, NULL.
USE_CLASSES: tuple[str, ...] = ("vacant", "improved", "unknown")
_VACANT, _IMPROVED, _UNKNOWN = range(len(USE_CLASSES))
_NOT_COMPUTED = CLIP_FLAGS.index("not_computed")
# A multiplier this close to 1 (in log terms) may sit on the wrong side of the 1.0 edge
# by rounding; Session 04 feasibility then decides its bin. Farther off is an error.
_ROUNDING = 1e-9
_CHOICE_COLUMNS = (
    "side",
    "co_no",
    "parcel_id",
    "option",
    "allowed",
    "units",
    "computed",
    "residual",
)


class Stratum(NamedTuple):
    """One histogram's key; strata sort by these fields in this order."""

    county_fips: str
    scenario: str
    side: Side
    option: str
    use_class: str


@dataclass(frozen=True)
class HistogramSettings:
    """Histogram values the UI settings panel may change; build with from_assumptions.

    bins is the number of log-spaced bins per axis over [multiplier_min,
    multiplier_max]; max_residual True picks each parcel's option by largest residual
    at defaults (ties to fewer units), False by most units. The provisional defaults
    (S05) live in the assumption set, never here.
    """

    bins: int
    multiplier_min: float
    multiplier_max: float
    max_residual: bool
    vacant_use_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        if isinstance(self.bins, bool) or not isinstance(self.bins, int):
            raise ValueError(f"histogram_bins must be a whole number: {self.bins!r}")
        if self.bins < 1:
            raise ValueError(f"histogram_bins must be at least 1: {self.bins}")
        if not 0.0 < self.multiplier_min < 1.0 < self.multiplier_max:
            raise ValueError(
                "breakeven_multiplier_min and _max must satisfy 0 < min < 1 < max: "
                f"{self.multiplier_min}, {self.multiplier_max}"
            )
        if not isinstance(self.max_residual, bool):
            raise ValueError(
                "option_choice_max_residual must be true or false: "
                f"{self.max_residual!r}"
            )

    @classmethod
    def from_assumptions(cls, s: AssumptionSet) -> "HistogramSettings":
        """Return the settings the assumption set gives; raise ValueError on a gap."""
        values = {a.key: a.value for a in s.assumptions}
        needed = (
            "histogram_bins",
            "option_choice_max_residual",
            "breakeven_multiplier_min",
            "breakeven_multiplier_max",
        )
        missing = [key for key in needed if key not in values]
        if missing:
            raise ValueError(
                f"assumption set {s.id} {s.version} lacks histogram keys: "
                f"{', '.join(missing)}"
            )
        bins = values["histogram_bins"]
        if (
            isinstance(bins, bool)
            or not isinstance(bins, int | float)
            or not float(bins).is_integer()
        ):
            raise ValueError(f"histogram_bins must be a whole number: {bins!r}")
        lo, hi = values["breakeven_multiplier_min"], values["breakeven_multiplier_max"]
        if not all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in (lo, hi)
        ):
            raise ValueError("breakeven_multiplier_min and _max must be numbers")
        vacant = cast(tuple[str, ...], setting_values(s)["vacant_use_codes"])
        return cls(
            bins=int(bins),
            multiplier_min=float(lo),  # type: ignore[arg-type]
            multiplier_max=float(hi),  # type: ignore[arg-type]
            max_residual=values["option_choice_max_residual"],  # type: ignore[arg-type]
            vacant_use_codes=vacant,
        )


@dataclass(frozen=True, eq=False)
class Histograms:
    """Per-stratum two-dimensional histograms of break-even multipliers.

    units[s, i, j] and parcels[s, i, j] sum the chosen option's units and count its
    parcels with break-even cost multiplier in cost bin i and rent multiplier in rent
    bin j. Cost bins are [e_i, e_i+1) and rent bins (e_j, e_j+1], so a parcel feasible
    at default cost and rent lies at i >= one_index(edges) and j < one_index(edges).
    affected[s] counts every parcel of the stratum, also those with no multipliers
    (not computed), which no histogram holds. Today's strata carry scenario TODAY.
    """

    strata: list[Stratum]
    units: Array
    parcels: Array
    edges: Array
    affected: Array


def bin_edges(lo: float, hi: float, bins: int) -> Array:
    """Return bins + 1 log-spaced edges from lo to hi, with 1.0 an exact edge.

    When lo < 1 < hi and no edge lands on 1.0 (odd bins or an asymmetric range), 1.0
    is inserted, giving bins + 2 edges.
    """
    if not 0.0 < lo < hi or bins < 1:
        raise ValueError(
            f"bin edges need 0 < lo < hi and bins >= 1: {lo}, {hi}, {bins}"
        )
    logs = np.linspace(np.log(lo), np.log(hi), bins + 1)
    edges = np.exp(logs)
    edges[0], edges[-1] = lo, hi
    if lo < 1.0 < hi:
        j = int(np.argmin(np.abs(logs)))
        if abs(logs[j]) <= 1e-12:
            edges[j] = 1.0
        else:
            edges = np.insert(edges, int(np.searchsorted(edges, 1.0)), 1.0)
    return edges


def one_index(edges: Array) -> int:
    """Return the position of the 1.0 edge; raise ValueError when there is none."""
    hit = np.flatnonzero(edges == 1.0)
    if hit.size != 1:
        raise ValueError("the bin edges have no exact 1.0 edge")
    return int(hit[0])


def cost_bins(values: Array, edges: Array) -> Array:
    """Return each cost multiplier's bin, [e_i, e_i+1); outside ones go to the ends."""
    index = np.searchsorted(edges, values, side="right") - 1
    return np.clip(index, 0, len(edges) - 2)


def rent_bins(values: Array, edges: Array) -> Array:
    """Return each rent multiplier's bin, (e_j, e_j+1]; outside ones go to the ends."""
    index = np.searchsorted(edges, values, side="left") - 1
    return np.clip(index, 0, len(edges) - 2)


def _codes(column: pa.ChunkedArray, names: Sequence[str], what: str) -> Array:
    """Return each value's position in names; raise ValueError on another value."""
    value_set = pa.array(list(names), pa.string())
    parts: list[Array] = []
    for chunk in column.chunks:
        if chunk.null_count:
            raise ValueError(f"{what} has empty values")
        if pa.types.is_dictionary(chunk.type):
            mapping = pc.fill_null(
                pc.index_in(chunk.dictionary, value_set=value_set), -1
            )
            lookup = np.asarray(mapping.to_numpy(zero_copy_only=False), dtype=np.int64)
            parts.append(lookup[chunk.indices.to_numpy(zero_copy_only=False)])
        else:
            found = pc.fill_null(pc.index_in(chunk, value_set=value_set), -1)
            parts.append(np.asarray(found.to_numpy(zero_copy_only=False), np.int64))
    codes = np.concatenate(parts) if parts else np.zeros(0, dtype=np.int64)
    if (codes < 0).any():
        raise ValueError(f"{what} holds a value outside {', '.join(names)}")
    return codes


def _array(table: pa.Table, name: str, dtype: Any) -> Array:
    """Return a column as numpy; a float NULL is NaN, another NULL is an error."""
    column = table.column(name)
    if pa.types.is_floating(column.type):
        column = pc.fill_null(column, np.nan)
    elif column.null_count:
        raise ValueError(f"{name} has empty values")
    return np.asarray(column.to_numpy(), dtype=dtype)


def _blocks(table: pa.Table, k: int) -> int:
    """Return parcels per option; raise ValueError unless rows are option after option
    in RUN_OPTIONS order (the Session 04 layout)."""
    rows = int(table.num_rows)
    codes = _codes(table.column("option"), RUN_OPTIONS, "option")
    if rows % k or not np.array_equal(
        codes.reshape(k, -1), np.broadcast_to(np.arange(k)[:, None], (k, rows // k))
    ):
        raise ValueError(
            "rows must run option after option in RUN_OPTIONS order, every option "
            "over the same parcels in the same order (the Session 04 layout)"
        )
    return rows // k


def _same_parcels(table: pa.Table, co_no: Array, ids: pa.Array, k: int) -> bool:
    """Return whether every option block holds these parcels in this order."""
    n = len(co_no)
    co = _array(table, "co_no", np.int64)
    if not np.array_equal(co.reshape(k, n), np.broadcast_to(co_no, (k, n))):
        return False
    have = pc.cast(table.column("parcel_id"), pa.string())
    want = pa.chunked_array([ids] * k, pa.string())
    return bool(pc.all(pc.equal(have, want)).as_py())


def _choice(
    allowed: Array, units: Array, computed: Array, residual: Array, max_residual: bool
) -> Array:
    """Return each parcel's chosen option position, -1 where no option has units.

    Inputs have shape (options, parcels). A computed option beats one that is not;
    then the largest residual (ties to fewer units) or the most units (ties to the
    larger residual); a full tie keeps the earlier option. Loops over options only.
    """
    k, n = units.shape
    best = np.full(n, -1, dtype=np.int64)
    b_comp = np.zeros(n, dtype=bool)
    b_res = np.full(n, -np.inf)
    b_units = np.zeros(n, dtype=np.int64)
    for o in range(k):
        c, r, u = computed[o], residual[o], units[o]
        if max_residual:
            better = (r > b_res) | ((r == b_res) & (u < b_units))
        else:
            better = (u > b_units) | ((u == b_units) & (r > b_res))
        take = (allowed[o] & (u > 0)) & (
            (best < 0) | (c & ~b_comp) | ((c == b_comp) & better)
        )
        best[take] = o
        b_comp[take], b_res[take], b_units[take] = c[take], r[take], u[take]
    return best


def choose_option(options: pa.Table, max_residual: bool) -> pa.Table:
    """Return one row per parcel and side: its option among allowed ones with units.

    options holds the columns side, co_no, parcel_id, option, allowed, units, computed
    and residual (others pass through), each side's rows in the Session 04 layout.
    Parcels with no allowed option with units are left out.
    """
    missing = [name for name in _CHOICE_COLUMNS if name not in options.column_names]
    if missing:
        raise ValueError(f"choose_option needs the columns: {', '.join(missing)}")
    k = len(RUN_OPTIONS)
    out: list[pa.Table] = []
    for side in pc.unique(options.column("side")).to_pylist():
        if side not in ("today", "bill"):
            raise ValueError(f"side must be today or bill: {side!r}")
        rows = options.filter(pc.equal(options.column("side"), side))
        n = _blocks(rows, k)
        first = rows.slice(0, n)
        co_no = _array(first, "co_no", np.int64)
        ids = pc.cast(first.column("parcel_id"), pa.string()).combine_chunks()
        if not _same_parcels(rows, co_no, ids, k):
            raise ValueError(
                "rows must run option after option in RUN_OPTIONS order, every option "
                "over the same parcels in the same order (the Session 04 layout)"
            )
        best = _choice(
            _array(rows, "allowed", bool).reshape(k, n),
            _array(rows, "units", np.int64).reshape(k, n),
            _array(rows, "computed", bool).reshape(k, n),
            _array(rows, "residual", np.float64).reshape(k, n),
            max_residual,
        )
        parcel = np.flatnonzero(best >= 0)
        out.append(rows.take(pa.array(best[parcel] * n + parcel)))
    if not out:
        return options.slice(0, 0)
    return pa.concat_tables(out)


# Column names per side in the Session 04 today.parquet and <scenario>/options.parquet.
_SIDE_COLUMNS: dict[str, dict[str, str]] = {
    "today": {
        "allowed": "allowed_today",
        "units": "units_today",
        "computed": "computed_today",
        "residual": "residual_today",
        "cost": "breakeven_cost_multiplier_today",
        "rent": "breakeven_rent_multiplier_today",
        "clip_cost": "clip_flag_cost_today",
        "clip_rent": "clip_flag_rent_today",
        "feasible": "feasible_today",
    },
    "bill": {
        "allowed": "allowed_under_bill",
        "units": "units_bill",
        "computed": "computed",
        "residual": "residual",
        "cost": "breakeven_cost_multiplier",
        "rent": "breakeven_rent_multiplier",
        "clip_cost": "clip_flag_cost",
        "clip_rent": "clip_flag_rent",
        "feasible": "feasible_under_bill",
    },
}


@dataclass(frozen=True)
class _Parcels:
    """The run's parcels in Session 04 row order, read once per build."""

    co_no: Array
    ids: pa.Array
    county: Array  # position in fips
    use: Array  # position in USE_CLASSES
    fips: list[str]


def _read_parcels(
    store: Path, counties: list[int], vacant: tuple[str, ...]
) -> _Parcels:
    """Return the parcels as the deterministic run read them, with their use class."""
    table = read_parcels(store, counties)
    use_code = table.column("use_code")
    is_vacant = pc.fill_null(
        pc.is_in(use_code, value_set=pa.array(vacant, pa.string())), False
    )
    use = np.where(
        np.asarray(is_vacant.to_numpy(zero_copy_only=False), dtype=bool),
        _VACANT,
        _IMPROVED,
    )
    null = pc.is_null(use_code)
    if pa.types.is_string(use_code.type) or pa.types.is_large_string(use_code.type):
        null = pc.or_(null, pc.equal(pc.utf8_trim_whitespace(use_code), ""))
    use[np.asarray(pc.fill_null(null, True).to_numpy(zero_copy_only=False), bool)] = (
        _UNKNOWN
    )
    co_no = np.asarray(table.column("co_no").to_numpy(), dtype=np.int64)
    numbers = sorted(set(counties))
    return _Parcels(
        co_no=co_no,
        ids=pc.cast(table.column("parcel_id"), pa.string()).combine_chunks(),
        county=np.searchsorted(np.array(numbers), co_no),
        use=use.astype(np.int64),
        fips=[COUNTY_FIPS[c] for c in numbers],
    )


_Piece = tuple[list[Stratum], Array, Array, Array]


def _piece(
    path: Path,
    side: Side,
    scenario: str,
    parcels: _Parcels,
    settings: HistogramSettings,
    edges: Array,
) -> _Piece:
    """Return the strata, units, parcels and affected counts of one file's side."""
    names = _SIDE_COLUMNS[side]
    table = pq.read_table(
        path, columns=["co_no", "parcel_id", "option", *names.values()]
    )
    k, n = len(RUN_OPTIONS), len(parcels.co_no)
    if _blocks(table, k) != n or not _same_parcels(
        table, parcels.co_no, parcels.ids, k
    ):
        raise ValueError(
            f"{path}: its parcels differ from the store's parcels of the run's "
            "counties; "
            "rebuild the run or point at the store it was made from"
        )
    allowed = _array(table, names["allowed"], bool).reshape(k, n)
    units = _array(table, names["units"], np.int64).reshape(k, n)
    computed = _array(table, names["computed"], bool).reshape(k, n)
    residual = _array(table, names["residual"], np.float64).reshape(k, n)
    best = _choice(allowed, units, computed, residual, settings.max_residual)

    parcel = np.flatnonzero(best >= 0)
    option = best[parcel]
    flat = option * n + parcel
    cost = _array(table, names["cost"], np.float64)[flat]
    rent = _array(table, names["rent"], np.float64)[flat]
    clip_cost = _codes(table.column(names["clip_cost"]), CLIP_FLAGS, names["clip_cost"])
    clip_rent = _codes(table.column(names["clip_rent"]), CLIP_FLAGS, names["clip_rent"])
    feasible = _array(table, names["feasible"], bool)[flat]
    ok = (
        computed.reshape(-1)[flat]
        & (clip_cost[flat] != _NOT_COMPUTED)
        & (clip_rent[flat] != _NOT_COMPUTED)
        & np.isfinite(cost)
        & np.isfinite(rent)
        & (cost > 0)
        & (rent > 0)
    )

    cost_bin = cost_bins(cost[ok], edges)
    rent_bin = rent_bins(rent[ok], edges)
    _agree(path, side, feasible[ok], cost[ok], rent[ok], cost_bin, rent_bin, edges)

    n_use = len(USE_CLASSES)
    key = (parcels.county[parcel] * k + option) * n_use + parcels.use[parcel]
    present, inverse = np.unique(key, return_inverse=True)
    inverse = inverse.reshape(-1)
    s, b = len(present), len(edges) - 1
    affected = np.bincount(inverse, minlength=s).astype(np.int64)
    cell = (inverse[ok] * b + cost_bin) * b + rent_bin
    counts = np.bincount(cell, minlength=s * b * b).astype(np.int64).reshape(s, b, b)
    weight = units.reshape(-1)[flat][ok].astype(np.float64)
    weighted = np.bincount(cell, weights=weight, minlength=s * b * b).reshape(s, b, b)
    strata = [
        Stratum(
            county_fips=parcels.fips[int(v) // (k * n_use)],
            scenario=scenario,
            side=side,
            option=RUN_OPTIONS[(int(v) // n_use) % k],
            use_class=USE_CLASSES[int(v) % n_use],
        )
        for v in present
    ]
    return strata, weighted, counts, affected


def _agree(
    path: Path,
    side: str,
    feasible: Array,
    cost: Array,
    rent: Array,
    cost_bin: Array,
    rent_bin: Array,
    edges: Array,
) -> None:
    """Move a bin across the 1.0 edge where rounding put it against Session 04
    feasibility, so the histogram at default multipliers counts what Session 04 did.

    Raise ValueError when a disagreeing multiplier is farther from 1 than rounding.
    """
    one = one_index(edges)
    # (values, bins, bins read as feasible, bin if feasible, bin if not feasible)
    for values, bins, feasible_bins, yes, no in (
        (cost, cost_bin, cost_bin >= one, one, one - 1),
        (rent, rent_bin, rent_bin < one, one - 1, one),
    ):
        wrong = feasible != feasible_bins
        if not wrong.any():
            continue
        if (np.abs(np.log(values[wrong])) > _ROUNDING).any():
            raise ValueError(
                f"{path} ({side}): {int(wrong.sum())} rows have break-even multipliers "
                "that disagree with their feasible flag beyond rounding"
            )
        bins[wrong] = np.where(feasible[wrong], yes, no)


def _assemble(pieces: list[_Piece], edges: Array) -> Histograms:
    """Return the pieces as one Histograms with strata in sorted order."""
    strata = [s for piece in pieces for s in piece[0]]
    b = len(edges) - 1
    order = sorted(range(len(strata)), key=strata.__getitem__)
    if not strata:
        return Histograms(
            strata=[],
            units=np.zeros((0, b, b)),
            parcels=np.zeros((0, b, b), dtype=np.int64),
            edges=edges,
            affected=np.zeros(0, dtype=np.int64),
        )
    take = np.array(order, dtype=np.int64)
    return Histograms(
        strata=[strata[i] for i in order],
        units=np.concatenate([p[1] for p in pieces])[take],
        parcels=np.concatenate([p[2] for p in pieces])[take],
        edges=edges,
        affected=np.concatenate([p[3] for p in pieces])[take],
    )


def build(
    run_folder: Path,
    scenarios: list[str],
    settings: HistogramSettings,
    data: Path | None = None,
) -> Histograms:
    """Return the histograms of a deterministic run folder's today and scenarios.

    data is the folder of the store the run read (default: the store run.json names);
    it gives each parcel's use code. Raise ValueError for a scenario the run lacks or
    files whose parcels differ from the store's.
    """
    run = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
    known = [str(item["id"]) for item in run["scenarios"]]
    unknown = [name for name in scenarios if name not in known]
    if unknown:
        raise ValueError(f"run {run_folder.name} has no scenario {', '.join(unknown)}")
    if len(set(scenarios)) != len(scenarios):
        raise ValueError(f"a scenario is listed twice: {scenarios}")
    if TODAY in scenarios:
        raise ValueError(
            f"a scenario may not be named {TODAY!r}; that label is today's"
        )
    store = data if data is not None else Path(run["parcels"]["store"]).parent
    counties = [int(c) for c in run["counties"]]
    parcels = _read_parcels(store, counties, settings.vacant_use_codes)
    edges = bin_edges(settings.multiplier_min, settings.multiplier_max, settings.bins)
    pieces = [
        _piece(run_folder / "today.parquet", "today", TODAY, parcels, settings, edges)
    ]
    for name in scenarios:
        path = run_folder / name / "options.parquet"
        pieces.append(_piece(path, "bill", name, parcels, settings, edges))
    return _assemble(pieces, edges)


def merge(a: Histograms, b: Histograms) -> Histograms:
    """Return the histograms of two chunks (county chunks) as one; equal strata add."""
    if not np.array_equal(a.edges, b.edges):
        raise ValueError("histograms with different bin edges cannot be merged")
    keys = sorted(set(a.strata) | set(b.strata))
    index = {s: i for i, s in enumerate(keys)}
    nb = len(a.edges) - 1
    units = np.zeros((len(keys), nb, nb))
    parcels = np.zeros((len(keys), nb, nb), dtype=np.int64)
    affected = np.zeros(len(keys), dtype=np.int64)
    for h in (a, b):
        rows = np.array([index[s] for s in h.strata], dtype=np.int64)
        if rows.size:
            units[rows] += h.units
            parcels[rows] += h.parcels
            affected[rows] += h.affected
    return Histograms(
        strata=keys,
        units=units,
        parcels=parcels,
        edges=a.edges.copy(),
        affected=affected,
    )
