"""This module builds the break-even histograms the simulation reads instead of parcels.

After choosing one option per parcel and side, it counts parcels and units per stratum
(county, scenario, side, option, use class) in log-spaced bins of the Session 04
break-even cost and rent multipliers, and keeps each distinct break-even point (atom)
with its parcel count and units, from which the draws read feasibility exactly.
Session 05 made it. Session V02b lets build take the parcels table the deterministic
run already read, so a chunk reads the store once. Session V07 (B13, D-4.4, ARCH-10)
added the geo cell to the atom key: county (the stratum's) x House x Senate district,
plus the place when a run asks for it, so every rollup is an exact sum of cells.
Session V13 (D-1.12) added the option's fee per parcel (USD, exact, not rounded) as the
third atom key axis, and reads a scenario's own today.parquet (a fee basis, benchmark
5) as that scenario's today strata. V13 WP3 (D-1.36) added the parcel's total_millage
(mills, exact) as an atom key axis, so the draws read each atom's exact cap factor.
V14a (ARCH-10, B4d, D-1.44) added the valuation path (rent_cap or for_sale, read from
the option rows' valuation column) as an atom key axis; a for-sale atom's millage is
0 (its value never reads it), and the effective_millage column (A1-5a row 5, millage
x just / market) is the millage the draws read when the files carry it.
V14b (D-1.17, D-1.19, D-1.2) keys each atom by its exact value, hard cost, other cost
and floor (USD, atom_fin) when the run carries construction financing (run.json
financing): the draws then read feasibility from financed_g, the residual with the
drawn margin on the whole cost total and the drawn carry and loan taxes outside it.
V14b WP2 (D-1.18) adds each atom's capitalised flood and wind insurance (atom_fin
columns 4 and 5) and keys its value as gross (before insurance): a draw reads value
r x gross - q x (flood + w x wind), q the atom's cap factor, w the wind multiplier.
"""

import json
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet, major
from b2p.pipeline import RUN_OPTIONS, read_parcels
from b2p.proforma import CLIP_FLAGS, VALUATIONS
from b2p.rdev import RDevPath, class_of_options, concat, group_of_options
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
        if major(s) >= 2:
            # V21 (A2-M1): a 2.x set has no switch; its option rule is the
            # pre-registered max_g (b2p.methods), the max-surplus pick.
            values["option_choice_max_surplus"] = True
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


@dataclass(frozen=True)
class FinanceTerms:
    """The run's construction loan terms (V14b, D-1.17; run.json financing): the
    deterministic k0 = 1 + builder margin, interest rate and loan-to-cost, the loan
    taxes per dollar tau, and per option alpha = 0.5 x (months + 2) / 12 and the
    loan-to-value cap. The draws move k, the rate and the loan-to-cost; the rest is
    fixed."""

    k0: float
    rate0: float
    ltc0: float
    tau: float
    alpha: dict[str, float]
    cap: dict[str, float]
    # V14b WP2 (D-1.18): the deterministic wind insurance multiplier.
    w0: float = 1.0
    # V21 WP2 (lead decision "For-sale stack in simulation"): 1 + the fixed for-sale
    # margin (builder_margin_for_sale), read by for-sale atoms at the deterministic
    # terms; None: the run has no for-sale stack (every atom reads k0).
    k0_for_sale: float | None = None
    # V11e (lead decision "for-sale k0 in histograms"): the deterministic margin
    # factor of each option valued for sale (run.json financing.for_sale_stack);
    # every other option takes k0. Read by the deterministic agreement check and,
    # since V21 WP2, by the simulation's deterministic for-sale atoms (simulate
    # _k0_for_sale), so both paths read the same value.
    k0_by_option: dict[str, float] = field(default_factory=dict)

    def k0_of(self, option: str) -> float:
        """Return the deterministic margin factor of option."""
        return self.k0_by_option.get(option, self.k0)

    def sale_k0(self) -> float | None:
        """Return the one deterministic for-sale margin factor (V21 WP2: the value
        k0_of gives every option of the for-sale stack), None without a stack. The
        stack has one margin, so two values are refused. Draws.from_frame and the
        simulation read it here, so they never diverge from _agree_fin."""
        ks = set(self.k0_by_option.values())
        if not ks:
            return None
        if len(ks) != 1:
            raise ValueError(
                f"the for-sale stack has one for-sale margin: {sorted(ks)}"
            )
        return float(next(iter(ks)))

    @classmethod
    def from_report(cls, block: dict[str, Any]) -> "FinanceTerms":
        """Return the terms of a run.json financing block."""
        opts = block["options"]
        stack = block.get("for_sale_stack") or {}
        sale_k = 1.0 + float(stack.get("builder_margin_for_sale", 0.0))
        return cls(
            k0=1.0 + float(block["builder_margin"]),
            rate0=float(block["interest_rate"]),
            ltc0=float(block["loan_to_cost"]),
            tau=(
                float("nan")
                if block["loan_tax_rate"] is None
                else float(block["loan_tax_rate"])
            ),
            alpha={o: float(v["alpha"]) for o, v in opts.items()},
            cap={o: float(v["loan_to_value_cap"]) for o, v in opts.items()},
            w0=float(block.get("wind_insurance_multiplier", 1.0)),
            k0_by_option={o: sale_k for o in stack.get("options", [])},
        )

    def of_strata(self, strata: Sequence[Stratum]) -> tuple[Array, Array]:
        """Return alpha and the loan-to-value cap per stratum (its option's)."""
        alpha = np.array([self.alpha[s.option] for s in strata], dtype=np.float64)
        cap = np.array([self.cap[s.option] for s in strata], dtype=np.float64)
        return alpha, cap


