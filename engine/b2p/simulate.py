"""This module runs the draws over the break-even histograms, never over parcels.

Per draw it reads feasible units and parcels per stratum exactly from the histograms'
break-even atoms, then gives permits, completions and stock per county, scenario and
side over the horizon. Session 05 made it; Session 06 applies each option group's
own take-up rate. Session V13 (D-1.36) reads each atom's value multiplier at its own
millage: premium x (cap0 + m) / (cap + m), one exact pass per distinct rent vector.
Session V14b (D-1.17, D-1.19, D-1.2) reads financed atoms by histograms.financed_g at
the drawn margin, interest rate and loan-to-cost; the settle box spans those axes too
(the residual is affine in eight per-draw products, so the box bounds are exact).
V14b WP2 (D-1.18): a financed atom's value is r x gross - q x (flood + w x wind) (q
the atom's cap factor, w the drawn wind insurance multiplier); the box spans q, q w,
q rate and q w rate too, each a product with a fixed-sign coefficient.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p.assumptions import AssumptionSet
from b2p.draws import (
    LAG_KEYS,
    TAKE_UP_GROUPS,
    DrawFrame,
    FinanceDraws,
    RentSplit,
    cap_factor,
    lag,
    lag_months,
    take_up,
    take_up_group,
)
from b2p.histograms import (
    FinBox,
    Histograms,
    Side,
    check_cap_phi,
    feasible_rule,
    fin_bounds,
    financed_g,
    rule_sign,
)
from b2p.numprint import Ties
from b2p.options import COST_GROUPS, cost_group_index
from b2p.rdev import sums as rdev_sums

Array = npt.NDArray[Any]

# The building options a stratum may hold, in registry order (V13, b2p.options).
OPTIONS: tuple[str, ...] = tuple(LAG_KEYS)
# Numeric guards of the exact feasibility read, not assumptions: the margin (relative
# to the size of the terms of g) past which an atom's verdict is the same at every
# draw of the box, far above rounding (about 1e-15); and the atoms evaluated at once.
_SETTLE_MARGIN = 1e-12
_ATOM_CHUNK = 4096
# Draws per tile of nearby draws (see feasible_units); a speed setting only.
_TILE_DRAWS = 64


class Group(NamedTuple):
    """One simulated series: a county, a scenario (or today) and a side."""

    county_fips: str
    scenario: str
    side: Side


@dataclass(frozen=True, eq=False)
class Simulated:
    """Per group (county, scenario, side) and draw, the simulated series.

    permits, completions and stock have shape (groups, draws, horizon); stock is the
    running sum of completions (new units only). feasible_units and feasible_parcels
    have shape (groups, draws). groups are sorted; index finds one.
    """

    groups: list[Group]
    permits: Array
    completions: Array
    stock: Array
    feasible_units: Array
    feasible_parcels: Array
    # V21 (D-1.1): years per step of the horizon axis; 1 on the 1.x yearly path, 5 on
    # the 2.x hazard path, whose one step is the five-year total.
    period_years: int = 1
    # V21 WP2 (D-1.41): the expected five-year ADUs per group and draw, (groups,
    # draws), on the 2.x path only; never part of permits or the BPS sum.
    adu: Array | None = None
    # V21 WP2 (D-1.42): the five-year new-plat units per group and class, (groups,
    # classes), already inside permits; the same on both sides.
    new_plat: Array | None = None
    # V21 WP2: where the demand ceiling (new plats included) bound, (groups, draws)
    cap_binds: Array | None = None
    # V21 WP2 (lead, WP2 check): True per group where 5 x new_plat alone is above
    # the demand ceiling (parcel part 0 in every draw); None off the 2.x path.
    plat_over_ceiling: Array | None = None
    # V21 WP2 (D-4.7): the RQMC replicate of each draw, (draws,), on the 2.x path
    replicate: Array | None = None
    # V23 (A2-10, D-4.4): per atom-set row (a geo cell of a county, scenario and
    # side) and draw, the expected five-year parcel units before the ceiling and the
    # ADUs, from the same evaluate pass; None unless simulate was asked for cells
    cell_units: Array | None = None
    cell_adu: Array | None = None
    # V21 (team lead decision 2026-11-22): the five-year units per group and draw
    # before the demand ceiling, new plats included, (groups, draws), on the 2.x
    # path only; the uncapped supply potential beside a demand-limited headline.
    uncapped: Array | None = None

    def index(self, county_fips: str, scenario: str, side: str) -> int:
        """Return the position of a group; raise ValueError when it is not there."""
        try:
            return self.groups.index(Group(county_fips, scenario, side))  # type: ignore[arg-type]
        except ValueError:
            raise ValueError(
                f"no simulated group {county_fips} {scenario} {side}"
            ) from None


def bin_centers(edges: Array) -> Array:
    """Return each bin's center in log terms, the square root of its two edges."""
    e = np.asarray(edges, dtype=np.float64)
    return np.asarray(np.sqrt(e[:-1] * e[1:]), dtype=np.float64)


def brute_force_feasible(
    bc: Array, br: Array, cost_mult: float, rent_mult: float
) -> Array:
    """Return per parcel whether it is feasible with cost and rent scaled.

    bc and br are the Session 04 break-even cost and rent multipliers; the rule is
    histograms.feasible_rule (the break-even line through (bc, 1) and (1, br)). A NaN
    multiplier is never feasible. This is the test oracle of feasible_units.
    """
    return feasible_rule(bc, br, float(cost_mult), float(rent_mult))


def _draws(cost_mult: Array, rent_mult: Array) -> tuple[Array, Array]:
    """Return (cost, rent) per draw; cost is (n,) for every option or, V13, (n,
    len(COST_GROUPS)) one column per hard-cost group, collapsed to (n,) when every
    column is the same."""
    c = np.asarray(cost_mult, dtype=np.float64)
    r = np.asarray(rent_mult, dtype=np.float64)
    if c.ndim == 2 and c.shape[1] == len(COST_GROUPS) and (c == c[:, :1]).all():
        c = c[:, 0]
    if (
        r.ndim != 1
        or c.shape[:1] != r.shape
        or not (c.ndim == 1 or (c.ndim == 2 and c.shape[1] == len(COST_GROUPS)))
    ):
        raise ValueError(
            f"cost and rent multipliers must be one value per draw: {c.shape}, "
            f"{r.shape}"
        )
    if not (np.isfinite(c).all() and np.isfinite(r).all()):
        raise ValueError("cost and rent multipliers must be finite numbers")
    return c, r


def _extremes(
    bc: Array, br: Array, sign: Array, c: Array, r: Array
) -> tuple[Array, Array, Array]:
    """Return per atom the lowest and highest signed g over the four corners of the
    box spanned by the draws, and the bound M of the size of g's terms there.

    For one atom, g of feasible_rule is affine in (cost, rent) (bc - 1 is rounded
    once per atom, the rest is exact), so over the box its extremes lie at the four
    corners. Rounding moves a computed g by at most about 6 x 2^-53 x M, M = |rent
    (bc - 1)| + |cost - 1| + |bc - cost| |br| bounded over the box.
    """
    lo_c, hi_c, lo_r, hi_r = c.min(), c.max(), r.min(), r.max()
    bm1 = bc - 1.0
    bound = (
        max(abs(lo_r), abs(hi_r)) * np.abs(bm1)
        + max(abs(lo_c - 1.0), abs(hi_c - 1.0))
        + (np.abs(bc) + max(abs(lo_c), abs(hi_c))) * np.abs(br)
    )
    low = np.full(bc.size, np.inf)
    high = np.full(bc.size, -np.inf)
    for cc in (lo_c, hi_c):
        for rr in (lo_r, hi_r):
            g = ((rr * bm1 - (cc - 1.0)) - (bc - cc) * br) * sign
            np.minimum(low, g, out=low)
            np.maximum(high, g, out=high)
    return low, high, bound


