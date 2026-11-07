"""This module builds the break-even histograms the simulation reads instead of parcels.

After choosing one option per parcel and side, it counts parcels and units per stratum
(county, scenario, side, option, use class) in log-spaced bins of the Session 04
break-even cost and rent multipliers, and keeps each distinct break-even point (atom)
with its parcel count and units, from which the draws read feasibility exactly.
Session 05 made it. Session V02b lets build take the parcels table the deterministic
run already read, so a chunk reads the store once. Session V07 (B13, D-4.4, ARCH-10)
added the geo cell to the atom key: county (the stratum's) x House x Senate district,
plus the place when a run asks for it, so every rollup is an exact sum of cells.
"""

import json
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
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
# Such a multiplier is moved to 1 (feasible) or this far past 1 (not feasible), so its
# bin and the feasibility rule at default multipliers both agree with Session 04. A
# numeric guard far above rounding and far below a bin width, not an assumption.
_NUDGE = 1e-12
_CHOICE_COLUMNS = (
    "side",
    "co_no",
    "parcel_id",
    "option",
    "allowed",
    "units",
    "computed",
    "residual",
    "threshold",
)


class Stratum(NamedTuple):
    """One histogram's key; strata sort by these fields in this order."""

    county_fips: str
    scenario: str
    side: Side
    option: str
    use_class: str


class GeoCell(NamedTuple):
    """The atom key's geo cell within a stratum's county (D-4.4): House district,
    Senate district and place. '' is no district (outside every district or no
    parcel point); place '' is unincorporated, or every place when the run does not
    key atoms by place (Histograms.place_keyed False)."""

    sldl: str
    sldu: str
    place: str


NO_CELL = GeoCell("", "", "")