# The columns of Histograms.atom_fin (V14b), USD per atom (every parcel of an atom
# has the same numbers). V14b WP2: value is gross (before insurance); ins_flood and
# ins_wind are the capitalised annual flood and wind (at multiplier 1) insurance, so
# the value at the deterministic draw is value - (ins_flood + w0 x ins_wind).
FIN_COLUMNS: tuple[str, ...] = (
    "value", "hard", "other", "floor", "ins_flood", "ins_wind"
)  # fmt: skip
NFIN = len(FIN_COLUMNS)


def fin_rows(fin: Array) -> Array:
    """Return fin as (n, NFIN) rows; a four-column fin (no insurance) gets zeros."""
    f = np.asarray(fin, dtype=np.float64)
    if f.ndim == 2 and f.shape[1] == 4:
        return np.concatenate([f, np.zeros((f.shape[0], NFIN - 4))], axis=1)
    return f.reshape(-1, NFIN)


@dataclass(frozen=True, eq=False)
class Histograms:
    """Per-stratum two-dimensional histograms of break-even multipliers.

    units[s, i, j] and parcels[s, i, j] sum the chosen option's units and count its
    parcels with break-even cost multiplier in cost bin i and rent multiplier in rent
    bin j. Cost bins are [e_i, e_i+1) and rent bins (e_j, e_j+1], so a parcel feasible
    at default cost and rent lies at i >= one_index(edges) and j < one_index(edges).
    affected[s] counts every parcel of the stratum, also those with no multipliers
    (not computed), which no histogram holds. Today's strata carry scenario TODAY;
    a scenario with its own today (a fee basis, V13) has today strata under its name.

    The atoms are every distinct (geo cell, fee, break-even cost, break-even rent)
    point of a stratum (atom_fee: the chosen option's fee per parcel, USD, exact;
    V13 D-1.12, so parcels with different fees never share an atom; atom_millage:
    the parcel's total_millage in mills, exact, V13 D-1.36): atom_stratum
    indexes strata, atom_cell indexes cells (Session V07),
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
    atom_fee: Array = field(default_factory=lambda: np.zeros(0))
    atom_millage: Array = field(default_factory=lambda: np.zeros(0))
    # V14a (ARCH-10, D-1.44): the valuation path per atom, b2p.proforma.VALUATIONS
    # code (0 rent_cap, 1 for_sale); a for-sale atom reads value multiplier 1.
    atom_valuation: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int8))
    # V14a (D-1.43): the benchmark 4 parcels whose parking depends on r_dev, re-priced
    # per draw by b2p.rdev (not atoms; the bins hold them at the deterministic r).
    rdev: RDevPath | None = None
    # V14b (D-1.17): per atom value, hard, other and floor (USD, FIN_COLUMNS), and the
    # run's loan terms; empty (0 rows) with finance None reads the Session 04 line rule.
    atom_fin: Array = field(default_factory=lambda: np.zeros((0, NFIN)))
    finance: FinanceTerms | None = None
    # Speed only: millage_groups' result, computed once per Histograms.
    _groups: dict[str, Any] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def millage_groups(self) -> tuple[Array, list[Array]]:
        """Return the distinct atom millages (sorted) and, per value, its atom
        positions in order (V13 D-1.36); computed once, then reused by every draw
        pass of this Histograms (simulation, tornado, cap fix log)."""
        if "millage" not in self._groups:
            m = np.asarray(self.atom_millage, dtype=np.float64)
            values, inverse = np.unique(m, return_inverse=True)
            inverse = inverse.reshape(-1)
            order = np.argsort(inverse, kind="stable")
            parts = np.split(order, np.cumsum(np.bincount(inverse))[:-1])
            self._groups["millage"] = (values, parts)
        out: tuple[Array, list[Array]] = self._groups["millage"]
        return out

    def __post_init__(self) -> None:
        # Histograms made without cells (older callers, tests) hold one empty cell,
        # and without fees (before V13) a fee of 0 per atom.
        size = np.asarray(self.atom_stratum).size
        if np.asarray(self.atom_cell).size == 0 and size:
            object.__setattr__(self, "atom_cell", np.zeros(size, dtype=np.int64))
        if np.asarray(self.atom_fee).size == 0 and size:
            object.__setattr__(self, "atom_fee", np.zeros(size))
        if np.asarray(self.atom_millage).size == 0 and size:  # before V13 WP3: 0
            object.__setattr__(self, "atom_millage", np.zeros(size))
        if np.asarray(self.atom_valuation).size == 0 and size:  # before V14a: rent
            object.__setattr__(self, "atom_valuation", np.zeros(size, dtype=np.int8))
        fin = fin_rows(self.atom_fin)
        object.__setattr__(self, "atom_fin", fin)
        want = size if self.finance is not None else 0
        if fin.shape[0] != want:
            raise ValueError("financed atoms need one value, hard, other and floor "
                             "row per atom and the run's finance terms")  # fmt: skip

    @property
    def financed(self) -> bool:
        """True when the atoms carry V14b financing coefficients."""
        return self.finance is not None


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


def financed_g(
    fin: Array, alpha: Any, cap: Any, tau: float,
    c: Any, r: Any, k: Any, rate: Any, ltc: Any, q: Any = 1.0, w: Any = 1.0,
    other: Any = None,
) -> Array:  # fmt: skip
    """Return the financed residual minus the floor (V14b, D-1.17, D-1.19) of atoms
    with coefficients fin (..., 4: value, hard, other, floor) at cost multiplier c,
    value multiplier r, margin factor k = 1 + margin, loan rate and loan-to-cost
    (all broadcast): residual = r V - k T - phi min(ltc T, cap r V), T = c H + O,
    phi = alpha rate + tau, written as the larger of its two lines (LTC binding, cap
    binding), so the point is feasible exactly when the result is >= 0. Every
    financed verdict of the engine (atoms, brute force, r_dev path, p_profit) uses
    this one expression, so they round alike. V14b WP2 (D-1.18): with six columns
    (FIN_COLUMNS) the value is r V - (q I_flood + (q w) I_wind), q the cap factor
    and w the wind multiplier, the pro forma's value - (flood + w0 wind) at r = q =
    1, w = w0; with four columns there is no insurance term, with five no wind.
    other, when given, replaces column 2 (the r_dev path re-prices only that column,
    V21 WP2; the same operations, so the same bits as a copy of fin with it)."""
    m = fin.shape[-1]
    return financed_cols(
        fin[..., 0], fin[..., 1], fin[..., 2] if other is None else other,
        fin[..., 3], fin[..., 4] if m > 4 else None, fin[..., 5] if m > 5 else None,
        alpha, cap, tau, c, r, k, rate, ltc, q, w,
    )  # fmt: skip


def financed_cols(
    v: Any, h: Any, o: Any, f: Any, ins_f: Any, ins_w: Any,
    alpha: Any, cap: Any, tau: float,
    c: Any, r: Any, k: Any, rate: Any, ltc: Any, q: Any = 1.0, w: Any = 1.0,
) -> Array:  # fmt: skip
    """financed_g on its columns given apart (V30 perf): value v, hard h, other o,
    floor f, flood insurance ins_f and wind insurance ins_w (None when the atoms carry
    no such column). The same operations in the same order, so the same bits as
    financed_g on the stacked columns; the r_dev path calls it to skip the stack."""
    ins = ins_f is not None
    shape = np.broadcast_shapes(
        *(np.shape(x) for x in (v, o, alpha, cap, c, r, k, rate, ltc)),
        *((np.shape(q), np.shape(w)) if ins else ()),
    )
    # In place, two buffers per line; each step is the same IEEE operation as
    # (rv - (k + phi ltc) T) - F and (rv (1 - phi cap) - k T) - F (a + b == b + a).
    phi = np.multiply(alpha, rate, out=np.empty(shape))
    phi += tau
    total = np.multiply(c, h, out=np.empty(shape))
    total += o
    rv = np.multiply(r, v, out=np.empty(shape))
    a = np.empty(shape)
    if ins:  # rv - (q I_f + (q w) I_w), the pro forma's order of operations
        cut = np.multiply(q, ins_f, out=np.empty(shape))
        if ins_w is not None:  # five columns: flood only (no wind term)
            cut += np.multiply(np.multiply(q, w), ins_w, out=a)
        rv -= cut
    np.multiply(phi, ltc, out=a)
    a += k
    a *= total
    np.subtract(rv, a, out=a)
    a -= f
    phi *= cap
    np.subtract(1.0, phi, out=phi)
    phi *= rv
    np.multiply(k, total, out=total)
    phi -= total
    phi -= f
    return np.asarray(np.maximum(a, phi, out=a))


_AtomArrays = tuple[Array, Array, Array, Array, Array, Array, Array, Array, Array]


class FinBox(NamedTuple):
    """Per-draw products over a box of draws (V14b), each (lo, hi): rent r, c k, k,
    c ltc rate, ltc rate, c ltc, ltc (lt) and r rate (arrays or floats, broadcast);
    V14b WP2 the cap factor q, q w, q rate and q w rate (the insurance terms; 1, 1,
    rate and rate when not given)."""

    r: tuple[Any, Any]
    ck: tuple[Any, Any]
    k: tuple[Any, Any]
    clr: tuple[Any, Any]
    lr: tuple[Any, Any]
    cl: tuple[Any, Any]
    lt: tuple[Any, Any]
    rr: tuple[Any, Any]
    q: tuple[Any, Any] = (1.0, 1.0)
    qw: tuple[Any, Any] = (1.0, 1.0)
    qr: tuple[Any, Any] | None = None
    qwr: tuple[Any, Any] | None = None


def check_cap_phi(cap: Any, alpha: Any, rate_max: float, tau: float) -> None:
    """Refuse cap x phi >= 1 at the highest drawn rate (phi = alpha rate + tau): the
    fin_bounds coefficients need 1 - cap x phi > 0 (V14b gate round 1)."""
    a = np.asarray(alpha, dtype=np.float64)
    if a.size == 0:
        return
    worst = float(np.max(np.asarray(cap) * (a * rate_max + tau)))
    if not worst < 1.0:
        raise ValueError(
            f"refused: cap x phi = {worst:.6g} >= 1 (phi = alpha x rate + tau at the "
            "highest drawn interest rate); the loan-to-value cap, construction months "
            "or rate in the assumption set make carry and loan taxes exceed the value"
        )


def fin_bounds(
    v: Array, h: Array, o_lo: Array, o_hi: Array, fl: Array, alpha: Any, cap: Any,
    tau: float, b: FinBox, i_f: Any = None, i_w: Any = None,
) -> tuple[Array, Array, Array]:  # fmt: skip
    """Return the lowest and highest financed_g over a box and the bound M of its
    terms (V14b, D-1.2). With T = c H + O and phi = alpha rate + tau the LTC line is
    V r - H (c k) - O k - alpha H (c L rate) - alpha O (L rate) - tau H (c L) - tau O L
    - F and the cap line V (1 - cap tau) r - cap alpha V (r rate) - H (c k) - O k - F:
    affine in the box's products with fixed-sign coefficients (V, H, O, F, alpha, tau
    >= 0, cap tau < 1) and decreasing in O, which may itself range over [o_lo, o_hi]
    (the r_dev path). financed_g is the larger line, so its lowest is the larger
    lowest and its highest the larger highest: exact bounds of every draw's g,
    computed within about 1e-15 M. V14b WP2: insurance i_f, i_w (>= 0, None: none)
    takes I = i_f q + i_w (q w) off the value in both lines: - I on the LTC line,
    - (1 - cap tau) I + cap alpha (i_f (q rate) + i_w (q w rate)) on the cap line,
    each product with a fixed-sign coefficient, so the bounds stay valid."""
    ah, th = alpha * h, tau * h

    def cost(o: Array, i: int) -> Any:
        return (
            h * b.ck[i] + o * b.k[i] + ah * b.clr[i] + (alpha * o) * b.lr[i]
            + th * b.cl[i] + (tau * o) * b.lt[i]
        )  # fmt: skip

    low_a = v * b.r[0] - cost(o_hi, 1) - fl
    high_a = v * b.r[1] - cost(o_lo, 0) - fl
    vb, cv = v * (1.0 - cap * tau), cap * alpha * v
    low_b = vb * b.r[0] - cv * b.rr[1] - (h * b.ck[1] + o_hi * b.k[1]) - fl
    high_b = vb * b.r[1] - cv * b.rr[0] - (h * b.ck[0] + o_lo * b.k[0]) - fl
    rmax = np.maximum(np.abs(b.r[0]), np.abs(b.r[1]))
    bound = v * rmax + cost(o_hi, 1) + cv * b.rr[1] + fl
    if i_f is not None and i_w is not None:  # V14b WP2: the insurance deduction
        if b.qr is None or b.qwr is None:
            raise ValueError("a FinBox with insurance needs its q rate products")
        qr, qwr = b.qr, b.qwr
        i_hi = i_f * b.q[1] + i_w * b.qw[1]
        i_lo = i_f * b.q[0] + i_w * b.qw[0]
        ca = cap * alpha
        keep = 1.0 - cap * tau
        low_a = low_a - i_hi
        high_a = high_a - i_lo
        low_b = low_b - keep * i_hi + ca * (i_f * qr[0] + i_w * qwr[0])
        high_b = high_b - keep * i_lo + ca * (i_f * qr[1] + i_w * qwr[1])
        bound = bound + i_hi + ca * (i_f * qr[1] + i_w * qwr[1])
    return (
        np.asarray(np.maximum(low_a, low_b)),
        np.asarray(np.maximum(high_a, high_b)),
        np.asarray(bound),
    )


def _atoms(
    stratum: Array,
    cell: Array,
    cost: Array,
    rent: Array,
    units: Array,
    count: Array,
    fee: Array | None = None,
    millage: Array | None = None,
    valuation: Array | None = None,
    fin: Array | None = None,
) -> tuple[Any, ...]:
    """Return the distinct (stratum, cell, fee, millage, valuation, cost, rent)
    points, sorted, with summed units and counts: stratum, cost, rent, units, count,
    cell, fee (V13 D-1.12), millage (V13 D-1.36; None is 0 for every point, as is a
    None fee), valuation (V14a ARCH-10; None is 0, rent_cap), then fin (V14b, an
    (n, 4) key per point, FIN_COLUMNS; None: an (n, 0) array, no key). Vector work:
    one sort and one reduce."""
    fz = np.zeros((stratum.size, 0)) if fin is None else np.asarray(fin, np.float64)
    if stratum.size == 0:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0, dtype=np.int64),
            np.zeros(0, dtype=np.int64),
            np.zeros(0),
            np.zeros(0),
            np.zeros(0, dtype=np.int8),
            np.zeros((0, fz.shape[1])),
        )
    f = np.zeros(stratum.size) if fee is None else np.asarray(fee, np.float64)
    m = np.zeros(stratum.size) if millage is None else np.asarray(millage, np.float64)
    v = (
        np.zeros(stratum.size, np.int8)
        if valuation is None
        else np.asarray(valuation, np.int8)
    )
    keys = [fz[:, j] for j in range(fz.shape[1] - 1, -1, -1)]
    order = np.lexsort((*keys, rent, cost, v, m, f, cell, stratum))
    s, g, c, r, fo = stratum[order], cell[order], cost[order], rent[order], f[order]
    mo, vo = m[order], v[order]
    start = np.ones(s.size, dtype=bool)
    start[1:] = (
        (s[1:] != s[:-1])
        | (g[1:] != g[:-1])
        | (fo[1:] != fo[:-1])
        | (mo[1:] != mo[:-1])
        | (vo[1:] != vo[:-1])
        | (c[1:] != c[:-1])
        | (r[1:] != r[:-1])
    )
    if fz.shape[1]:
        fo2 = fz[order]
        start[1:] |= (fo2[1:] != fo2[:-1]).any(axis=1)
    first = np.flatnonzero(start)
    return (
        s[first].astype(np.int64),
        c[first].astype(np.float64),
        r[first].astype(np.float64),
        np.add.reduceat(np.asarray(units, np.float64)[order], first),
        np.add.reduceat(np.asarray(count, np.int64)[order], first),
        g[first].astype(np.int64),
        fo[first],
        mo[first],
        vo[first],
        fz[order][first],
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
    fee: Array | None = None,
    millage: Array | None = None,
    atom_mask: Array | None = None,
    valuation: Array | None = None,
    fin: Array | None = None,
    finance: FinanceTerms | None = None,
) -> Histograms:
    """Return the histograms of parcels given one by one: stratum[i] indexes strata,
    cost and rent are finite positive break-even multipliers, units each parcel's
    units, cell[i] indexes cells (sorted; default one empty cell for every parcel),
    fee[i] the parcel's fee (USD, default 0; V13 D-1.12, an atom key), millage[i]
    its total_millage (mills, at least 0, default 0; V13 D-1.36, an atom key).
    affected defaults to the parcels per stratum. Used by build and by tests.
    atom_mask (V14a), when given, keeps only those parcels as atoms (the r_dev path
    parcels are bins, not atoms). valuation[i] (V14a ARCH-10) is the parcel's
    valuation path code (0 rent_cap, 1 for_sale; default 0), an atom key.
    fin (V14b, (n, 4) or (n, NFIN) FIN_COLUMNS USD, finite and at least 0; four
    columns mean no insurance) with finance (the
    run's loan terms) keys each atom by its financing coefficients: the draws then
    read financed_g, not the line through (cost, 1) and (1, rent).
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
    fe = np.zeros(st.size) if fee is None else np.asarray(fee, np.float64)
    if fe.shape != st.shape or not np.isfinite(fe).all():
        raise ValueError("fee must be one finite value per parcel")
    mi = np.zeros(st.size) if millage is None else np.asarray(millage, np.float64)
    if mi.shape != st.shape or not np.isfinite(mi).all() or (mi < 0).any():
        raise ValueError("millage must be one finite value of at least 0 per parcel")
    va = (
        np.zeros(st.size, np.int8)
        if valuation is None
        else np.asarray(valuation, np.int8)
    )
    if va.shape != st.shape or (va.size and (va.min() < 0 or va.max() > 1)):
        raise ValueError("valuation must be one code 0 or 1 per parcel")
    if (fin is None) != (finance is None):
        raise ValueError("fin and finance come together")
    fi = None
    if fin is not None:
        fi = fin_rows(fin)
        if fi.shape[0] != st.size or not np.isfinite(fi).all() or (fi < 0).any():
            raise ValueError("fin must be finite values of at least 0 per parcel")
    keep = slice(None) if atom_mask is None else np.asarray(atom_mask, dtype=bool)
    atoms = _atoms(
        st[keep],
        g[keep],
        c[keep],
        r[keep],
        u[keep],
        np.ones(st.size, dtype=np.int64)[keep],
        fe[keep],
        mi[keep],
        va[keep],
        None if fi is None else fi[keep],
    )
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
        atom_fee=atoms[6],
        atom_millage=atoms[7],
        atom_valuation=atoms[8],
        place_keyed=place_keyed,
        atom_fin=atoms[9] if fi is not None else np.zeros((0, NFIN)),
        finance=finance,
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


# V14a: the public name b2p.rdev chooses each draw's option with (the same rule).
option_choice = _choice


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
        "fee": "cost_fees_today",
        "valuation": "valuation_today",
        "eff_millage": "effective_millage",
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
        "fee": "cost_fees",
        "valuation": "valuation",
        "eff_millage": "effective_millage",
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
    millage: Array  # total_millage, mills (V13 D-1.36); NaN where the store has none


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
        millage=_millage(table),
    )