def _settled(
    bc: Array, br: Array, sign: Array, c: Array, r: Array
) -> tuple[Array, Array]:
    """Return per atom (always, never): feasible at every draw, or at none.

    An atom whose signed g clears _SETTLE_MARGIN x M at all four corners of the box
    (see _extremes) has the same verdict, as computed, at every draw. Others are
    evaluated draw by draw.
    """
    low, high, bound = _extremes(bc, br, sign, c, r)
    margin = _SETTLE_MARGIN * bound
    return low > margin, high < -margin


def feasible_units(
    h: Histograms,
    cost_mult: Array,
    rent_mult: "Array | RentSplit",
    ties: Ties | None = None,
    r_dev_u: Array | None = None,
    finance: FinanceDraws | None = None,
    for_sale: tuple[Array, float] | None = None,
) -> tuple[Array, Array]:
    """Return feasible units and parcels per stratum and draw, each shape (S, n).

    V21 WP2 (lead decision "For-sale stack in simulation"): for_sale is (cost
    multiplier (n, groups), 1 + fixed margin) of the options valued for sale
    (DrawFrame.cost_mult_for_sale, margin_k_for_sale): those atoms read it in every
    draw, in their own passes; the rental atoms read cost_mult and finance as
    before (the same counts). None reads every atom at cost_mult and finance.

    V14b (D-1.17, D-1.19): when h.financed, every atom is read by
    histograms.financed_g at its value, hard, other and floor with the draw's cost
    and value multipliers and finance (FinanceDraws: k = 1 + margin, rate, loan-to-
    cost; None: the run's deterministic terms at every draw). Its settle box (D-1.2)
    spans the cost, rent, margin, rate and loan-to-cost axes: see _fin_box.

    V14a (D-1.43, D-1.2): a Histograms with an r_dev path (benchmark 4) adds its
    parcels per draw at r_dev from r_dev_u (one comonotone uniform per draw; None
    reads the deterministic quantile): b2p.rdev settles those whose option and
    verdict are the same at every corner of the (cost, rent, r_dev) box and re-prices
    the rest exactly, so the counts equal a brute-force re-run per draw.

    Feasibility is read exactly from the stratum's break-even atoms (each distinct
    break-even point with its summed parcels and units) by feasible_rule, so the
    counts equal brute_force_feasible over the parcels. Atoms feasible at every draw
    or at none (judged over the box spanned by the draws, see _settled) add once; the
    rest are evaluated as draws x atoms in chunks of _ATOM_CHUNK. Units are whole
    numbers, so the float sums are exact.

    ties (a b2p.numprint.Ties, V04 ARCH-5) collects the near ties met on the way: an
    atom whose |g| at some draw is within the window of 0 relative to M (step
    "verdict"), and one whose corner extremes over the whole draw box lie within the
    window of +/- the settle margin (step "settle"). The counts never depend on it.

    rent_mult (V13 D-1.36) is either one value multiplier per draw read at every atom,
    or a RentSplit (DrawFrame.rent_split()): then each atom is read at premium x
    cap_factor(cap0, cap, its millage), exactly, in one pass per distinct rent vector
    (atoms grouped by millage; groups with the same vector merge, so an undrawn cap
    rate costs one pass). Within a pass the rent is one value per draw, so g stays
    affine in (cost, rent) and the four-corner settle box is exact per atom; the cap
    factor is monotone (decreasing in cap) but the box is taken from the realised
    rents of that millage, never from the cap draws' signs.
    """
    c, r = _draws(cost_mult, _flat(rent_mult))
    n, s = r.size, len(h.strata)
    if s == 0:
        return np.zeros((0, n)), np.zeros((0, n), dtype=np.int64)
    st = np.asarray(h.atom_stratum, dtype=np.int64)
    bc = np.asarray(h.atom_cost, dtype=np.float64)
    br = np.asarray(h.atom_rent, dtype=np.float64)
    wu = np.asarray(h.atom_units, dtype=np.float64)
    wp = np.asarray(h.atom_parcels, dtype=np.float64)
    if not (st.ndim == 1 and st.shape == bc.shape == br.shape == wu.shape == wp.shape):
        raise ValueError("the histogram atoms must be one value per atom")
    if st.size and (st.min() < 0 or st.max() >= s or (np.diff(st) < 0).any()):
        raise ValueError(f"atom strata must be sorted and lie within the {s} strata")
    if not (np.isfinite(bc).all() and np.isfinite(br).all()):
        raise ValueError("histogram atoms must hold finite break-even multipliers")
    groups = _rent_groups(h, rent_mult, r)
    group = _atom_groups(h, st) if c.ndim == 2 else None
    fd = _finance_of(h, n, finance)
    kern = _kernel(h, st, (bc, br, wu, wp), fd, ties)
    fs = _for_sale_of(h, c, finance, for_sale)
    if fs is None:
        units, parcels = _exact(st, s, c, groups, group, kern)
    else:
        kern_fs = _kernel(
            h, st, (bc, br, wu, wp), fd._replace(k=np.full(n, fs[1])), ties
        )
        units, parcels = _exact_sale(
            st, s, (c, group, kern), (fs[0], _atom_groups(h, st), kern_fs), groups,
            np.asarray(h.atom_valuation) == 1,
        )  # fmt: skip
    if h.rdev is not None:
        ru, rp = rdev_sums(
            h.rdev, h.rdev.stratum, s, c, rent_mult, r_dev_u, fd, for_sale=fs
        )
        units += ru
        parcels += rp
    return units, parcels


def frame_for_sale(frame: DrawFrame) -> tuple[Array, float] | None:
    """The frame's for-sale stack (V21 WP2) as feasible_units reads it, or None."""
    if frame.cost_mult_for_sale is None or frame.margin_k_for_sale is None:
        return None
    return np.asarray(frame.cost_mult_for_sale), float(frame.margin_k_for_sale)


