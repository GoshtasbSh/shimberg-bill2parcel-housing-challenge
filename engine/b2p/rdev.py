"""This module holds D-1.43 developer-provided parking (r_dev per class) of benchmark 4.

It reads the per-class ranges from the rules file's assumption block, maps the one
comonotone uniform draw to every class, and re-prices the parking line exactly (the
same float operations as b2p.proforma) for the parcels whose parking depends on r_dev,
so the draws read those parcels per draw while every other parcel stays a cached atom.
Session V14a made it (D-1.43, D-1.2 box corner check, team lead rulings 2026-11-08).
Session V14b (D-1.17) re-prices with construction financing (b2p.proforma.financed)
and reads each draw's verdict by histograms.financed_g at the drawn finance; WP2
(D-1.18) takes the capitalised insurance off the value (never a cost) at the draw's
cap factor and wind multiplier.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p.options import COST_GROUPS, R_DEV_CLASSES, REGISTRY, spec
from b2p.proforma import CLIP_FLAGS, Financing, breakeven_ratio, financed
from b2p.rules import DeveloperParking, RulesFile

Array = npt.NDArray[Any]

# Numeric guards, not assumptions: the settle margin of simulate (relative to the
# size of g's terms); the least |residual - threshold| relative to its terms at which
# its sign is trusted; and the slack on the corner ratio of |residual - threshold|.
_SETTLE = 1e-12
_R0_FLOOR = 1e-9
_RATIO_SLACK = 1e-6
_NONE_FLAG = CLIP_FLAGS.index("none")
# Elements per evaluation chunk (draws x options x parcels); a memory bound only.
_CHUNK = 1 << 22


@dataclass(frozen=True)
class RDev:
    """The r_dev ranges in R_DEV_CLASSES order and the deterministic quantile q0.
    r = low + u x (high - low) for every class with the same u (comonotone)."""

    low: tuple[float, ...]
    high: tuple[float, ...]
    q0: float

    @classmethod
    def from_block(cls, block: DeveloperParking) -> "RDev":
        return cls(
            low=tuple(float(block.classes[c].low) for c in R_DEV_CLASSES),
            high=tuple(float(block.classes[c].high) for c in R_DEV_CLASSES),
            q0=float(block.deterministic_quantile),
        )

    @property
    def active(self) -> bool:
        """False when every class's range is 0 (r_dev = 0: the old behaviour)."""
        return any(h > 0.0 for h in self.high)

    def at(self, u: Any) -> Array:
        """Return r per draw and class, shape (n, classes), from uniforms u (n,)."""
        lo = np.asarray(self.low, dtype=np.float64)
        hi = np.asarray(self.high, dtype=np.float64)
        uu = np.asarray(u, dtype=np.float64).reshape(-1, 1)
        return np.asarray(lo + uu * (hi - lo), dtype=np.float64)

    def det(self) -> dict[str, float]:
        """Return the deterministic r per class (u = q0)."""
        row = self.at(np.array([self.q0]))[0]
        return {c: float(row[j]) for j, c in enumerate(R_DEV_CLASSES)}

    def option_values(self) -> dict[str, float]:
        """Return the deterministic r of every registry option (its class's)."""
        det = self.det()
        return {o.name: det[o.r_dev_class] for o in REGISTRY}


def of_rules(rf: RulesFile | None) -> RDev | None:
    """Return the scenario's r_dev, or None without a block or with every range 0."""
    if rf is None or rf.assumptions is None:
        return None
    r = RDev.from_block(rf.assumptions.developer_parking)
    return r if r.active else None


@dataclass(frozen=True, eq=False)
class RDevPath:
    """The parcels of a Histograms whose parking depends on r_dev, with every term
    needed to re-price each option exactly per draw (V14a). Arrays (K, P) are per
    option (RUN_OPTIONS order) and parcel; stratum is -1 where the option is not a
    candidate (not allowed or no units). These parcels are not atoms.

    side is True on a bill row; parcel the row in its file (tests); in_bins whether
    the default choice is a histogram point (computed, finite multipliers).
    """

    side: Array
    parcel: Array
    in_bins: Array
    stratum: Array
    cell: Array
    millage: Array
    allowed: Array
    units: Array
    computed: Array
    value: Array
    hard: Array
    fees: Array
    review: Array
    # V14b WP2 (D-1.18): capitalised flood and wind (multiplier 1) insurance per
    # option and parcel; value is net of ins_flood + fin_w0 x ins_wind.
    ins_flood: Array
    ins_wind: Array
    floor: Array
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
    max_surplus: bool
    # V14a (D-1.44): True where the option's value is for-sale on that parcel; its
    # value multiplier is then 1 at every draw (no rent premium, cap or millage).
    for_sale: Array | None = None
    # V14b (D-1.17): per option alpha and loan-to-value cap, the loan taxes per
    # dollar and the deterministic rate and loan-to-cost (None: no financing).
    fin_alpha: Array | None = None
    fin_cap: Array | None = None
    fin_tau: float = 0.0
    fin_rate0: float = 0.0
    fin_ltc0: float = 0.0
    fin_w0: float = 1.0

    @property
    def financed(self) -> bool:
        return self.fin_alpha is not None and self.fin_cap is not None

    def sale_mask(self) -> Array:
        """Return for_sale as a (K, P) bool array (all False when None)."""
        if self.for_sale is None:
            return np.zeros(self.units.shape, dtype=bool)
        return np.asarray(self.for_sale, dtype=bool)

    @property
    def parcels(self) -> int:
        return int(self.cell.size)

    @property
    def computed_parcels(self) -> int:
        return int(np.count_nonzero(self.in_bins))

    def with_rows(self, stratum: Array, cell: Array) -> "RDevPath":
        """Return a copy with remapped stratum and cell indexes."""
        return replace(self, stratum=stratum, cell=cell)