def _millage(table: pa.Table) -> Array:
    """Return each parcel's total_millage (mills) as float64; NaN where it is NULL."""
    if "total_millage" not in table.column_names:
        return np.full(table.num_rows, np.nan)
    column = pc.cast(table.column("total_millage"), pa.float64())
    return np.asarray(column.to_numpy(zero_copy_only=False), dtype=np.float64)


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


def geo_cells(table: pa.Table, place_key: bool) -> tuple[list[GeoCell], Array]:
    """Return the sorted distinct geo cells of a parcels table and each parcel's cell
    (the atom key's geo cell, D-4.4; b2p.atoms reads it, V17 WP2)."""
    return _cells(table, place_key)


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
    rdev: "_RDevInput | None" = None,
    finance: FinanceTerms | None = None,
) -> _Piece:
    """Return the histograms and atoms of one file's side; ties (b2p.numprint.Ties)
    collects the parcels whose option choice is a near tie (V04 ARCH-5). defer, when
    given, runs that bookkeeping (it is called with the function and its arguments,
    e.g. on a side thread); without it the ties are found here. rdev (V14a, benchmark
    4) moves the parcels whose parking depends on r_dev out of the atoms into an
    RDevPath, and adds a stratum for every option such a parcel may choose.
    finance (V14b) adds each atom's value, hard, other and floor (atom_fin)."""
    names = dict(_SIDE_COLUMNS[side])
    value = "value_today" if side == "today" else "value"
    sfx0 = "" if side == "bill" else "_today"
    fin_cols = [value, "cost_hard_soft" + sfx0, "cost_total" + sfx0]
    extra = [value] if ties is not None else []
    schema = pq.read_schema(path).names
    # V14b WP2: the capitalised insurance columns (files before WP2 have none: 0).
    ins_cols = [f"insurance_value_{k}{sfx0}" for k in ("flood", "wind")]
    has_ins = all(c in schema for c in ins_cols)
    if finance is not None:
        want = fin_cols + (ins_cols if has_ins else [])
        extra = [*extra, *(c for c in want if c not in extra)]
    if names["fee"] not in schema:
        del names["fee"]  # a file written without the fee line: fee 0 per atom
    # V14a: the valuation path per row and the effective millage (A1-5a row 5);
    # files written before V14a have neither (rent cap, total_millage).
    if names["valuation"] not in schema:
        del names["valuation"]
    if names["eff_millage"] not in schema:
        del names["eff_millage"]
    if rdev is not None:
        have = {*names.values(), *extra}
        extra = [*extra, *(c for c in _rdev_columns(side, has_ins) if c not in have)]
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
    fee = (
        _array(table, names["fee"], np.float64)[flat]
        if "fee" in names
        else np.zeros(flat.size)
    )
    if "eff_millage" in names:
        column = pc.cast(table.column(names["eff_millage"]), pa.float64())
        eff = np.asarray(
            column.to_numpy(zero_copy_only=False), dtype=np.float64
        ).reshape(k, n)[0]
    else:
        eff = parcels.millage
    millage = eff[parcel]
    if "valuation" in names:
        sale_rows = _codes(table.column(names["valuation"]), VALUATIONS, "valuation")
        valuation = sale_rows[flat].astype(np.int8)
        millage = np.where(valuation == 1, 0.0, millage)  # never read for for-sale
    else:
        sale_rows = None
        valuation = np.zeros(flat.size, dtype=np.int8)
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
    fin = None
    if finance is not None:  # V14b: value, hard, other = total - hard, floor
        rows = flat[ok]
        v_ = _array(table, fin_cols[0], np.float64)[rows]
        h_ = _array(table, fin_cols[1], np.float64)[rows]
        o_ = np.maximum(_array(table, fin_cols[2], np.float64)[rows] - h_, 0.0)
        f_ = threshold[rows]
        if has_ins:  # value back to gross: value + (flood + w0 x wind)
            i_f = _array(table, ins_cols[0], np.float64)[rows]
            i_w = _array(table, ins_cols[1], np.float64)[rows]
            v_ = v_ + (i_f + finance.w0 * i_w)
        else:
            i_f = i_w = np.zeros(rows.size)
        fin = _agree_fin(
            path, side, feasible[ok], np.stack([v_, h_, o_, f_, i_f, i_w], axis=1),
            finance, RUN_OPTIONS, option[ok],
        )  # fmt: skip

    n_use = len(USE_CLASSES)
    key = (parcels.county[parcel] * k + option) * n_use + parcels.use[parcel]
    dep = np.zeros(n, dtype=bool)
    if rdev is None:
        present, inverse = np.unique(key, return_inverse=True)
    else:  # V14a: candidate strata of the r_dev parcels join the chosen ones
        cand = allowed & (units > 0)
        hi = rdev.high[rdev.cls][:, None]
        dep = (cand & computed & (rdev.base < hi)).any(axis=0) & (best >= 0)
        on = np.flatnonzero(dep)
        opt = np.arange(k)[:, None]
        cand_key = (parcels.county[on][None, :] * k + opt) * n_use + parcels.use[on]
        present = np.unique(np.concatenate([key, cand_key[cand[:, on]]]))
        inverse = np.searchsorted(present, key)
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
    made = from_points(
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
        fee=fee[ok],
        millage=millage[ok],
        atom_mask=None if rdev is None else ~dep[parcel][ok],
        valuation=valuation[ok],
        fin=fin,
        finance=finance,
    )
    if rdev is None:
        return made
    on = np.flatnonzero(dep)
    in_bins = np.zeros(n, dtype=bool)
    in_bins[parcel[ok]] = True
    opt = np.arange(k)[:, None]
    cand_key = (parcels.county[on][None, :] * k + opt) * n_use + parcels.use[on]
    cand = (allowed & (units > 0))[:, on]
    stratum = np.where(cand, np.searchsorted(present, cand_key), -1).astype(np.int64)
    sfx = "" if side == "bill" else "_today"

    def col(name: str) -> Array:
        return _array(table, name, np.float64).reshape(k, n)[:, on]

    path_ = RDevPath(
        side=np.full(on.size, side == "bill"),
        parcel=on.astype(np.int64),
        in_bins=in_bins[on],
        stratum=stratum,
        cell=parcels.cell[on].astype(np.int64),
        millage=eff[on],
        allowed=allowed[:, on],
        units=units[:, on],
        computed=computed[:, on],
        value=col(value),
        hard=col("cost_hard_soft" + sfx),
        fees=col("cost_fees" + sfx),
        review=col("cost_review" + sfx),
        ins_flood=(
            col("insurance_value_flood" + sfx) if has_ins else np.zeros((k, on.size))
        ),
        ins_wind=(
            col("insurance_value_wind" + sfx) if has_ins else np.zeros((k, on.size))
        ),
        floor=threshold.reshape(k, n)[:, on],
        base=rdev.base[:, on],
        cls=rdev.cls,
        cps=rdev.cps,
        group=rdev.group,
        k=rdev.k,
        lo=rdev.lo,
        hi=rdev.hi,
        low=rdev.low,
        high=rdev.high,
        q0=rdev.q0,
        max_surplus=settings.max_surplus,
        for_sale=(None if sale_rows is None else (sale_rows.reshape(k, n)[:, on] == 1)),
        **_rdev_finance(finance),
    )
    if not (np.isfinite(path_.millage).all() and (path_.millage >= 0).all()):
        raise ValueError(f"{path}: r_dev parcels need a total_millage of at least 0")
    return _with_rdev(made, path_)