def _for_sale_of(
    h: Histograms, c: Array, finance: FinanceDraws | None,
    for_sale: tuple[Array, float] | None,
) -> tuple[Array, float] | None:  # fmt: skip
    """The for-sale stack to read (V21 WP2): the frame's, checked; else, when the
    run reads its deterministic terms (finance None) and they hold a for-sale margin
    (V11e's FinanceTerms.k0_by_option, the k0_of the agreement check reads), the
    cost multiplier with that margin; else None. None as well when no atom of h is
    valued for sale."""
    sale = np.asarray(h.atom_valuation) == 1
    if sale.size != np.asarray(h.atom_stratum).size or not sale.any():
        sale_rdev = h.rdev is not None and h.rdev.for_sale is not None
        if not sale_rdev:
            return None
    n = c.shape[0]
    if for_sale is None:
        if finance is not None or h.finance is None:
            return None
        whole = sale.size == np.asarray(h.atom_stratum).size
        k0 = _k0_for_sale(h, sale if whole else np.zeros(0, dtype=bool))
        if k0 is None:
            return None
        cc = c if c.ndim == 2 else np.repeat(c[:, None], len(COST_GROUPS), axis=1)
        return np.asarray(cc, dtype=np.float64), float(k0)
    c_fs = np.asarray(for_sale[0], dtype=np.float64)
    if c_fs.shape != (n, len(COST_GROUPS)) or not np.isfinite(c_fs).all():
        raise ValueError(f"the for-sale cost needs shape ({n}, {len(COST_GROUPS)})")
    k_fs = float(for_sale[1])
    if not (np.isfinite(k_fs) and k_fs > 0.0):
        raise ValueError("the for-sale k (1 + margin) must be above 0")
    return c_fs, k_fs


def _k0_for_sale(h: Histograms, sale: Array) -> float | None:
    """The one deterministic for-sale margin factor of h's terms (V11e k0_of, lead
    decision "for-sale k0 in histograms"): None when the run has no for-sale stack.
    The stack has one margin, so two values, or a for-sale atom whose option has no
    for-sale margin, are refused (the agreement check would price it otherwise)."""
    assert h.finance is not None  # noqa: S101
    by = h.finance.k0_by_option
    k0 = h.finance.sale_k0()
    if k0 is None:
        return None
    if sale.any():
        st = np.unique(np.asarray(h.atom_stratum)[sale])
        missing = sorted({h.strata[int(i)].option for i in st} - set(by))
        if missing:
            raise ValueError(f"for-sale atoms with no for-sale margin: {missing}")
    return k0