@dataclass(frozen=True)
class HistogramSettings:
    """Histogram values the UI settings panel may change; build with from_assumptions.

    bins is the number of log-spaced bins per axis over [multiplier_min,
    multiplier_max]; max_surplus True picks each parcel's option by largest surplus
    (residual minus threshold) at defaults (ties to fewer units), False by most units.
    The provisional defaults (S05) live in the assumption set, never here.
    """

    bins: int
    multiplier_min: float
    multiplier_max: float
    max_surplus: bool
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
        if not isinstance(self.max_surplus, bool):
            raise ValueError(
                f"option_choice_max_surplus must be true or false: {self.max_surplus!r}"
            )

    @classmethod
    def from_assumptions(cls, s: AssumptionSet) -> "HistogramSettings":
        """Return the settings the assumption set gives; raise ValueError on a gap."""
        values = {a.key: a.value for a in s.assumptions}
        needed = (
            "histogram_bins",
            "option_choice_max_surplus",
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
            max_surplus=values["option_choice_max_surplus"],  # type: ignore[arg-type]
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

    The atoms are every distinct (geo cell, break-even cost, break-even rent) point
    of a stratum: atom_stratum indexes strata, atom_cell indexes cells (Session V07),
    atom_cost and atom_rent are the multipliers as Session 04 wrote them (clipped ones
    as clipped), atom_parcels and atom_units sum the parcels at that point. They hold
    the same parcels as the bins, sorted by stratum, cell, cost and rent; the draws
    read feasibility from them exactly, the bins serve p_profit and the UI. cells is
    sorted; place_keyed says whether the cells split by place. Build with build,
    from_points or merge.
    """

    strata: list[Stratum]
    units: Array
    parcels: Array
    edges: Array
    affected: Array
    atom_stratum: Array
    atom_cost: Array
    atom_rent: Array
    atom_units: Array
    atom_parcels: Array
    cells: list[GeoCell] = field(default_factory=lambda: [NO_CELL])
    atom_cell: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    place_keyed: bool = False

    def __post_init__(self) -> None:
        # Histograms made without cells (older callers, tests) hold one empty cell.
        size = np.asarray(self.atom_stratum).size
        if np.asarray(self.atom_cell).size == 0 and size:
            object.__setattr__(self, "atom_cell", np.zeros(size, dtype=np.int64))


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


def feasible_rule(bc: Array, br: Array, cost_mult: Any, rent_mult: Any) -> Array:
    """Return whether a point (bc, br) is feasible with cost and rent scaled.

    bc and br are Session 04 break-even cost and rent multipliers; cost_mult and
    rent_mult broadcast against them. The residual rule rent x value - (cost x hard and
    soft + other) x (1 + margin) >= threshold holds exactly when the point (cost, rent)
    lies on or above the parcel's break-even line through (bc, 1) and (1, br); written
    without division that is g x sign >= 0, sign 1 for bc >= 1 and -1 below (an
    exact sign flip), with g = (rent (bc - 1) - (cost - 1)) - (bc - cost) br. A NaN
    multiplier is never feasible. Every feasibility count of the engine uses this one
    expression, so the histograms and the per-parcel oracle round alike.
    """
    b_c = np.asarray(bc, dtype=np.float64)
    b_r = np.asarray(br, dtype=np.float64)
    g = (rent_mult * (b_c - 1.0) - (cost_mult - 1.0)) - (b_c - cost_mult) * b_r
    return np.asarray(g * rule_sign(b_c) >= 0.0)


def rule_sign(bc: Array) -> Array:
    """Return the sign feasible_rule gives g: 1 where bc >= 1, else -1 (NaN: -1)."""
    return np.where(np.asarray(bc) >= 1.0, 1.0, -1.0)


_AtomArrays = tuple[Array, Array, Array, Array, Array, Array]


def _atoms(
    stratum: Array, cell: Array, cost: Array, rent: Array, units: Array, count: Array
) -> _AtomArrays:
    """Return the distinct (stratum, cell, cost, rent) points, sorted, with summed
    units and counts: stratum, cost, rent, units, count, cell. Vector work: one sort
    and one reduce."""
    if stratum.size == 0:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.int64),
        )
    order = np.lexsort((rent, cost, cell, stratum))
    s, g, c, r = stratum[order], cell[order], cost[order], rent[order]
    start = np.ones(s.size, dtype=bool)
    start[1:] = (
        (s[1:] != s[:-1]) | (g[1:] != g[:-1]) | (c[1:] != c[:-1]) | (r[1:] != r[:-1])
    )
    first = np.flatnonzero(start)
    return (
        s[first].astype(np.int64),
        c[first].astype(np.float64),
        r[first].astype(np.float64),
        np.add.reduceat(np.asarray(units, np.float64)[order], first),
        np.add.reduceat(np.asarray(count, np.int64)[order], first),
        g[first].astype(np.int64),
    )


def from_points(
    strata: list[Stratum],
    stratum: Array,
    cost: Array,
    rent: Array,
    units: Array,
    edges: Array,
    affected: Array | None = None,
    cells: list[GeoCell] | None = None,
    cell: Array | None = None,
    place_keyed: bool = False,
) -> Histograms:
    """Return the histograms of parcels given one by one: stratum[i] indexes strata,
    cost and rent are finite positive break-even multipliers, units each parcel's
    units, cell[i] indexes cells (sorted; default one empty cell for every parcel).
    affected defaults to the parcels per stratum. Used by build and by tests.
    """
    st = np.asarray(stratum, dtype=np.int64)
    c = np.asarray(cost, dtype=np.float64)
    r = np.asarray(rent, dtype=np.float64)
    u = np.asarray(units, dtype=np.float64)
    n_s, b = len(strata), len(edges) - 1
    if not (st.shape == c.shape == r.shape == u.shape) or st.ndim != 1:
        raise ValueError("stratum, cost, rent and units must be one value per parcel")
    if st.size and (st.min() < 0 or st.max() >= n_s):
        raise ValueError(f"a stratum index lies outside the {n_s} strata")
    if not (np.isfinite(c).all() and np.isfinite(r).all() and np.isfinite(u).all()):
        raise ValueError("break-even multipliers and units must be finite numbers")
    if (c <= 0).any() or (r <= 0).any():
        raise ValueError("break-even multipliers must be above 0")
    geo = [NO_CELL] if cells is None else list(cells)
    g = np.zeros(st.size, np.int64) if cell is None else np.asarray(cell, np.int64)
    if g.shape != st.shape:
        raise ValueError("cell must be one value per parcel")
    if g.size and (g.min() < 0 or g.max() >= len(geo)):
        raise ValueError(f"a cell index lies outside the {len(geo)} cells")
    bin_no = (st * b + cost_bins(c, edges)) * b + rent_bins(r, edges)
    size = n_s * b * b
    atoms = _atoms(st, g, c, r, u, np.ones(st.size, dtype=np.int64))
    return Histograms(
        strata=list(strata),
        units=np.bincount(bin_no, weights=u, minlength=size).reshape(n_s, b, b),
        parcels=np.bincount(bin_no, minlength=size).astype(np.int64).reshape(n_s, b, b),
        edges=edges,
        affected=(
            np.bincount(st, minlength=n_s).astype(np.int64)
            if affected is None
            else np.asarray(affected, dtype=np.int64)
        ),
        atom_stratum=atoms[0],
        atom_cost=atoms[1],
        atom_rent=atoms[2],
        atom_units=atoms[3],
        atom_parcels=atoms[4],
        cells=geo,
        atom_cell=atoms[5],
        place_keyed=place_keyed,
    )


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
    allowed: Array, units: Array, computed: Array, surplus: Array, max_surplus: bool
) -> Array:
    """Return each parcel's chosen option position, -1 where no option has units.

    Inputs have shape (options, parcels); surplus is residual minus threshold (the
    pro forma threshold: 0 for an ADU, just value plus any demolition otherwise). A
    computed option beats one that is not; then the largest surplus (ties to fewer
    units) or the most units (ties to the larger surplus); a full tie keeps the
    earlier option. Loops over options only.
    """
    k, n = units.shape
    best = np.full(n, -1, dtype=np.int64)
    b_comp = np.zeros(n, dtype=bool)
    b_res = np.full(n, -np.inf)
    b_units = np.zeros(n, dtype=np.int64)
    for o in range(k):
        c, r, u = computed[o], surplus[o], units[o]
        if max_surplus:
            better = (r > b_res) | ((r == b_res) & (u < b_units))
        else:
            better = (u > b_units) | ((u == b_units) & (r > b_res))
        take = (allowed[o] & (u > 0)) & (
            (best < 0) | (c & ~b_comp) | ((c == b_comp) & better)
        )
        best[take] = o
        b_comp[take], b_res[take], b_units[take] = c[take], r[take], u[take]
    return best


def choose_option(options: pa.Table, max_surplus: bool) -> pa.Table:
    """Return one row per parcel and side: its option among allowed ones with units.

    options holds the columns side, co_no, parcel_id, option, allowed, units, computed,
    residual and threshold (others pass through), each side's rows in the Session 04
    layout. Parcels with no allowed option with units are left out.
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
        surplus = _array(rows, "residual", np.float64) - _array(
            rows, "threshold", np.float64
        )
        best = _choice(
            _array(rows, "allowed", bool).reshape(k, n),
            _array(rows, "units", np.int64).reshape(k, n),
            _array(rows, "computed", bool).reshape(k, n),
            surplus.reshape(k, n),
            max_surplus,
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
        "threshold": "threshold_today",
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
        "threshold": "threshold",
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
    cell: Array  # position in cells (Session V07)
    cells: list[GeoCell]
    place_keyed: bool


def _read_parcels(
    store: Path,
    counties: list[int],
    vacant: tuple[str, ...],
    table: pa.Table | None = None,
    place_key: bool = False,
) -> _Parcels:
    """Return the parcels as the deterministic run read them, with their use class
    and geo cell (House, Senate and, with place_key, place; NULL is '').

    table is the table that run read (Session V02b); without it the store is read.
    """
    if table is None:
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
    cells, cell = _cells(table, place_key)
    return _Parcels(
        co_no=co_no,
        ids=pc.cast(table.column("parcel_id"), pa.string()).combine_chunks(),
        county=np.searchsorted(np.array(numbers), co_no),
        use=use.astype(np.int64),
        fips=[COUNTY_FIPS[c] for c in numbers],
        cell=cell,
        cells=cells,
        place_keyed=place_key,
    )


def _cells(table: pa.Table, place_key: bool) -> tuple[list[GeoCell], Array]:
    """Return the sorted distinct geo cells of the parcels and each parcel's cell.

    A table without the district columns (a store built before Session V07) gives
    '' districts; place is '' (unincorporated) for a NULL place and for every parcel
    when place_key is False."""
    n = table.num_rows
    if n == 0:
        return [NO_CELL], np.zeros(0, dtype=np.int64)
    parts = []
    for name in ("sldl", "sldu", "place_geoid"):
        if (name == "place_geoid" and not place_key) or name not in table.column_names:
            parts.append(pa.array([""] * n, pa.string()))
        else:
            column = pc.cast(table.column(name), pa.string()).combine_chunks()
            parts.append(pc.fill_null(column, ""))
    # District and place codes are digits, so the unit separator cannot occur in them.
    joined = pc.binary_join_element_wise(*parts, _SEPARATOR).dictionary_encode()
    found = [GeoCell(*str(v).split(_SEPARATOR)) for v in joined.dictionary.to_pylist()]
    order = sorted(range(len(found)), key=found.__getitem__)
    rank = np.empty(len(found), dtype=np.int64)
    rank[order] = np.arange(len(found))
    index = np.asarray(joined.indices.to_numpy(zero_copy_only=False), np.int64)
    return [found[i] for i in order], rank[index]


_SEPARATOR = "\x1f"


_Piece = Histograms  # one file's side; its strata are not yet in sorted order


def _piece(
    path: Path,
    side: Side,
    scenario: str,
    parcels: _Parcels,
    settings: HistogramSettings,
    edges: Array,
    ties: Any = None,
    defer: Callable[..., None] | None = None,
) -> _Piece:
    """Return the histograms and atoms of one file's side; ties (b2p.numprint.Ties)
    collects the parcels whose option choice is a near tie (V04 ARCH-5). defer, when
    given, runs that bookkeeping (it is called with the function and its arguments,
    e.g. on a side thread); without it the ties are found here."""
    names = _SIDE_COLUMNS[side]
    value = "value_today" if side == "today" else "value"
    extra = [value] if ties is not None else []
    table = pq.read_table(
        path, columns=["co_no", "parcel_id", "option", *names.values(), *extra]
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
    residual = _array(table, names["residual"], np.float64)
    threshold = _array(table, names["threshold"], np.float64)
    surplus = residual - threshold
    best = _choice(
        allowed, units, computed, surplus.reshape(k, n), settings.max_surplus
    )
    if ties is not None:
        (defer or _now)(
            _option_ties,
            ties,
            table,
            value,
            parcels,
            scenario,
            side,
            best,
            (allowed, units, computed, surplus.reshape(k, n)),
            (residual, threshold),
            settings,
        )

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
    cost_ok, rent_ok = _agree(path, side, feasible[ok], cost[ok], rent[ok], edges)

    n_use = len(USE_CLASSES)
    key = (parcels.county[parcel] * k + option) * n_use + parcels.use[parcel]
    present, inverse = np.unique(key, return_inverse=True)
    inverse = inverse.reshape(-1)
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
    return from_points(
        strata,
        inverse[ok],
        cost_ok,
        rent_ok,
        units.reshape(-1)[flat][ok],
        edges,
        affected=np.bincount(inverse, minlength=len(present)),
        cells=parcels.cells,
        cell=parcels.cell[parcel][ok],
        place_keyed=parcels.place_keyed,
    )


def _now(fn: Callable[..., None], *args: Any) -> None:
    fn(*args)


def _option_ties(
    ties: Any,
    table: pa.Table,
    value: str,
    parcels: _Parcels,
    scenario: str,
    side: Side,
    best: Array,
    choice: tuple[Array, Array, Array, Array],
    terms: tuple[Array, Array],
    settings: HistogramSettings,
) -> None:
    """Add the parcels whose chosen option is within the window of a rival's."""
    from b2p.numprint import option_margins

    allowed, units, computed, surplus = choice
    k, n = units.shape
    residual, threshold = terms
    m = option_margins(
        allowed,
        units,
        computed,
        surplus,
        (
            _array(table, value, np.float64).reshape(k, n),
            residual.reshape(k, n),
            threshold.reshape(k, n),
        ),
        best,
        settings.max_surplus,
        ties.window,
    )
    near = np.flatnonzero(m <= ties.window)
    if not near.size:
        return
    fips = [parcels.fips[int(parcels.county[i])] for i in near]
    ids = [str(parcels.ids[int(i)].as_py()) for i in near]
    ties.add(
        "option",
        [f"{scenario}/{side}/{f}/{p}" for f, p in zip(fips, ids, strict=True)],
        m[near],
        [scenario] * near.size,
        fips,
    )


def _agree(
    path: Path, side: str, feasible: Array, cost: Array, rent: Array, edges: Array
) -> tuple[Array, Array]:
    """Return the multipliers with those that rounding put against Session 04
    feasibility moved to 1 (feasible) or 1 +- _NUDGE (not), so the bins and the
    feasibility rule at default multipliers count what Session 04 did.

    Cost moves first (by its bin); rent then moves where its bin or the rule at
    (1, 1) disagrees. Raise ValueError when a disagreeing multiplier is farther from 1
    than rounding.
    """
    one = one_index(edges)
    cost, rent = cost.copy(), rent.copy()

    def move(values: Array, wrong: Array, yes: float, no: float) -> None:
        if (np.abs(np.log(values[wrong])) > _ROUNDING).any():
            raise ValueError(
                f"{path} ({side}): {int(wrong.sum())} rows have break-even multipliers "
                "that disagree with their feasible flag beyond rounding"
            )
        values[wrong] = np.where(feasible[wrong], yes, no)

    move(cost, feasible != (cost_bins(cost, edges) >= one), 1.0, 1.0 - _NUDGE)
    rule = feasible_rule(cost, rent, 1.0, 1.0)
    rent_wrong = (feasible != (rent_bins(rent, edges) < one)) | (feasible != rule)
    move(rent, rent_wrong, 1.0, 1.0 + _NUDGE)
    if (
        (feasible != (cost_bins(cost, edges) >= one))
        | (feasible != (rent_bins(rent, edges) < one))
        | (feasible != feasible_rule(cost, rent, 1.0, 1.0))
    ).any():  # unreachable for multipliers within rounding of 1
        raise ValueError(f"{path} ({side}): feasibility at defaults cannot be kept")
    return cost, rent


def _assemble(pieces: list[_Piece], edges: Array) -> Histograms:
    """Return the pieces as one Histograms with strata in sorted order."""
    strata = [s for piece in pieces for s in piece.strata]
    b = len(edges) - 1
    if not strata:
        return from_points(
            [],
            np.zeros(0, np.int64),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0),
            edges,
            cells=pieces[0].cells if pieces else None,
            place_keyed=pieces[0].place_keyed if pieces else False,
        )
    order = sorted(range(len(strata)), key=strata.__getitem__)
    take = np.array(order, dtype=np.int64)
    rank = np.empty(len(strata), dtype=np.int64)
    rank[take] = np.arange(len(strata))
    offsets = np.cumsum([0] + [len(p.strata) for p in pieces])
    atom_stratum = np.concatenate(
        [rank[p.atom_stratum + o] for p, o in zip(pieces, offsets, strict=False)]
    )
    atoms = _atoms(
        atom_stratum,
        np.concatenate([p.atom_cell for p in pieces]),
        np.concatenate([p.atom_cost for p in pieces]),
        np.concatenate([p.atom_rent for p in pieces]),
        np.concatenate([p.atom_units for p in pieces]),
        np.concatenate([p.atom_parcels for p in pieces]),
    )
    return Histograms(
        strata=[strata[i] for i in order],
        units=np.concatenate([p.units for p in pieces]).reshape(-1, b, b)[take],
        parcels=np.concatenate([p.parcels for p in pieces]).reshape(-1, b, b)[take],
        edges=edges,
        affected=np.concatenate([p.affected for p in pieces])[take],
        atom_stratum=atoms[0],
        atom_cost=atoms[1],
        atom_rent=atoms[2],
        atom_units=atoms[3],
        atom_parcels=atoms[4],
        cells=pieces[0].cells,  # every piece reads the same parcels, so one list
        atom_cell=atoms[5],
        place_keyed=pieces[0].place_keyed,
    )


def build(
    run_folder: Path,
    scenarios: list[str],
    settings: HistogramSettings,
    data: Path | None = None,
    parcels: pa.Table | None = None,
    place_key: bool = False,
    ties: Any = None,
) -> Histograms:
    """Return the histograms of a deterministic run folder's today and scenarios.

    place_key adds the parcel's place to each atom's geo cell (A2-10: a run with a
    city- or county-scoped bill, so its city and unincorporated totals are exact).

    data is the folder of the store the run read (default: the store run.json names);
    it gives each parcel's use code. parcels, when given, is the table that run read
    (run_deterministic_with_parcels): it saves a second store read (Session V02b).
    Raise ValueError for a scenario the run lacks or files whose parcels differ from
    the store's. ties (b2p.numprint.Ties) collects option-choice near ties (V04).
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
    parcels_in = _read_parcels(
        store, counties, settings.vacant_use_codes, parcels, place_key
    )
    edges = bin_edges(settings.multiplier_min, settings.multiplier_max, settings.bins)
    if ties is None:
        return _assemble(
            _pieces(run_folder, scenarios, parcels_in, settings, edges), edges
        )
    # The option near ties of each file are found on a side thread while the next
    # file is read (review round 1 speed-up); all are joined before returning.
    jobs: list[Future[None]] = []
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="b2p-ties") as aside:

        def defer(fn: Callable[..., None], *args: Any) -> None:
            jobs.append(aside.submit(fn, *args))

        pieces = _pieces(
            run_folder, scenarios, parcels_in, settings, edges, ties, defer
        )
        for job in jobs:
            job.result()
    return _assemble(pieces, edges)


def _pieces(
    run_folder: Path,
    scenarios: list[str],
    parcels_in: _Parcels,
    settings: HistogramSettings,
    edges: Array,
    ties: Any = None,
    defer: Callable[..., None] | None = None,
) -> list[_Piece]:
    """Return today's piece, then each scenario's, of a deterministic run folder."""
    pieces = [
        _piece(
            run_folder / "today.parquet",
            "today",
            TODAY,
            parcels_in,
            settings,
            edges,
            ties,
            defer,
        )
    ]
    for name in scenarios:
        path = run_folder / name / "options.parquet"
        pieces.append(
            _piece(path, "bill", name, parcels_in, settings, edges, ties, defer)
        )
    return pieces


def merge(a: Histograms, b: Histograms) -> Histograms:
    """Return the histograms of two chunks (county chunks) as one; equal strata add."""
    if not np.array_equal(a.edges, b.edges):
        raise ValueError("histograms with different bin edges cannot be merged")
    if a.place_keyed != b.place_keyed:
        raise ValueError("histograms keyed and not keyed by place cannot be merged")
    cells = sorted(set(a.cells) | set(b.cells))
    cell_of = {c: i for i, c in enumerate(cells)}
    keys = sorted(set(a.strata) | set(b.strata))
    index = {s: i for i, s in enumerate(keys)}
    nb = len(a.edges) - 1
    units = np.zeros((len(keys), nb, nb))
    parcels = np.zeros((len(keys), nb, nb), dtype=np.int64)
    affected = np.zeros(len(keys), dtype=np.int64)
    remapped: list[Array] = []
    recelled: list[Array] = []
    for h in (a, b):
        to = np.array([cell_of[c] for c in h.cells], dtype=np.int64)
        recelled.append(to[h.atom_cell] if h.atom_cell.size else h.atom_cell)
        rows = np.array([index[s] for s in h.strata], dtype=np.int64)
        if rows.size:
            units[rows] += h.units
            parcels[rows] += h.parcels
            affected[rows] += h.affected
        remapped.append(rows[h.atom_stratum] if rows.size else h.atom_stratum)
    atoms = _atoms(
        np.concatenate(remapped),
        np.concatenate(recelled),
        np.concatenate([a.atom_cost, b.atom_cost]),
        np.concatenate([a.atom_rent, b.atom_rent]),
        np.concatenate([a.atom_units, b.atom_units]),
        np.concatenate([a.atom_parcels, b.atom_parcels]),
    )
    return Histograms(
        strata=keys,
        units=units,
        parcels=parcels,
        edges=a.edges.copy(),
        affected=affected,
        atom_stratum=atoms[0],
        atom_cost=atoms[1],
        atom_rent=atoms[2],
        atom_units=atoms[3],
        atom_parcels=atoms[4],
        cells=cells,
        atom_cell=atoms[5],
        place_keyed=a.place_keyed,
    )