class _RDevInput(NamedTuple):
    """One file side's r_dev terms (V14a): the local spaces per unit before the
    floor (options x parcels) and the run constants of <scenario>/rdev.json."""

    base: Array
    cls: Array
    cps: Array
    group: Array
    k: float
    lo: float
    hi: float
    low: Array
    high: Array
    q0: float


def _rdev_columns(side: Side, insurance: bool = True) -> list[str]:
    sfx = "" if side == "bill" else "_today"
    ins = ("insurance_value_flood", "insurance_value_wind") if insurance else ()
    return [
        "value" + sfx,
        *(f"{c}{sfx}" for c in ("cost_hard_soft", "cost_fees", "cost_review", *ins)),
    ]


def _rdev_finance(finance: FinanceTerms | None) -> dict[str, Any]:
    """Return the RDevPath financing fields of the run's terms (V14b)."""
    if finance is None:
        return {}
    return {
        "fin_alpha": np.array([finance.alpha[o] for o in RUN_OPTIONS]),
        "fin_cap": np.array([finance.cap[o] for o in RUN_OPTIONS]),
        "fin_tau": finance.tau,
        "fin_rate0": finance.rate0,
        "fin_ltc0": finance.ltc0,
        "fin_w0": finance.w0,
    }


def _with_rdev(h: Histograms, path: RDevPath | None) -> Histograms:
    return replace(h, rdev=path)