_PER_PARCEL = ("side", "parcel", "in_bins", "cell", "millage")
_PER_OPTION = (
    "stratum",
    "allowed",
    "units",
    "computed",
    "value",
    "hard",
    "fees",
    "review",
    "ins_flood",
    "ins_wind",
    "floor",
    "base",
)
_SCALARS = (
    "k", "lo", "hi", "q0", "max_surplus", "fin_tau", "fin_rate0", "fin_ltc0",
    "fin_w0",
)  # fmt: skip
_VECTORS = ("cls", "cps", "group", "low", "high", "fin_alpha", "fin_cap")


def concat(paths: list[RDevPath]) -> RDevPath | None:
    """Return the paths as one (parcels appended); their constants must agree."""
    paths = [p for p in paths if p is not None]
    if not paths:
        return None
    first = paths[0]
    for p in paths[1:]:
        for name in _SCALARS:
            if getattr(p, name) != getattr(first, name):
                raise ValueError(f"r_dev paths differ in {name}")
        for name in _VECTORS:
            if not np.array_equal(getattr(p, name), getattr(first, name)):
                raise ValueError(f"r_dev paths differ in {name}")
    kw: dict[str, Any] = {n: getattr(first, n) for n in (*_SCALARS, *_VECTORS)}
    for name in _PER_PARCEL:
        kw[name] = np.concatenate([getattr(p, name) for p in paths])
    for name in _PER_OPTION:
        kw[name] = np.concatenate([getattr(p, name) for p in paths], axis=1)
    if any(p.for_sale is not None for p in paths):
        kw["for_sale"] = np.concatenate([p.sale_mask() for p in paths], axis=1)
    return RDevPath(**kw)


class _Priced(NamedTuple):
    residual: Array
    total: Array
    bc: Array
    flag_c: Array
    br: Array
    flag_r: Array
    other: Any = None


class _Total(NamedTuple):
    """The total cost alone of a re-priced line (V30 perf): what _add reads of a
    financed path's fixed option, so the fixed loop skips the residual and ratios."""

    total: Array


# The terms _other_total reads (V30 perf), gathered alone for a _Total.
_TOTAL_TERMS = ("computed", "units", "base", "fees", "review", "hard")


def _other_total(t: dict[str, Array], r: Array) -> tuple[Array, Array]:
    """The other cost (fees + parking + review) and total cost of the parking line
    at r spaces per unit, b2p.proforma's operations element for element; _price and
    the financed fixed loop both read it, so their totals are the same bits."""
    u = np.where(t["computed"], t["units"], 0.0).astype(np.float64)
    per_unit = np.maximum(t["base"], r)
    spaces = u * np.maximum(per_unit, 0.0)
    parking = spaces * t["cps"]
    other = t["fees"] + parking + t["review"]
    return other, t["hard"] + other


def _price(t: dict[str, Array], r: Array, k: float, lo: float, hi: float) -> _Priced:
    """Re-price the parking line at r spaces per unit with b2p.proforma's operations,
    element for element, so the numbers equal the pipeline's at that r bit for bit.
    t holds the terms (any shape r broadcasts with); with "alpha" and "cap" (V14b)
    it re-prices the financed residual through b2p.proforma.financed."""
    ok = t["computed"]
    other, total = _other_total(t, r)
    value, floor, hard = t["value"], t["floor"], t["hard"]
    cut = t["ins_flood"] + t["w0"] * t["ins_wind"]  # V14b WP2 (D-1.18)
    with_cut = bool(np.any(cut))
    if "alpha" in t:  # V14b: the pipeline's financed lines, element for element
        fin = Financing(t["ltc"], t["cap"], t["alpha"], t["rate"], t["tau"])
        money = financed(value, hard, other, floor, k, fin)
        residual, num_c, num_r = money.residual, money.num_cost, money.num_rent
    else:
        residual = value - total * k
        num_c = (value - floor) / k - other
        num_r = floor + total * k
    shape = np.broadcast_shapes(num_c.shape, num_r.shape)
    okb = np.broadcast_to(ok, shape)
    bc, fc = breakeven_ratio(
        np.broadcast_to(num_c, shape),
        np.broadcast_to(hard, shape),
        np.inf,
        okb,
        lo,
        hi,
    )
    if with_cut:  # the rent multiplier scales gross rent, as b2p.proforma
        num_r, gross = num_r + cut, value + cut
    else:
        gross = value
    shape = np.broadcast_shapes(shape, np.shape(num_r))
    br, fr = breakeven_ratio(
        np.broadcast_to(num_r, shape),
        np.broadcast_to(gross, shape),
        -np.inf,
        okb if okb.shape == shape else np.broadcast_to(ok, shape),
        lo,
        hi,
    )
    return _Priced(residual, total, bc, fc, br, fr, other)