def _exact_sale(
    rows: Array, s: int, rent: "tuple[Array, Array | None, _Kernel]",
    sale: "tuple[Array, Array, _Kernel]", groups: "_RentGroups", is_sale: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """_exact with the for-sale atoms in their own passes at their own cost
    multiplier and kernel (V21 WP2). Counts are whole numbers, so splitting the
    passes changes no sum."""
    rent_groups: _RentGroups = []
    sale_groups: _RentGroups = []
    for atoms, r, q in groups:
        every = np.arange(rows.size) if atoms is None else atoms
        on = is_sale[every]
        if (~on).any():
            rent_groups.append((every[~on], r, q))
        if on.any():
            sale_groups.append((every[on], r, q))
    n = rent[0].shape[0]
    units, parcels = np.zeros((s, n)), np.zeros((s, n), dtype=np.int64)
    if rent_groups:
        units, parcels = _exact(rows, s, rent[0], rent_groups, rent[1], rent[2])
    if sale_groups:
        u2, p2 = _exact(rows, s, sale[0], sale_groups, sale[1], sale[2])
        units += u2
        parcels += p2
    return units, parcels


def _flat(rent_mult: "Array | RentSplit") -> Array:
    """Return the rent multiplier per draw at millage 0 (shape checks read it)."""
    if isinstance(rent_mult, RentSplit):
        if not (
            rent_mult.premium.shape == rent_mult.cap.shape
            and np.isfinite(rent_mult.cap0)
            and rent_mult.cap0 > 0.0
            and (np.asarray(rent_mult.cap) > 0.0).all()
        ):
            raise ValueError("a rent split needs one premium and cap above 0 per draw")
        return rent_mult.at(0.0)
    return np.asarray(rent_mult, dtype=np.float64)


# (atoms, value multiplier per draw, cap factor q per draw): V14b WP2 reads q for the
# insurance deduction, r = premium x q for rent capitalised atoms, 1 and 1 for sale.
_RentGroups = list[tuple[Array | None, Array, Array]]


def _rent_groups(h: Histograms, rent: "Array | RentSplit", flat: Array) -> _RentGroups:
    """Return (atoms, rent per draw) per distinct rent vector; atoms None is every
    atom, else sorted atom positions (so each keeps stratum order).

    V14a: for-sale atoms (atom_valuation 1) form a group read at 1 per draw.
    A plain array is one group. A RentSplit reads each distinct atom millage once:
    premium x cap_factor (D-1.36); millages whose vectors are equal (an undrawn cap
    rate gives factor 1 at every millage) merge into one group.
    """
    sale = np.asarray(h.atom_valuation) == 1
    if sale.size != np.asarray(h.atom_stratum).size or not sale.any():
        return _rent_only_groups(h, rent, flat)
    # V14a (D-1.44): for-sale atoms read value multiplier 1 at every draw (their
    # value never reads the rent premium, the cap rate or the millage).
    ones = np.ones(flat.size)
    merged: dict[bytes, tuple[list[Array], Array, Array]] = {
        ones.tobytes() * 2: ([np.flatnonzero(sale)], ones, ones)
    }
    rent_atoms = np.flatnonzero(~sale)
    for atoms, column, qc in _rent_only_groups(h, rent, flat):
        own = rent_atoms if atoms is None else atoms[~sale[atoms]]
        if own.size:
            col = np.ascontiguousarray(column)
            qq = np.ascontiguousarray(qc)
            merged.setdefault(col.tobytes() + qq.tobytes(), ([], col, qq))[0].append(
                own
            )
    if len(merged) == 1:
        return [(None, ones, ones)]
    return [(np.sort(np.concatenate(a)), col, qq) for a, col, qq in merged.values()]


def _rent_only_groups(
    h: Histograms, rent: "Array | RentSplit", flat: Array
) -> _RentGroups:
    """Return _rent_groups as if every atom were valued by rent capitalisation."""
    ones = np.ones(flat.size)
    if not isinstance(rent, RentSplit):
        return [(None, flat, ones)]
    m = np.asarray(h.atom_millage, dtype=np.float64)
    if m.size == 0:
        return [(None, flat, ones)]
    if not (np.isfinite(m).all() and (m >= 0).all()):
        raise ValueError("atom millage must be finite and at least 0")
    values, parts = h.millage_groups()
    if values.size == 1:
        v = float(values[0])
        return [(None, rent.at(v), cap_factor(rent.cap0, rent.cap, v))]
    rents = rent.at(values)  # (n, distinct millages)
    qs = cap_factor(rent.cap0, rent.cap[:, None], values.reshape(1, -1))
    merged: dict[bytes, tuple[list[Array], Array, Array]] = {}
    for k, atoms in enumerate(parts):
        column = np.ascontiguousarray(rents[:, k])
        qc = np.ascontiguousarray(qs[:, k])
        merged.setdefault(column.tobytes() + qc.tobytes(), ([], column, qc))[0].append(
            atoms
        )
    if len(merged) == 1:
        _, col, qc = next(iter(merged.values()))
        return [(None, col, qc)]
    return [(np.sort(np.concatenate(a)), col, qc) for a, col, qc in merged.values()]


# A pass kernel: (output rows of its atoms, row count, atom positions or None for
# every atom, cost per draw, rent per draw, cap factor per draw) -> feasible units
# and parcels.
_Kernel = Callable[[Array, int, Array | None, Array, Array, Array], tuple[Array, Array]]


def _finance_of(h: Histograms, n: int, finance: FinanceDraws | None) -> FinanceDraws:
    """Return the finance draws to read h's atoms at (V14b): finance, checked, or
    the run's deterministic terms at every draw when it is None."""
    if finance is None:
        t = h.finance
        if t is None:
            return FinanceDraws(np.ones(n), np.zeros(n), np.zeros(n), np.ones(n))
        return FinanceDraws(
            np.full(n, t.k0), np.full(n, t.rate0), np.full(n, t.ltc0), np.full(n, t.w0)
        )
    wind = finance.wind
    if wind is None:  # V14b WP2: the run's deterministic wind multiplier
        wind = np.full(n, 1.0 if h.finance is None else h.finance.w0)
    out = FinanceDraws(
        np.asarray(finance.k, dtype=np.float64),
        np.asarray(finance.rate, dtype=np.float64),
        np.asarray(finance.ltc, dtype=np.float64),
        np.asarray(wind, dtype=np.float64),
    )
    parts: tuple[Array, ...] = (out.k, out.rate, out.ltc, np.asarray(out.wind))
    for name, x in zip(("k", "rate", "ltc", "wind"), parts, strict=True):
        if x.shape != (n,) or not np.isfinite(x).all() or (x < 0).any():
            raise ValueError(f"finance {name} must be one finite value >= 0 per draw")
    if not (out.k > 0).all() or (out.ltc > 1).any():
        raise ValueError("finance k must be above 0 and loan-to-cost at most 1")
    return out


def _kernel(
    h: Histograms,
    st: Array,
    arrays: tuple[Array, Array, Array, Array],
    fd: FinanceDraws,
    ties: Ties | None,
) -> _Kernel:
    """Return the pass kernel of h's atoms: financed_g (V14b) or the line rule."""
    bc, br, wu, wp = arrays
    if not h.financed:

        def line(
            rows: Array, s: int, sub: Array | None, c: Array, r: Array, q: Array
        ) -> tuple[Array, Array]:
            if sub is None:
                return _feasible_sums(rows, s, bc, br, wu, wp, c, r, h, ties)
            return _feasible_sums(
                rows, s, bc[sub], br[sub], wu[sub], wp[sub], c, r, h, ties, sub
            )

        return line
    assert h.finance is not None  # noqa: S101 (financed says so)
    terms = h.finance
    alpha_s, cap_s = terms.of_strata(h.strata)
    fin = np.asarray(h.atom_fin, dtype=np.float64)
    if fin.shape[1] > 4 and not fin[:, 4:].any():  # speed: no insurance term at all
        fin = np.ascontiguousarray(fin[:, :4])
    elif fin.shape[1] > 5 and not fin[:, 5].any():  # speed: flood only, no wind
        fin = np.ascontiguousarray(fin[:, :5])
    alpha, cap = alpha_s[st], cap_s[st]

    def financed(
        rows: Array, s: int, sub: Array | None, c: Array, r: Array, q: Array
    ) -> tuple[Array, Array]:
        if sub is None:
            parts = (fin, alpha, cap, wu, wp)
        else:
            parts = (fin[sub], alpha[sub], cap[sub], wu[sub], wp[sub])
        return _fin_sums(rows, s, parts, terms.tau, c, (r, q), fd, h, ties, sub)

    return financed


def _exact(
    rows: Array,
    s: int,
    c: Array,
    groups: _RentGroups,
    cost_group: Array | None,
    kern: _Kernel,
) -> tuple[Array, Array]:
    """Return the kernel's sums over every (rent group, cost group) pass: each atom is
    read once, at its millage's rent and its cost group's column of c (V13 D-1.11,
    D-1.36). rows (sorted) indexes the s output rows. A pass reads only the rows
    its atoms hold, so many small passes stay cheap."""
    if len(groups) == 1 and groups[0][0] is None and c.ndim == 1:
        return kern(rows, s, None, c, groups[0][1], groups[0][2])
    n = c.shape[0]
    units = np.zeros((s, n))
    parcels = np.zeros((s, n), dtype=np.int64)
    for atoms, r, q in groups:
        every = np.arange(rows.size) if atoms is None else atoms
        if cost_group is None:
            passes = [(every, c)]
        else:
            of = cost_group[every]
            passes = [(every[of == g], c[:, g]) for g in range(c.shape[1])]
        for sub, cc in passes:
            if not sub.size:
                continue
            rs = rows[sub]
            start = np.r_[True, rs[1:] != rs[:-1]]
            present = rs[start]
            local = np.cumsum(start) - 1
            u, p = kern(local, present.size, sub, cc, r, q)
            units[present] += u
            parcels[present] += p
    return units, parcels


def _atom_groups(h: Histograms, st: Array) -> Array:
    """Return per atom the COST_GROUPS index of its stratum's option."""
    of_stratum = np.array(
        [cost_group_index(t.option) for t in h.strata], dtype=np.int64
    )
    return of_stratum[st] if st.size else np.zeros(0, dtype=np.int64)


def feasible_by_cell(
    h: Histograms,
    cost_mult: Array,
    rent_mult: "Array | RentSplit",
    r_dev_u: Array | None = None,
    finance: FinanceDraws | None = None,
    for_sale: tuple[Array, float] | None = None,
) -> tuple[Array, Array, Array]:
    """Return (keys, units, parcels): keys has one (stratum, cell) row per pair that
    holds atoms, sorted; units and parcels have shape (pairs, draws) (Session V07,
    D-4.4). Read exactly like feasible_units, so summing the pairs of a stratum
    gives its feasible_units row exactly, and any rollup (county, House, Senate,
    place) is an exact per-draw sum of cells. rent_mult and finance (V14b) as
    feasible_units."""
    c, r = _draws(cost_mult, _flat(rent_mult))
    st = np.asarray(h.atom_stratum, dtype=np.int64)
    cell = np.asarray(h.atom_cell, dtype=np.int64)
    if cell.shape != st.shape:
        raise ValueError("the histogram atoms must hold one cell per atom")
    width = max(len(h.cells), 1)
    pair = st * width + cell
    path = h.rdev
    if path is None:
        present, group = np.unique(pair, return_inverse=True)
    else:  # V14a: the r_dev parcels' candidate (stratum, cell) pairs too
        cand = path.stratum >= 0
        path_pair = path.stratum * width + path.cell[None, :]
        present = np.unique(np.concatenate([pair, path_pair[cand]]))
        group = np.searchsorted(present, pair)
    if (np.diff(group.reshape(-1)) < 0).any():
        raise ValueError("atoms must be sorted by stratum and cell")
    keys = np.stack([present // width, present % width], axis=1)
    arrays = (
        group.reshape(-1).astype(np.int64),
        np.asarray(h.atom_cost, dtype=np.float64),
        np.asarray(h.atom_rent, dtype=np.float64),
        np.asarray(h.atom_units, dtype=np.float64),
        np.asarray(h.atom_parcels, dtype=np.float64),
    )
    group = _atom_groups(h, st) if c.ndim == 2 else None
    fd = _finance_of(h, r.size, finance)
    kern = _kernel(h, st, arrays[1:], fd, None)
    fs = _for_sale_of(h, c, finance, for_sale)
    rent_groups = _rent_groups(h, rent_mult, r)
    if fs is None:
        units, parcels = _exact(arrays[0], present.size, c, rent_groups, group, kern)
    else:  # V21 WP2: the for-sale atoms read the fixed stack
        kern_fs = _kernel(
            h, st, arrays[1:], fd._replace(k=np.full(r.size, fs[1])), None
        )
        units, parcels = _exact_sale(
            arrays[0], present.size, (c, group, kern),
            (fs[0], _atom_groups(h, st), kern_fs), rent_groups,
            np.asarray(h.atom_valuation) == 1,
        )  # fmt: skip
    if path is not None:
        row_of = np.where(cand, np.searchsorted(present, path_pair), 0)
        ru, rp = rdev_sums(
            path, row_of, present.size, c, rent_mult, r_dev_u, fd, for_sale=fs
        )
        units += ru
        parcels += rp
    return keys.astype(np.int64), units, parcels


def _feasible_sums(
    st: Array,
    s: int,
    bc: Array,
    br: Array,
    wu: Array,
    wp: Array,
    c: Array,
    r: Array,
    h: Histograms | None = None,
    ties: Ties | None = None,
    index: Array | None = None,
) -> tuple[Array, Array]:
    """Return feasible units and parcels per group st (sorted, 0..s-1) and draw;
    with ties and h (feasible_units), near ties are collected as V04 ARCH-5 says.
    index, when these atoms are a subset of h's (one cost group), maps each to its
    position in h, so near ties name the right atom."""
    n = c.size
    units = np.zeros((s, n))
    parcels = np.zeros((s, n))
    if st.size == 0 or n == 0:
        return units, parcels.astype(np.int64)
    sign = rule_sign(bc)
    low, high, bound = _extremes(bc, br, sign, c, r)
    margin = _SETTLE_MARGIN * bound
    always, never = low > margin, high < -margin
    near = None if ties is None or h is None else _Near(h, ties, bound, index)
    if near is not None:
        near.settle(low, high)
        # A settled atom closer to the line than the window at a corner: its draws
        # are checked one by one (rare); the farther ones cannot be near at any draw.
        w = near.ties.window * bound
        close = np.flatnonzero((always & (low <= w)) | (never & (high >= -w)))
        near.draws(close, bc, br, c, r)
    units += np.bincount(st[always], weights=wu[always], minlength=s)[:, None]
    parcels += np.bincount(st[always], weights=wp[always], minlength=s)[:, None]
    open_ = np.flatnonzero(~(always | never))
    if open_.size == 0:
        if near is not None:
            near.done()
        return units, np.rint(parcels).astype(np.int64)
    # The draws in tiles of nearby (cost, rent): within a tile's smaller box most open
    # atoms settle too, so far fewer are evaluated draw by draw.
    order = _tile_order(c, r)
    cs, rs = c[order], r[order]
    tile_units = np.zeros((s, n))
    tile_parcels = np.zeros((s, n))
    for lo, hi in _tiles(n):
        tl, th, tb = _extremes(bc[open_], br[open_], sign[open_], cs[lo:hi], rs[lo:hi])
        a, nv = tl > _SETTLE_MARGIN * tb, th < -_SETTLE_MARGIN * tb
        some = open_[a]
        tile_units[:, lo:hi] += np.bincount(st[some], wu[some], minlength=s)[:, None]
        tile_parcels[:, lo:hi] += np.bincount(st[some], wp[some], minlength=s)[:, None]
        rest = open_[~(a | nv)]
        if near is not None:
            w = near.ties.window * bound[open_]
            close = open_[(a & (tl <= w)) | (nv & (th >= -w))]
            near.draws(close, bc, br, cs[lo:hi], rs[lo:hi])
        if rest.size:
            _accumulate(
                tile_units[:, lo:hi],
                tile_parcels[:, lo:hi],
                rest,
                (st, bc, br, sign, wu, wp),
                cs[lo:hi],
                rs[lo:hi],
                None if near is None else near.best,
                None if near is None else near.inv,
            )
    units[:, order] += tile_units
    parcels[:, order] += tile_parcels
    if near is not None:
        near.done()
    return units, np.rint(parcels).astype(np.int64)


class _Near:
    """Near-tie bookkeeping of one feasible_units call (ARCH-5): per atom the smallest
    |g| over the draws relative to M over the whole draw box (verdict step), and the
    corner margins against the settle threshold (settle step)."""

    def __init__(
        self, h: Histograms, ties: Ties, bound: Array, index: Array | None = None
    ) -> None:
        self.h = h
        self.index = index
        self.ties = ties
        self.inv = 1.0 / bound
        self.best = np.full(bound.size, np.inf)

    def ids(self, atoms: Array) -> tuple[list[str], list[str], list[str]]:
        if self.index is not None:
            atoms = self.index[atoms]
        st = np.asarray(self.h.atom_stratum, dtype=np.int64)
        first = np.searchsorted(st, st[atoms])
        names, scen, county = [], [], []
        for i, f in zip(atoms.tolist(), first.tolist(), strict=True):
            t = self.h.strata[int(st[i])]
            names.append(
                f"{t.county_fips}/{t.scenario}/{t.side}/{t.option}/{t.use_class}"
                f"#{i - f}"
            )
            scen.append(t.scenario)
            county.append(t.county_fips)
        return names, scen, county

    def settle(self, low: Array, high: Array) -> None:
        z = _SETTLE_MARGIN
        m = np.minimum(np.abs(low * self.inv - z), np.abs(high * self.inv + z))
        hit = np.flatnonzero(m <= self.ties.window)
        if hit.size:
            self.ties.add("settle", *self._with(hit, m[hit]))

    def _with(self, hit: Array, m: Array) -> tuple[Any, ...]:
        names, scen, county = self.ids(hit)
        return names, m, scen, county

    def draws(self, atoms: Array, bc: Array, br: Array, c: Array, r: Array) -> None:
        """Lower best by the smallest |g| x inv of these atoms over these draws."""
        if not atoms.size:
            return
        cm1 = (c - 1.0)[:, None]
        for lo in range(0, atoms.size, _ATOM_CHUNK):
            a = atoms[lo : lo + _ATOM_CHUNK]
            g = (r[:, None] * (bc[a] - 1.0) - cm1) - (bc[a] - c[:, None]) * br[a]
            self.best[a] = np.minimum(self.best[a], np.abs(g).min(axis=0) * self.inv[a])

    def fin_draws(
        self, atoms: Array, parts: tuple[Array, ...], tau: float, c: Array,
        r: "_RQ", f: FinanceDraws,
    ) -> None:  # fmt: skip
        """Lower best by the smallest |financed_g| x inv of these atoms (V14b)."""
        fin, alpha, cap = parts[0], parts[1], parts[2]
        for lo in range(0, atoms.size, _ATOM_CHUNK):
            a = atoms[lo : lo + _ATOM_CHUNK]
            g = _fin_g(fin[a], alpha[a], cap[a], tau, c, r, f)
            self.best[a] = np.minimum(self.best[a], np.abs(g).min(axis=0) * self.inv[a])

    def done(self) -> None:
        hit = np.flatnonzero(self.best <= self.ties.window)
        if hit.size:
            self.ties.add("verdict", *self._with(hit, self.best[hit]))


def _tiles(n: int) -> list[tuple[int, int]]:
    """Return the (start, stop) of each tile of the _tile_order draws."""
    k = _tile_grid(n)
    out: list[tuple[int, int]] = []
    for part in np.array_split(np.arange(n), k):
        for tile in np.array_split(part, k):
            if tile.size:
                out.append((int(tile[0]), int(tile[-1]) + 1))
    return out


def _tile_grid(n: int) -> int:
    """Return the tiles per axis: about _TILE_DRAWS draws per tile, at least one."""
    return max(1, round(float(np.sqrt(n / _TILE_DRAWS))))


def _tile_order(c: Array, r: Array) -> Array:
    """Return the draws ordered by cost slice, then by rent within each slice, so
    each tile of _tiles is a run of draws close in both multipliers."""
    k = _tile_grid(c.size)
    by_cost = np.argsort(c, kind="stable")
    parts = [
        part[np.argsort(r[part], kind="stable")] for part in np.array_split(by_cost, k)
    ]
    return np.concatenate(parts)


def _accumulate(
    units: Array,
    parcels: Array,
    atoms: Array,
    arrays: tuple[Array, Array, Array, Array, Array, Array],
    c: Array,
    r: Array,
    best: Array | None = None,
    inv: Array | None = None,
) -> None:
    """Add the feasible units and parcels of these atoms per stratum and draw.

    g is computed in the order feasible_rule computes it, so each verdict is the
    one brute_force_feasible gives that parcel. Chunks bound the memory to a few
    (draws x _ATOM_CHUNK) float arrays. best and inv, when given, track each atom's
    smallest |g| x inv over these draws (near ties, see _Near).
    """
    st, bc, br, sign, wu, wp = arrays
    n = c.size
    cm1 = (c - 1.0)[:, None]
    cc = c[:, None]
    rr = r[:, None]
    width = min(_ATOM_CHUNK, atoms.size)
    g = np.empty((n, width))
    t = np.empty((n, width))
    ok = np.empty((n, width), dtype=bool)
    for lo in range(0, atoms.size, _ATOM_CHUNK):
        a = atoms[lo : lo + _ATOM_CHUNK]
        m = a.size
        gv, tv, okv = g[:, :m], t[:, :m], ok[:, :m]
        np.multiply(rr, bc[a] - 1.0, out=gv)
        np.subtract(gv, cm1, out=gv)
        np.subtract(bc[a], cc, out=tv)
        np.multiply(tv, br[a], out=tv)
        np.subtract(gv, tv, out=gv)
        np.multiply(gv, sign[a], out=gv)
        if best is not None and inv is not None:  # near ties: smallest |g| / M
            best[a] = np.minimum(best[a], np.abs(gv).min(axis=0) * inv[a])
        np.greater_equal(gv, 0.0, out=okv)
        strata = st[a]
        first = np.flatnonzero(np.r_[True, strata[1:] != strata[:-1]])
        rows = strata[first]
        weights = np.zeros((m, 2 * rows.size))
        block = np.repeat(np.arange(rows.size), np.diff(np.r_[first, m]))
        weights[np.arange(m), 2 * block] = wu[a]
        weights[np.arange(m), 2 * block + 1] = wp[a]
        sums = np.matmul(okv, weights, dtype=np.float64)
        units[rows] += sums[:, 0::2].T
        parcels[rows] += sums[:, 1::2].T


# A pass's (value multiplier, cap factor q) per draw (V14b WP2).
_RQ = tuple[Array, Array]


def _wind(f: FinanceDraws) -> Array:
    """Return f's wind multiplier per draw (ones when f has none)."""
    return np.ones(f.k.size) if f.wind is None else np.asarray(f.wind, np.float64)


def _fin_g(
    fin: Array, alpha: Array, cap: Array, tau: float, c: Array, rq: _RQ,
    f: FinanceDraws,
) -> Array:  # fmt: skip
    """Return financed_g of m atoms at n draws, shape (n, m)."""
    r, q = rq
    return financed_g(
        fin[None, :, :], alpha[None, :], cap[None, :], tau,
        c[:, None], r[:, None], f.k[:, None], f.rate[:, None], f.ltc[:, None],
        q[:, None], _wind(f)[:, None],
    )  # fmt: skip


def fin_box_of(c: Array, r: Array, q: Array, f: FinanceDraws) -> FinBox:
    """Return the FinBox (each product's lowest and highest) of a set of draws."""
    cl = c * f.ltc
    qw = q * _wind(f)

    def ends(x: Array) -> tuple[float, float]:
        return float(x.min()), float(x.max())

    return FinBox(
        ends(r), ends(c * f.k), ends(f.k), ends(cl * f.rate), ends(f.ltc * f.rate),
        ends(cl), ends(f.ltc), ends(r * f.rate),
        ends(q), ends(qw), ends(q * f.rate), ends(qw * f.rate),
    )  # fmt: skip


def _fin_box(
    fin: Array, alpha: Array, cap: Array, tau: float, c: Array, rq: _RQ,
    f: FinanceDraws,
) -> tuple[Array, Array, Array]:  # fmt: skip
    """Return per atom the lowest and highest financed_g over the box spanned by the
    draws, and the bound M of its terms (V14b, D-1.2; histograms.fin_bounds).
    Refuses cap x phi >= 1 at the highest drawn rate (phi = alpha rate + tau): the
    bounds' fixed-sign coefficients need 1 - cap x phi > 0 (gate round 1)."""
    if f.rate.size:
        check_cap_phi(cap, alpha, float(np.max(f.rate)), tau)
    box = fin_box_of(c, rq[0], rq[1], f)
    o = fin[:, 2]
    ins = fin.shape[1] > 4
    i_w = fin[:, 5] if fin.shape[1] > 5 else np.zeros(fin.shape[0])
    return fin_bounds(
        fin[:, 0], fin[:, 1], o, o, fin[:, 3], alpha, cap, tau, box,
        fin[:, 4] if ins else None, i_w if ins else None,
    )  # fmt: skip


def _fin_sums(
    st: Array,
    s: int,
    parts: tuple[Array, Array, Array, Array, Array],
    tau: float,
    c: Array,
    rq: _RQ,
    f: FinanceDraws,
    h: Histograms | None = None,
    ties: Ties | None = None,
    index: Array | None = None,
) -> tuple[Array, Array]:
    """Return feasible units and parcels per group st and draw of financed atoms
    (V14b): settled atoms (box of _fin_box over every draw, then over tiles of
    nearby draws) add once per draw; the rest are read draw by draw by financed_g,
    so every verdict is the one brute force gives. parts: fin, alpha, cap, units,
    parcels per atom; index as _feasible_sums."""
    fin, alpha, cap, wu, wp = parts
    n = c.size
    units = np.zeros((s, n))
    parcels = np.zeros((s, n))
    if st.size == 0 or n == 0:
        return units, parcels.astype(np.int64)
    r, q = rq
    low, high, bound = _fin_box(fin, alpha, cap, tau, c, rq, f)
    margin = _SETTLE_MARGIN * bound
    always, never = low > margin, high < -margin
    near = None if ties is None or h is None else _Near(h, ties, bound, index)
    if near is not None:
        near.settle(low, high)
        w = near.ties.window * bound
        close = np.flatnonzero((always & (low <= w)) | (never & (high >= -w)))
        near.fin_draws(close, parts, tau, c, rq, f)
    units += np.bincount(st[always], weights=wu[always], minlength=s)[:, None]
    parcels += np.bincount(st[always], weights=wp[always], minlength=s)[:, None]
    open_ = np.flatnonzero(~(always | never))
    if open_.size == 0:
        if near is not None:
            near.done()
        return units, np.rint(parcels).astype(np.int64)
    # Tiles of draws close in effective cost (cost x (k + phi ltc)) and rent.
    phi = float(np.mean(alpha[open_])) * f.rate + tau
    order = _tile_order(c * (f.k + phi * f.ltc), r)
    cs, rs, qs = c[order], r[order], q[order]
    fs = FinanceDraws(f.k[order], f.rate[order], f.ltc[order], _wind(f)[order])
    tile_units = np.zeros((s, n))
    tile_parcels = np.zeros((s, n))
    sub = (fin[open_], alpha[open_], cap[open_])
    for lo, hi in _tiles(n):
        ft = FinanceDraws(fs.k[lo:hi], fs.rate[lo:hi], fs.ltc[lo:hi], _wind(fs)[lo:hi])
        rqt = (rs[lo:hi], qs[lo:hi])
        tl, th, tb = _fin_box(*sub, tau, cs[lo:hi], rqt, ft)
        a, nv = tl > _SETTLE_MARGIN * tb, th < -_SETTLE_MARGIN * tb
        some = open_[a]
        tile_units[:, lo:hi] += np.bincount(st[some], wu[some], minlength=s)[:, None]
        tile_parcels[:, lo:hi] += np.bincount(st[some], wp[some], minlength=s)[:, None]
        rest = open_[~(a | nv)]
        if near is not None:
            w = near.ties.window * bound[open_]
            close = open_[(a & (tl <= w)) | (nv & (th >= -w))]
            near.fin_draws(close, parts, tau, cs[lo:hi], rqt, ft)
        if rest.size:
            _fin_accumulate(
                tile_units[:, lo:hi], tile_parcels[:, lo:hi], rest, st, parts, tau,
                cs[lo:hi], rqt, ft,
                None if near is None else near.best,
                None if near is None else near.inv,
            )  # fmt: skip
    units[:, order] += tile_units
    parcels[:, order] += tile_parcels
    if near is not None:
        near.done()
    return units, np.rint(parcels).astype(np.int64)


def _fin_accumulate(
    units: Array, parcels: Array, atoms: Array, st: Array,
    parts: tuple[Array, Array, Array, Array, Array], tau: float,
    c: Array, rq: _RQ, f: FinanceDraws,
    best: Array | None = None, inv: Array | None = None,
) -> None:  # fmt: skip
    """Add the feasible units and parcels of these financed atoms per stratum and
    draw (financed_g >= 0, the brute-force expression), in chunks of _ATOM_CHUNK."""
    fin, alpha, cap, wu, wp = parts
    for lo in range(0, atoms.size, _ATOM_CHUNK):
        a = atoms[lo : lo + _ATOM_CHUNK]
        m = a.size
        g = _fin_g(fin[a], alpha[a], cap[a], tau, c, rq, f)
        if best is not None and inv is not None:
            best[a] = np.minimum(best[a], np.abs(g).min(axis=0) * inv[a])
        okv = g >= 0.0
        strata = st[a]
        first = np.flatnonzero(np.r_[True, strata[1:] != strata[:-1]])
        rows = strata[first]
        weights = np.zeros((m, 2 * rows.size))
        block = np.repeat(np.arange(rows.size), np.diff(np.r_[first, m]))
        weights[np.arange(m), 2 * block] = wu[a]
        weights[np.arange(m), 2 * block + 1] = wp[a]
        sums = np.matmul(okv, weights, dtype=np.float64)
        units[rows] += sums[:, 0::2].T
        parcels[rows] += sums[:, 1::2].T


def brute_force_financed(
    fin: Array, alpha: Array, cap: Array, tau: float, cost_mult: float,
    rent_mult: float, k: float, rate: float, ltc: float, q: Any = 1.0,
    wind: float = 1.0,
) -> Array:  # fmt: skip
    """Return per parcel whether it is feasible at one financed draw (V14b): the test
    oracle of feasible_units on financed atoms (histograms.financed_g >= 0). q is
    each parcel's cap factor and wind the drawn wind multiplier (V14b WP2)."""
    g = financed_g(np.asarray(fin, np.float64), np.asarray(alpha), np.asarray(cap),
                   tau, cost_mult, rent_mult, k, rate, ltc, q, wind)  # fmt: skip
    return np.asarray(g >= 0.0)


def _settings(s: AssumptionSet) -> tuple[list[float], bool]:
    """Return (take_up_ramp, demand_ceiling_enabled) of the set."""
    values = {a.key: a.value for a in s.assumptions}
    missing = [k for k in ("take_up_ramp", "demand_ceiling_enabled") if k not in values]
    if missing:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks take-up keys: "
            f"{', '.join(missing)}"
        )
    ramp, enabled = values["take_up_ramp"], values["demand_ceiling_enabled"]
    if not isinstance(ramp, list) or not all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in ramp
    ):
        raise ValueError(f"take_up_ramp must list numbers: {ramp!r}")
    if not isinstance(enabled, bool):
        raise ValueError(f"demand_ceiling_enabled must be true or false: {enabled!r}")
    return [float(v) for v in ramp], enabled


def simulate(
    h: Histograms,
    frame: DrawFrame,
    s: AssumptionSet,
    ceilings: dict[str, float],
    horizon: int,
    ties: Ties | None = None,
) -> Simulated:
    """Return permits, completions and stock per group and draw over horizon years.

    ties (b2p.numprint.Ties) collects the near ties of feasible_units (V04 ARCH-5).

    Per group and draw, effective units are the sum over options of feasible units x
    the take-up rate of the option's group (frame.take_up); permits follow take_up
    (effective units, take_up_ramp, expected veto and, when demand_ceiling_enabled is
    true, the county's ceiling in ceilings, keyed by county FIPS, on that sum). Each
    option's share of effective units takes the same share of permits and completes
    after that option's lag. Raise ValueError when the ceiling is on and a county has
    none, or when frame.take_up is not one rate per draw and option group.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError(f"horizon must be a whole number of at least 1: {horizon!r}")
    ramp, enabled = _settings(s)
    units, parcels = feasible_units(
        h, frame.cost_mult, frame.rent_split(), ties, frame.r_dev_u, frame.finance(),
        for_sale=frame_for_sale(frame),
    )  # fmt: skip
    n = units.shape[1]
    groups = sorted({Group(t.county_fips, t.scenario, t.side) for t in h.strata})
    where = {g: i for i, g in enumerate(groups)}
    unknown = sorted({t.option for t in h.strata} - set(OPTIONS))
    if unknown:
        raise ValueError(f"no completion lag for option {', '.join(unknown)}")
    if enabled:
        lacking = sorted({g.county_fips for g in groups} - set(ceilings))
        if lacking:
            raise ValueError(
                "demand_ceiling_enabled is true but these counties have no "
                f"ceiling_units_per_year: {', '.join(lacking)}"
            )
    g_of = np.array(
        [where[Group(t.county_fips, t.scenario, t.side)] for t in h.strata],
        dtype=np.int64,
    )
    o_of = np.array([OPTIONS.index(t.option) for t in h.strata], dtype=np.int64)
    g_n, o_n = len(groups), len(OPTIONS)
    by_option = np.zeros((g_n, o_n, n))
    np.add.at(by_option, (g_of, o_of), units)
    feasible_parcels = np.zeros((g_n, n), dtype=np.int64)
    np.add.at(feasible_parcels, g_of, parcels)
    total = by_option.sum(axis=1)
    rates = np.asarray(frame.take_up, dtype=np.float64)
    if rates.shape != (n, len(TAKE_UP_GROUPS)):
        raise ValueError(
            f"take_up has shape {rates.shape}; need ({n}, {len(TAKE_UP_GROUPS)}), "
            "one rate per draw and option group"
        )
    if not np.isfinite(rates).all():
        raise ValueError("take_up needs finite rate; got a NaN or infinity")
    # (options, draws): each option's rate is its group's column.
    option_rates = rates.T[[take_up_group(o) for o in OPTIONS]]
    effective_by_option = by_option * option_rates[None, :, :]
    effective = effective_by_option.sum(axis=1)

    one = np.ones(n)
    permits = np.zeros((g_n, n, horizon))
    for i, group in enumerate(groups):
        ceiling = float(ceilings[group.county_fips]) if enabled else None
        permits[i] = take_up(effective[i], one, ramp, frame.veto, ceiling, horizon)
    share = np.zeros_like(by_option)
    np.divide(
        effective_by_option,
        effective[:, None, :],
        out=share,
        where=effective[:, None, :] > 0.0,
    )
    completions = np.zeros_like(permits)
    for o, option in enumerate(OPTIONS):
        if not share[:, o].any():
            continue
        part = (permits * share[:, o, :, None]).reshape(g_n * n, horizon)
        completions += lag(part, lag_months(s, option)).reshape(g_n, n, horizon)
    return Simulated(
        groups=groups,
        permits=permits,
        completions=completions,
        stock=np.cumsum(completions, axis=2),
        feasible_units=total,
        feasible_parcels=feasible_parcels,
    )


def p_profit(
    bc: Array,
    br: Array,
    frame: DrawFrame,
    options: Any = None,
    millage: Any = None,
    for_sale: Any = None,
    fin: Any = None,
    terms: Any = None,
) -> Array:
    """Return per parcel the share of draws in which it is feasible.

    For a selected county's parcels (the parcel inspector); the draw loop never calls
    it. A parcel with a NaN multiplier gets NaN. Loops over draws, vector work over
    parcels. options (V13) names each row's option, so it is read at its hard-cost
    group's cost multiplier; it is needed when the groups' multipliers differ.
    millage (V13 D-1.36) is each row's total_millage (mills): the rent is read at
    premium x cap_factor(cap0, cap, millage), as feasible_units reads the atoms.
    None is millage 0 for every row: a run written before V13 WP3 has no millage in
    its files, and its simulation read cap0 / cap (the millage 0 factor) too.
    for_sale (V14a, D-1.44), when given, is True per row valued for sale: that row
    reads value multiplier 1 at every draw, as its atoms do.
    fin (V14b), rows of value, hard, total - hard and floor (USD), with terms (the
    run's histograms.FinanceTerms) reads each row by financed_g at the frame's
    finance draws (its deterministic terms when the frame has none), as financed
    atoms are read; options is then needed for each row's alpha and cap.
    """
    b_c = np.asarray(bc, dtype=np.float64)
    b_r = np.asarray(br, dtype=np.float64)
    if b_c.shape != b_r.shape:
        raise ValueError(f"bc and br differ in shape: {b_c.shape}, {b_r.shape}")
    split = frame.rent_split()
    c, r = _draws(frame.cost_mult, _flat(split))
    if r.size == 0:
        raise ValueError("p_profit needs at least one draw")
    m = np.zeros(b_c.shape) if millage is None else np.asarray(millage, np.float64)
    if m.shape != b_c.shape:
        raise ValueError(f"millage has shape {m.shape}; need {b_c.shape}")
    if c.ndim == 2:
        if options is None or len(options) != b_c.size:
            raise ValueError("p_profit needs one option per row: cost groups differ")
        cols = np.array([cost_group_index(str(o)) for o in options], dtype=np.int64)
        per_row = c[:, cols].reshape(r.size, *b_c.shape)
    sale = (
        np.zeros(b_c.shape, dtype=bool)
        if for_sale is None
        else np.asarray(for_sale, dtype=bool).reshape(b_c.shape)
    )
    fx = fa = fc = None
    fd: FinanceDraws | None = None
    if fin is not None and terms is not None:  # V14b: financed rows
        if options is None or len(options) != b_c.size:
            raise ValueError("p_profit needs one option per row to read financing")
        fx = np.asarray(fin, dtype=np.float64)
        fx = fx.reshape(*b_c.shape, fx.shape[-1])
        fa = np.array([terms.alpha[str(o)] for o in options]).reshape(b_c.shape)
        fc = np.array([terms.cap[str(o)] for o in options]).reshape(b_c.shape)
        fd = frame.finance()
        if fd is None:
            n_ = r.size
            fd = FinanceDraws(np.full(n_, terms.k0), np.full(n_, terms.rate0),
                              np.full(n_, terms.ltc0),
                              np.full(n_, terms.w0))  # fmt: skip
    # V21 WP2 (lead decision "For-sale stack in simulation"): for-sale rows read the
    # frame's fixed cost stack and margin
    fs = frame_for_sale(frame)
    fs_rows = None
    if fs is not None and sale.any():
        if options is None or len(options) != b_c.size:
            raise ValueError(
                "p_profit needs one option per row to read the for-sale stack"
            )
        cols_fs = np.array([cost_group_index(str(o)) for o in options], dtype=np.int64)
        fs_rows = np.asarray(fs[0])[:, cols_fs].reshape(r.size, *b_c.shape)
    count = np.zeros(b_c.shape)
    for d, rent in enumerate(r):
        cost = per_row[d] if c.ndim == 2 else float(c[d])
        if fs_rows is not None:
            cost = np.where(sale, fs_rows[d], cost)
        if isinstance(split, RentSplit):  # the same expression RentSplit.at computes
            qd = cap_factor(split.cap0, split.cap[d], m)
            at = split.premium[d] * qd
        else:
            qd = np.ones(b_c.shape)
            at = np.full(b_c.shape, float(rent))
        rent_d = np.where(sale, 1.0, at)
        q_d = np.where(sale, 1.0, qd)
        if fx is None:
            count += feasible_rule(b_c, b_r, cost, rent_d)
        else:
            assert fd is not None  # noqa: S101 (set with fx)
            k_, rate, ltc = fd.k[d], fd.rate[d], fd.ltc[d]
            if fs is not None and fs_rows is not None:
                k_ = np.where(sale, fs[1], k_)
            wd = terms.w0 if fd.wind is None else fd.wind[d]
            g = financed_g(fx, fa, fc, terms.tau, cost, rent_d, k_, rate, ltc, q_d, wd)
            count += g >= 0
    share = count / r.size
    share[~(np.isfinite(b_c) & np.isfinite(b_r))] = np.nan
    return share