def _read_rdev(folder: Path, n: int) -> tuple[_RDevInput, _RDevInput] | None:
    """Return the (bill, today) r_dev inputs of a scenario folder, or None when it
    has no rdev.json (every scenario but benchmark 4)."""
    meta_path = folder / "rdev.json"
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if list(meta["options"]) != list(RUN_OPTIONS):
        raise ValueError(f"{meta_path}: options differ from the run's")
    t = pq.read_table(folder / "rdev.parquet")
    k = len(RUN_OPTIONS)
    common: dict[str, Any] = {
        "cls": class_of_options(RUN_OPTIONS),
        "cps": np.asarray(meta["cost_per_space"], dtype=np.float64),
        "group": group_of_options(RUN_OPTIONS),
        "k": float(meta["k"]),
        "lo": float(meta["multiplier_min"]),
        "hi": float(meta["multiplier_max"]),
        "low": np.asarray(meta["low"], dtype=np.float64),
        "high": np.asarray(meta["high"], dtype=np.float64),
        "q0": float(meta["deterministic_quantile"]),
    }
    out = []
    for name in ("parking_min_per_unit", "parking_min_per_unit_today"):
        base = _array(t, name, np.float64)
        if base.size != k * n:
            raise ValueError(f"{folder}/rdev.parquet: rows differ from the run's")
        out.append(_RDevInput(base=base.reshape(k, n), **common))
    return out[0], out[1]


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