def _terms(
    p: RDevPath, opt: Array, rows: Array, names: tuple[str, ...] | None = None
) -> dict[str, Array]:
    """Gather the terms of options opt at parcels rows (opt and rows broadcast);
    names, when given, limits the per-option fields gathered (V30 perf)."""
    out = {
        name: getattr(p, name)[opt, rows]
        for name in (_PER_OPTION if names is None else names)
        if name != "stratum"
    }
    out["cps"] = p.cps[opt]
    out["w0"] = np.float64(p.fin_w0)
    if p.financed:  # V14b
        assert p.fin_alpha is not None and p.fin_cap is not None  # noqa: S101
        out["alpha"] = p.fin_alpha[opt]
        out["cap"] = p.fin_cap[opt]
        out["rate"] = np.float64(p.fin_rate0)
        out["ltc"] = np.float64(p.fin_ltc0)
        out["tau"] = np.float64(p.fin_tau)
    return out


def price(p: RDevPath, rows: Array, r_cls: Array) -> tuple[Array, Array, Array]:
    """Return (residual, bc, br) of every option (K, len(rows)) at r per class r_cls;
    the test oracle of the bit-for-bit re-pricing."""
    rows = np.asarray(rows, dtype=np.int64)
    opt = np.arange(p.cls.size)[:, None]
    r = np.asarray(r_cls, dtype=np.float64)[p.cls][:, None]
    out = _price(_terms(p, opt, rows[None, :]), r, p.k, p.lo, p.hi)
    return out.residual, out.bc, out.br


def _r(p: RDevPath, opt: Array, u: Array) -> Array:
    """r of option opt at uniform u (broadcast), the RDev.at expression."""
    lo, hi = p.low[p.cls[opt]], p.high[p.cls[opt]]
    return np.asarray(lo + u * (hi - lo), dtype=np.float64)


class BoxStatus(NamedTuple):
    """The r_dev box verdict per path parcel over a draw box (D-1.2 corner check).

    settled: parcels whose option and feasibility are the same at every draw of the
    box and feasible (option settled_option); dropped: never feasible at any draw;
    evaluated: the rest, read draw by draw (with their option per draw when
    choice_varies, else option fixed_option)."""

    settled: Array
    settled_option: Array
    dropped: Array
    evaluated: Array
    fixed_option: Array
    choice_varies: Array


def _box(c: Array, groups: Array) -> tuple[Array, Array]:
    """Return the lowest and highest cost multiplier per row's cost group."""
    if c.ndim == 1:
        return np.full(groups.shape, c.min()), np.full(groups.shape, c.max())
    return c.min(axis=0)[groups], c.max(axis=0)[groups]