def _agree_fin(
    path: Path, side: str, feasible: Array, fin: Array, finance: FinanceTerms,
    options: Sequence[str], option: Array,
) -> Array:  # fmt: skip
    """Return fin with the floor of rows whose financed_g at the deterministic draw
    rounding put against Session 04 feasibility moved just past 0 (V14b), so the
    draws at defaults count what the pro forma did. Raise ValueError when a row
    disagrees beyond rounding (relative 1e-9 of its terms)."""
    alpha = np.array([finance.alpha[o] for o in options])[option]
    cap = np.array([finance.cap[o] for o in options])[option]
    # V11e: each row's option margin (for-sale options their own; same IEEE result
    # as the scalar k0 on every other row).
    k0 = np.array([finance.k0_of(o) for o in options])[option]
    g = financed_g(fin, alpha, cap, finance.tau, 1.0, 1.0, k0,
                   finance.rate0, finance.ltc0, 1.0, finance.w0)  # fmt: skip
    wrong = feasible != (g >= 0.0)
    if not wrong.any():
        return fin
    scale = fin.sum(axis=1) * (1.0 + k0)
    if (np.abs(g[wrong]) > _ROUNDING * scale[wrong]).any():
        raise ValueError(
            f"{path} ({side}): {int(wrong.sum())} rows have a financed residual "
            "that disagrees with their feasible flag beyond rounding"
        )
    out = fin.copy()
    step = np.abs(g[wrong]) + _NUDGE * scale[wrong]
    out[wrong, 3] = np.where(
        feasible[wrong], np.maximum(out[wrong, 3] - step, 0.0), out[wrong, 3] + step
    )
    g2 = financed_g(out[wrong], alpha[wrong], cap[wrong], finance.tau, 1.0, 1.0,
                    k0[wrong], finance.rate0, finance.ltc0, 1.0,
                    finance.w0)  # fmt: skip
    if (feasible[wrong] != (g2 >= 0.0)).any():
        raise ValueError(f"{path} ({side}): financed feasibility at defaults lost")
    return out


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
        np.concatenate([p.atom_fee for p in pieces]),
        np.concatenate([p.atom_millage for p in pieces]),
        np.concatenate([p.atom_valuation for p in pieces]),
        _fins([p.atom_fin for p in pieces], [p.finance for p in pieces]),
    )
    finance = _one_finance([p.finance for p in pieces])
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
        atom_fee=atoms[6],
        atom_millage=atoms[7],
        atom_valuation=atoms[8],
        place_keyed=pieces[0].place_keyed,
        atom_fin=atoms[9] if finance is not None else np.zeros((0, NFIN)),
        finance=finance,
        rdev=concat(
            [
                _remap(p.rdev, rank[np.arange(len(p.strata)) + o], None)
                for p, o in zip(pieces, offsets, strict=False)
                if p.rdev is not None
            ]
        ),
    )