def _verdicts(
    pr: list[_Priced], floor: Array, value: Array, hard: Array,
    c_lo: Array, c_hi: Array, r_lo: Array, r_hi: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """Return (always, never) per element over the box spanned by the r corners pr
    (two pricings) and the cost and rent ranges, exact as the module text says:
    signed g = |R0| R / (value hard k) for unclipped multipliers, R0 = residual -
    threshold monotone in r, so the interior |g| is at least min|R0| / max|R0| times
    the least corner |g|."""
    shape = pr[0].bc.shape
    low = np.full(shape, np.inf)
    high = np.full(shape, -np.inf)
    a = [np.abs(x.residual - floor) for x in pr]
    scale = [
        np.abs(x.residual) + np.abs(x.total) + np.abs(floor) + np.abs(value) for x in pr
    ]
    unclipped = np.ones(shape, dtype=bool)
    sgn = [np.where(x.bc >= 1.0, 1.0, -1.0) for x in pr]
    for x, s, ai, si in zip(pr, sgn, a, scale, strict=True):
        unclipped &= (x.flag_c == _NONE_FLAG) & (x.flag_r == _NONE_FLAG)
        unclipped &= ai > _R0_FLOOR * si
        for cc in (c_lo, c_hi):
            for rr in (r_lo, r_hi):
                g = ((rr * (x.bc - 1.0) - (cc - 1.0)) - (x.bc - cc) * x.br) * s
                np.minimum(low, g, out=low)
                np.maximum(high, g, out=high)
    unclipped &= (sgn[0] == sgn[1]) & (value > 0.0) & (hard > 0.0)
    rent = np.maximum(np.abs(r_lo), np.abs(r_hi))
    cmax = np.maximum(np.abs(c_lo), np.abs(c_hi))
    bm1 = np.maximum(np.abs(pr[0].bc - 1.0), np.abs(pr[1].bc - 1.0))
    bcm = np.maximum(np.abs(pr[0].bc), np.abs(pr[1].bc))
    brm = np.maximum(np.abs(pr[0].br), np.abs(pr[1].br))
    bound = rent * bm1 + np.maximum(np.abs(c_lo - 1.0), np.abs(c_hi - 1.0))
    bound = bound + (bcm + cmax) * brm
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.minimum(a[0], a[1]) / np.maximum(a[0], a[1]) * (1.0 - _RATIO_SLACK)
    ratio = np.where(unclipped, ratio, 0.0)
    margin = _SETTLE * bound
    return (ratio * low > margin) & unclipped, (ratio * -high > margin) & unclipped


def _choices(p: RDevPath, rows: Array, u_points: Array) -> tuple[Array, Array]:
    """Return per point and parcel the chosen option (-1: none), and whether the
    winner leads every rival it could lose to by the settle margin."""
    from b2p.histograms import option_choice

    m, n = u_points.shape
    k = p.cls.size
    opt = np.arange(k)[None, :, None]
    t = _terms(p, opt, rows[None, None, :])
    pr = _price(t, _r(p, opt, u_points[:, None, :]), p.k, p.lo, p.hi)
    surplus = pr.residual - t["floor"]
    flat = np.moveaxis(surplus, 1, 0).reshape(k, m * n)

    def tile(a: Array) -> Array:
        return np.broadcast_to(a[:, None, :], (k, m, n)).reshape(k, m * n)

    allowed = p.allowed[:, rows]
    units = p.units[:, rows]
    computed = p.computed[:, rows]
    best = option_choice(
        tile(allowed), tile(units), tile(computed), flat, p.max_surplus
    )
    best = best.reshape(m, n)
    w = np.where(best >= 0, best, 0)

    def take(a: Array) -> Array:
        return np.take_along_axis(a, w[:, None, :], axis=1)[:, 0, :]

    s_w = take(surplus)
    sc = np.abs(pr.residual) + np.abs(pr.total) * p.k + np.abs(t["floor"])
    sc = np.abs(t["value"]) + sc
    sc_w = take(sc)
    cand = allowed & (units > 0) & computed
    rival = np.broadcast_to(cand[None], (m, k, n)).copy()
    np.put_along_axis(rival, w[:, None, :], False, axis=1)
    if not p.max_surplus:
        rival &= units[None] == np.take_along_axis(units, w[0][None], axis=0)[None]
    gap = s_w[:, None, :] - surplus
    need = _SETTLE * np.maximum(sc, sc_w[:, None, :])
    clear = np.where(rival, gap > need, True).all(axis=1).all(axis=0)
    return best, clear


def box_status(
    p: RDevPath, c: Array, rent: "Array | Any", u: Array, fd: Any = None,
    exact: Array | None = None,
) -> BoxStatus:  # fmt: skip
    """Return the BoxStatus of every path parcel over the box spanned by the draws
    (cost c (n,) or (n, groups), rent (n,) or a RentSplit, r_dev uniforms u (n,)).

    The option is checked at the two u corners and at every option's kink (where r
    meets its local minimum) between them: between those points every surplus is
    linear in u, so a winner leading by the margin at each point leads throughout.
    V14b: a financed path's always and never come from histograms.fin_bounds over
    the cost, rent, margin, rate and loan-to-cost box, with the other cost over its
    range at the two u corners (it never falls as u grows); fd is the FinanceDraws.
    """
    c = np.asarray(c, dtype=np.float64)
    u = np.asarray(u, dtype=np.float64)
    fd = _fd(p, u.size, fd)
    n_p = p.parcels
    rows = np.arange(n_p)
    k = p.cls.size
    u0, u1 = float(u.min()), float(u.max())
    kinks = np.full((k, n_p), u0)
    span = (p.high - p.low)[p.cls][:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        at = (p.base - p.low[p.cls][:, None]) / span
    inside = (span > 0) & (at > u0) & (at < u1)
    kinks[inside] = at[inside]
    points = np.vstack([np.full((1, n_p), u0), np.full((1, n_p), u1), kinks])
    best = np.empty((points.shape[0], n_p), dtype=np.int64)
    clear = np.empty(n_p, dtype=bool)
    step = max(1, _CHUNK // max(1, points.shape[0] * k))
    for lo in range(0, n_p, step):
        sl = slice(lo, lo + step)
        b, cl = _choices(p, rows[sl], points[:, sl])
        best[:, sl], clear[sl] = b, cl
    same = (best == best[:1]).all(axis=0) & clear
    # Per option: always and never over the 3-d box (both u corners).
    opt = np.arange(k)[:, None]
    t = _terms(p, opt, rows[None, :])
    corners = [
        _price(t, _r(p, opt, np.full((1, n_p), x)), p.k, p.lo, p.hi) for x in (u0, u1)
    ]
    c_lo, c_hi = _box(c, np.broadcast_to(p.group[:, None], (k, n_p)))
    r_lo, r_hi = _rent_box(rent, p.millage)
    sale = p.sale_mask()  # V14a: a for-sale option's value multiplier is 1
    r_lo2 = np.where(sale, 1.0, r_lo[None])
    r_hi2 = np.where(sale, 1.0, r_hi[None])
    if p.financed:
        always, never = _fin_verdicts(p, t, corners, c, rent, fd)
    else:
        always, never = _verdicts(
            corners, t["floor"], t["value"], t["hard"], c_lo, c_hi, r_lo2, r_hi2
        )
    if exact is not None:  # V21 WP2: these options are read per draw, never settled
        always = always & ~exact
        never = never & ~exact
    cand = p.allowed & (p.units > 0) & p.computed
    w = best[0]
    has = w >= 0
    wc = np.where(has, w, 0)
    w_comp = has & p.computed[wc, rows]
    w_always = always[wc, rows] & w_comp
    w_never = never[wc, rows] | ~w_comp
    all_never = np.where(cand, never, True).all(axis=0)
    settled = same & w_always
    dropped = (same & w_never) | (~same & all_never)
    evaluated = ~(settled | dropped)
    return BoxStatus(
        settled=np.flatnonzero(settled),
        settled_option=w[settled],
        dropped=np.flatnonzero(dropped),
        evaluated=np.flatnonzero(evaluated),
        fixed_option=w[evaluated],
        choice_varies=~same[evaluated],
    )


def _fd(p: RDevPath, n: int, fd: Any) -> Any:
    """Return fd, or a financed path's deterministic finance at n draws."""
    if not p.financed or fd is not None:
        return fd
    from b2p.draws import FinanceDraws

    return FinanceDraws(
        np.full(n, p.k), np.full(n, p.fin_rate0), np.full(n, p.fin_ltc0),
        np.full(n, p.fin_w0),
    )  # fmt: skip


def _other(pr: _Priced, hard: Array) -> Array:
    """Return the other cost the financed verdicts read: total - hard, at least 0
    (the same expression as the histogram atoms read from the files)."""
    return np.asarray(np.maximum(pr.total - hard, 0.0))


def _fin_verdicts(
    p: RDevPath, t: dict[str, Array], corners: list[_Priced], c: Array, rent: Any,
    fd: Any,
) -> tuple[Array, Array]:  # fmt: skip
    """Return (always, never) per option and parcel of a financed path over the box
    of the draws (V14b, D-1.2), by histograms.fin_bounds."""
    from b2p.histograms import FinBox, check_cap_phi, fin_bounds

    k_, rate, ltc = (np.asarray(x, dtype=np.float64) for x in fd[:3])
    wind = _wind_of(p, fd, k_.size)
    cc = c[:, None] if c.ndim == 1 else c
    gidx = (p.group if c.ndim == 2 else np.zeros_like(p.group))[:, None]

    def gends(x: Array) -> tuple[Array, Array]:
        return x.min(axis=0)[gidx], x.max(axis=0)[gidx]

    cl = cc * ltc[:, None]
    rents = _rent_at(rent, p.millage)
    sale = p.sale_mask()
    r_lo = np.where(sale, 1.0, rents.min(axis=0)[None, :])
    r_hi = np.where(sale, 1.0, rents.max(axis=0)[None, :])
    rr = rents * rate[:, None]
    rr_lo = np.where(sale, rate.min(), rr.min(axis=0)[None, :])
    rr_hi = np.where(sale, rate.max(), rr.max(axis=0)[None, :])
    lr = ltc * rate
    # V14b WP2: the cap factor q per draw and parcel (1 for sale) and its products.
    qs = _q_at(rent, p.millage)
    qw = qs * wind[:, None]

    def pends(x: Array, one: Any) -> tuple[Array, Array]:
        lo_ = np.where(sale, np.min(one), x.min(axis=0)[None, :])
        hi_ = np.where(sale, np.max(one), x.max(axis=0)[None, :])
        return lo_, hi_

    box = FinBox(
        (r_lo, r_hi), gends(cc * k_[:, None]), (k_.min(), k_.max()),
        gends(cl * rate[:, None]), (lr.min(), lr.max()), gends(cl),
        (ltc.min(), ltc.max()), (rr_lo, rr_hi),
        pends(qs, 1.0), pends(qw, wind), pends(qs * rate[:, None], rate),
        pends(qw * rate[:, None], wind * rate),
    )  # fmt: skip
    o = [_other(x, t["hard"]) for x in corners]
    cut = t["ins_flood"] + p.fin_w0 * t["ins_wind"]
    check_cap_phi(t["cap"], t["alpha"], float(rate.max()), p.fin_tau)
    low, high, bound = fin_bounds(
        t["value"] + cut, t["hard"], np.minimum(o[0], o[1]), np.maximum(o[0], o[1]),
        t["floor"], t["alpha"], t["cap"], p.fin_tau, box,
        t["ins_flood"], t["ins_wind"],
    )  # fmt: skip
    margin = _SETTLE * bound
    return low > margin, high < -margin


def _wind_of(p: RDevPath, fd: Any, n: int) -> Array:
    """Return the wind multiplier per draw of fd (the path's w0 when it has none)."""
    w = getattr(fd, "wind", None)
    return np.full(n, p.fin_w0) if w is None else np.asarray(w, dtype=np.float64)


def _q_at(rent: Any, millage: Array) -> Array:
    """Return the cap factor q per draw and parcel (n, len(millage)) (V14b WP2):
    cap_factor(cap0, cap, millage) for a RentSplit, else 1."""
    from b2p.draws import RentSplit, cap_factor

    if isinstance(rent, RentSplit):
        m = np.asarray(millage, np.float64).reshape(1, -1)
        return np.asarray(cap_factor(rent.cap0, np.asarray(rent.cap)[:, None], m))
    r = np.asarray(rent, dtype=np.float64)
    return np.ones((r.size, np.asarray(millage).size))


def _rent_box(rent: Any, millage: Array) -> tuple[Array, Array]:
    """Return per parcel the lowest and highest value multiplier over the draws."""
    from b2p.draws import RentSplit

    if isinstance(rent, RentSplit):
        values, inverse = np.unique(millage, return_inverse=True)
        at = rent.at(values).reshape(-1, values.size)
        return at.min(axis=0)[inverse.reshape(-1)], at.max(axis=0)[inverse.reshape(-1)]
    r = np.asarray(rent, dtype=np.float64)
    return np.full(millage.shape, r.min()), np.full(millage.shape, r.max())


def _rent_at(rent: Any, millage: Array) -> Array:
    """Return the value multiplier per draw and parcel (n, len(millage)), element for
    element as simulate reads the atoms."""
    from b2p.draws import RentSplit

    if isinstance(rent, RentSplit):
        return np.asarray(rent.at(np.asarray(millage, np.float64))).reshape(
            -1, millage.size
        )
    r = np.asarray(rent, dtype=np.float64)
    return np.broadcast_to(r[:, None], (r.size, millage.size))


def sums(
    p: RDevPath,
    row_of: Array,
    n_rows: int,
    c: Array,
    rent: Any,
    u: Array | None,
    fd: Any = None,
    for_sale: tuple[Array, float] | None = None,
    dedupe: bool = True,
) -> tuple[Array, Array]:
    """Return feasible units and parcels per output row and draw (n_rows, n) of the
    path parcels: row_of (K, P) maps an option and parcel to its output row (a
    stratum, or a stratum and cell pair). u None reads every draw at q0. fd (V14b,
    b2p.draws.FinanceDraws) is read by a financed path (None: its deterministic
    terms at every draw). for_sale (V21 WP2, lead decision "For-sale stack in
    simulation") is (cost multiplier (n, groups), 1 + fixed margin) for the options
    valued for sale: those read it in every draw, exactly (a parcel whose option is
    for sale is never settled by the box). dedupe (V11e) prices parcels whose every
    term and output row are identical once, weighted by their count (byte-identical
    sums)."""
    mult: Array | None = None
    if dedupe and p.parcels > 1:
        merged = _merge_identical(p, row_of)
        if merged is not None:
            p, row_of, mult = merged
    c = np.asarray(c, dtype=np.float64)
    n = c.shape[0]
    uu = np.full(n, p.q0) if u is None else np.asarray(u, dtype=np.float64)
    if uu.shape != (n,):
        raise ValueError(f"r_dev uniforms need one value per draw: {uu.shape}, {n}")
    units = np.zeros(n_rows * n)
    parcels = np.zeros(n_rows * n)
    if p.parcels == 0 or n == 0:
        return units.reshape(n_rows, n), parcels.reshape(n_rows, n).astype(np.int64)
    fd = _fd(p, n, fd)
    sale_fs = None
    if for_sale is not None and p.for_sale is not None and p.sale_mask().any():
        c_fs = np.asarray(for_sale[0], dtype=np.float64)
        if c_fs.shape[0] != n:
            raise ValueError(f"for-sale cost needs one row per draw: {c_fs.shape}, {n}")
        sale_fs = (_cost_cols(c_fs), float(for_sale[1]))
    st = box_status(
        p, c, rent, uu, fd, exact=None if sale_fs is None else p.sale_mask()
    )
    draws = np.arange(n)
    if st.settled.size:
        rows = row_of[st.settled_option, st.settled]
        w = p.units[st.settled_option, st.settled].astype(np.float64)
        flat = (rows[:, None] * n + draws[None, :]).reshape(-1)
        if mult is None:
            units += np.bincount(flat, np.repeat(w, n), minlength=n_rows * n)
            parcels += np.bincount(flat, minlength=n_rows * n)
        else:
            m = mult[st.settled]
            units += np.bincount(flat, np.repeat(w * m, n), minlength=n_rows * n)
            parcels += np.bincount(flat, np.repeat(m, n), minlength=n_rows * n)
    k = p.cls.size
    fixed = st.evaluated[~st.choice_varies]
    fixed_opt = st.fixed_option[~st.choice_varies]
    varies = st.evaluated[st.choice_varies]
    ccol = _cost_cols(c)
    step = max(1, _CHUNK // (n * k))
    for lo in range(0, fixed.size, step):
        rows_ = fixed[lo : lo + step]
        o = fixed_opt[lo : lo + step]
        pr: _Priced | _Total
        if p.financed:  # V30 perf: _add reads only the total of a financed path
            t = _terms(p, o[None, :], rows_[None, :], _TOTAL_TERMS)
            pr = _Total(_other_total(t, _r(p, o[None, :], uu[:, None]))[1])
        else:
            t = _terms(p, o[None, :], rows_[None, :])
            pr = _price(t, _r(p, o[None, :], uu[:, None]), p.k, p.lo, p.hi)
        _add(units, parcels, p, row_of, n, o[None, :], rows_, pr, ccol, rent, fd,
             mult, sale_fs)  # fmt: skip
    for lo in range(0, varies.size, step):
        rows_ = varies[lo : lo + step]
        opt = np.arange(k)[None, :, None]
        t = _terms(p, opt, rows_[None, None, :])
        pr = _price(t, _r(p, opt, uu[:, None, None]), p.k, p.lo, p.hi)
        o = _drawoption_choice(p, rows_, pr.residual - t["floor"])
        at = np.maximum(o, 0)[:, None, :]
        one = _Priced(
            *(
                np.take_along_axis(np.broadcast_to(x, pr.bc.shape), at, 1)[:, 0, :]
                for x in pr
            )
        )
        _add(units, parcels, p, row_of, n, o, rows_, one, ccol, rent, fd, mult,
             sale_fs)  # fmt: skip
    return units.reshape(n_rows, n), np.rint(parcels).astype(np.int64).reshape(
        n_rows, n
    )


# The odd 64-bit multiplier of the parcel row hash (the golden-ratio constant); any
# odd value groups the same, since every hash group is checked bit for bit.
_HASH_MUL = np.uint64(0x9E3779B97F4A7C15)
_HASH_SHIFT = np.uint64(31)


def _identical_groups(parts: list[Array], n_p: int) -> tuple[Array, Array]:
    """Return, as np.unique over whole parcel rows does (rows compared as bytes), the
    first parcel of each set of identical parcels and each parcel's set index, for
    parts of float64 rows (r, n_p). V30 perf: a 64-bit hash per parcel is grouped
    instead of sorting the whole rows; every parcel of a hash group is then checked
    bit for bit against the group's first parcel, and any collision falls back to the
    row sort, so the sets (and the kept parcels, row map and counts made from them)
    are exactly the row sort's."""
    bits = [np.ascontiguousarray(a, dtype=np.float64).view(np.uint64) for a in parts]
    h = np.zeros(n_p, dtype=np.uint64)
    for b in bits:
        for row in b:
            h ^= row
            h *= _HASH_MUL
            h ^= h >> _HASH_SHIFT
    _, first, inverse = np.unique(h, return_index=True, return_inverse=True)
    rep = first[inverse.reshape(-1)]
    if all(np.array_equal(b, b[:, rep]) for b in bits):
        return first, inverse
    keys = np.ascontiguousarray(np.concatenate(parts, axis=0).T)
    void = keys.view(np.dtype((np.void, keys.dtype.itemsize * keys.shape[1]))).ravel()
    _, first, inverse = np.unique(void, return_index=True, return_inverse=True)
    return first, inverse


def _merge_identical(
    p: RDevPath, row_of: Array
) -> tuple[RDevPath, Array, Array] | None:
    """Return the path with each set of parcels whose pricing terms and output rows
    are identical (bit for bit) kept once, its row_of and the count each kept parcel
    stands for (float64); None when no two parcels are identical. Every verdict and
    sum of the path is per parcel, so a count-weighted sum equals the full one, and
    the counts and units are whole numbers, so the float sums are exact (V11e)."""
    k, n_p = p.units.shape
    units = np.asarray(p.units)
    if units.dtype.kind == "f" and not np.array_equal(units, np.floor(units)):
        return None  # checker guard: count-weighted sums are exact for whole units only
    parts = [np.asarray(row_of, dtype=np.float64).reshape(k, n_p)]
    parts += [
        np.asarray(getattr(p, name), dtype=np.float64).reshape(k, n_p)
        for name in _PER_OPTION
        if name != "stratum"
    ]
    parts += [p.sale_mask().astype(np.float64), p.millage[None, :].astype(np.float64)]
    first, inverse = _identical_groups(parts, n_p)
    if first.size == n_p:
        return None
    order = np.argsort(first)  # keep the parcels in their original order
    keep = first[order]
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    mult = np.bincount(rank[inverse.reshape(-1)], minlength=keep.size).astype(
        np.float64
    )
    kw: dict[str, Any] = {name: getattr(p, name)[keep] for name in _PER_PARCEL}
    kw |= {name: getattr(p, name)[:, keep] for name in _PER_OPTION}
    if p.for_sale is not None:
        kw["for_sale"] = p.sale_mask()[:, keep]
    return replace(p, **kw), np.asarray(row_of)[:, keep], mult


def _drawoption_choice(p: RDevPath, rows: Array, surplus: Array) -> Array:
    """Return the option chosen per draw and parcel (n, R) as histograms does."""
    from b2p.histograms import option_choice

    n, k, m = surplus.shape

    def tile(a: Array) -> Array:
        return np.broadcast_to(a[:, None, :], (k, n, m)).reshape(k, n * m)

    best = option_choice(
        tile(p.allowed[:, rows]),
        tile(p.units[:, rows]),
        tile(p.computed[:, rows]),
        np.moveaxis(surplus, 1, 0).reshape(k, n * m),
        p.max_surplus,
    )
    return best.reshape(n, m)


def _cost_cols(c: Array) -> Callable[[Array], Array]:
    """Return a function giving the cost multiplier (n, R) of each row's group."""
    if c.ndim == 1:
        return lambda g: np.broadcast_to(c[:, None], (c.size, g.shape[-1]))
    if c.shape[1] != len(COST_GROUPS):
        raise ValueError(f"cost multipliers need one column per group: {c.shape}")
    return lambda g: np.take_along_axis(
        c, np.broadcast_to(g, (c.shape[0], g.shape[-1])), 1
    )


def _add(
    units: Array, parcels: Array, p: RDevPath, row_of: Array, n: int,
    o: Array, rows: Array, pr: "_Priced | _Total", ccol: Callable[[Array], Array],
    rent: Any,
    fd: Any = None, mult: Array | None = None,
    sale_fs: tuple[Callable[[Array], Array], float] | None = None,
) -> None:  # fmt: skip
    """Add the feasible units and parcels of option o (per draw or fixed) at rows;
    a financed path (V14b) reads histograms.financed_g at the drawn finance fd.
    sale_fs (V21 WP2) gives the for-sale options their fixed cost stack."""
    from b2p.histograms import feasible_rule, financed_cols

    o = np.broadcast_to(o, (n, rows.size))
    has = o >= 0
    oc = np.where(has, o, 0)
    # V30 perf: one flat index of (option, parcel) per draw and row; each per-option
    # field (K, P) is read through it once (the same elements as [oc, rows]).
    idx = rows[None, :] * p.units.shape[0] + oc

    def at(a: Any) -> Array:
        return np.asarray(np.take(np.asarray(a).T.reshape(-1), idx))

    # "& has" never removes a point today: box_status drops a parcel with no option
    # that has units, so every option sums gives _add is >= 0 (pinned by
    # test_every_option_add_receives_is_a_real_option); kept so a caller passing -1
    # for no option still sums nothing at it.
    comp = at(p.computed) & has
    cost = ccol(p.group[oc])
    sale = at(p.sale_mask()) if p.for_sale is not None else None
    sold = None
    if sale_fs is not None:
        sold = sale if sale is not None else np.zeros(idx.shape, dtype=bool)
        cost = np.where(sold, sale_fs[0](p.group[oc]), cost)
    rr = _rent_at(rent, p.millage[rows])
    if sale is not None:  # V14a: for-sale options read value multiplier 1
        rr = np.where(sale, 1.0, rr)
    if p.financed:
        assert p.fin_alpha is not None and p.fin_cap is not None  # noqa: S101
        hard = at(p.hard)
        total = np.broadcast_to(pr.total, oc.shape)
        i_f = at(p.ins_flood)
        i_w = at(p.ins_wind)
        gross = at(p.value) + (i_f + p.fin_w0 * i_w)
        k_, rate, ltc = (np.asarray(x, dtype=np.float64)[:, None] for x in fd[:3])
        if sold is not None and sale_fs is not None:
            k_ = np.where(sold, sale_fs[1], k_)
        q = _q_at(rent, p.millage[rows])
        if sale is not None:
            q = np.where(sale, 1.0, q)
        wind = _wind_of(p, fd, n)[:, None]
        g = financed_cols(
            gross, hard, np.maximum(total - hard, 0.0), at(p.floor), i_f, i_w,
            p.fin_alpha[oc], p.fin_cap[oc], p.fin_tau, cost, rr, k_, rate, ltc, q,
            wind,
        )  # fmt: skip
        ok = (g >= 0.0) & comp
    else:
        assert isinstance(pr, _Priced)  # noqa: S101 (only a financed path sums a _Total)
        ok = feasible_rule(pr.bc, pr.br, cost, rr) & comp
    if not ok.any():
        return
    d, j = np.nonzero(ok)
    out = row_of[oc[d, j], rows[j]]
    flat = out * n + d
    w = p.units[oc[d, j], rows[j]].astype(np.float64)
    if mult is None:
        units += np.bincount(flat, w, minlength=units.size)
        parcels += np.bincount(flat, minlength=parcels.size)
    else:  # V11e: each merged parcel stands for mult identical ones
        m = mult[rows[j]]
        units += np.bincount(flat, w * m, minlength=units.size)
        parcels += np.bincount(flat, m, minlength=parcels.size)


def group_of_options(options: tuple[str, ...]) -> Array:
    """Return the COST_GROUPS index of each option."""
    return np.array([COST_GROUPS.index(spec(o).cost_group) for o in options], np.int64)


def class_of_options(options: tuple[str, ...]) -> Array:
    """Return the R_DEV_CLASSES index of each option."""
    return np.array(
        [R_DEV_CLASSES.index(spec(o).r_dev_class) for o in options], np.int64
    )