def _one_finance(terms: list[FinanceTerms | None]) -> FinanceTerms | None:
    """Return the one finance terms of pieces or chunks; None entries (pieces with
    no atoms, e.g. an empty chunk) are skipped, the rest must be equal."""
    found = [f for f in terms if f is not None]
    if not found:
        return None
    if any(f != found[0] for f in found):
        raise ValueError("histograms with different finance terms cannot be joined")
    return found[0]


def _fins(fins: list[Array], terms: list[FinanceTerms | None]) -> Array | None:
    """Return the joined atom_fin rows, or None when no part carries finance (a
    part without finance and with atoms then fails the Histograms row check)."""
    if all(f is None for f in terms):
        return None
    return np.concatenate([fin_rows(f) for f in fins])


def _remap(path: RDevPath, rows: Array, cells: Array | None) -> RDevPath:
    """Return path with its strata (and cells, when given) renumbered."""
    st = np.where(path.stratum >= 0, rows[np.maximum(path.stratum, 0)], -1)
    cell = path.cell if cells is None else cells[path.cell]
    return path.with_rows(st.astype(np.int64), cell.astype(np.int64))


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
    # V14b (D-1.17): a run with financing keys its atoms by their coefficients.
    block = run.get("financing")
    finance = None if block is None else FinanceTerms.from_report(block)
    if ties is None:
        return _assemble(
            _pieces(
                run_folder, scenarios, parcels_in, settings, edges, finance=finance
            ),  # fmt: skip
            edges,
        )
    # The option near ties of each file are found on a side thread while the next
    # file is read (review round 1 speed-up); all are joined before returning.
    jobs: list[Future[None]] = []
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="b2p-ties") as aside:

        def defer(fn: Callable[..., None], *args: Any) -> None:
            jobs.append(aside.submit(fn, *args))

        pieces = _pieces(
            run_folder, scenarios, parcels_in, settings, edges, ties, defer,
            finance,
        )  # fmt: skip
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
    finance: FinanceTerms | None = None,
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
            finance=finance,
        )
    ]
    for name in scenarios:
        path = run_folder / name / "options.parquet"
        # V14a D-1.43: benchmark 4's r_dev terms (None for every other scenario).
        rd = _read_rdev(run_folder / name, len(parcels_in.co_no))
        pieces.append(
            _piece(
                path, "bill", name, parcels_in, settings, edges, ties, defer,
                None if rd is None else rd[0], finance,
            )
        )  # fmt: skip
        own = run_folder / name / "today.parquet"
        if own.is_file():  # V13 D-1.20 fee basis, V14a r_dev: the scenario's today
            pieces.append(
                _piece(
                    own, "today", name, parcels_in, settings, edges, ties, defer,
                    None if rd is None else rd[1], finance,
                )
            )  # fmt: skip
        elif rd is not None:
            raise ValueError(f"{run_folder / name}: r_dev needs the scenario's today")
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
    paths: list[RDevPath] = []
    for h in (a, b):
        to = np.array([cell_of[c] for c in h.cells], dtype=np.int64)
        recelled.append(to[h.atom_cell] if h.atom_cell.size else h.atom_cell)
        rows = np.array([index[s] for s in h.strata], dtype=np.int64)
        if rows.size:
            units[rows] += h.units
            parcels[rows] += h.parcels
            affected[rows] += h.affected
        remapped.append(rows[h.atom_stratum] if rows.size else h.atom_stratum)
        if h.rdev is not None:
            paths.append(_remap(h.rdev, rows, to))
    atoms = _atoms(
        np.concatenate(remapped),
        np.concatenate(recelled),
        np.concatenate([a.atom_cost, b.atom_cost]),
        np.concatenate([a.atom_rent, b.atom_rent]),
        np.concatenate([a.atom_units, b.atom_units]),
        np.concatenate([a.atom_parcels, b.atom_parcels]),
        np.concatenate([a.atom_fee, b.atom_fee]),
        np.concatenate([a.atom_millage, b.atom_millage]),
        np.concatenate([a.atom_valuation, b.atom_valuation]),
        _fins([a.atom_fin, b.atom_fin], [a.finance, b.finance]),
    )
    finance = _one_finance([a.finance, b.finance])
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
        atom_fee=atoms[6],
        atom_millage=atoms[7],
        atom_valuation=atoms[8],
        place_keyed=a.place_keyed,
        atom_fin=atoms[9] if finance is not None else np.zeros((0, NFIN)),
        finance=finance,
        rdev=concat(paths),
    )
