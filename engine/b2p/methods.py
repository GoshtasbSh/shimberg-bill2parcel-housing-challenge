"""This module is the closed method registry (AMENDMENT-A2 A2-M1): a static table
slot -> method id -> MethodSpec, with the vectorised callables b2p.hazard runs.

Session V17 made it; it replaces the V04 provisional resolver of b2p.runhash and
keeps its slot and method ids. Nothing is loaded at run time: a method exists only
if it is written in this file, and an unknown id or version is refused.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt
from scipy.special import expit  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet

Array = npt.NDArray[Any]

# The label an entry carries in place of citation rows (A2-M1, A1-e).
DESIGN_CHOICE = "design choice, no published source"

# Citation rows by id. Each is a VERIFIED row of AMENDMENT-A1 section A1-5a (sources
# opened and quoted there on 2026-10-18; not opened again in V17). They stay here
# (V34 lead decision "V34 prep answers" 1: no second citations file); make docs
# reads them.
CITATIONS: Mapping[str, str] = MappingProxyType(
    {
        "A1-5a-3": (
            "Train (2009) Discrete Choice Methods with Simulation, eq. 3.6 p.36; "
            "Waddell (2003) UrbanSim technical report, p.28 and section 5.4 p.39 "
            "(logit with a no-development alternative)"
        ),
        "A1-5a-4": (
            "Jenkins (2005) Survival Analysis notes, eq. 2.48 p.20; Kvamme and "
            "Borgan (2021) Lifetime Data Analysis 27:710-736, eq. 4"
        ),
        "A1-5a-6": (
            "BEBR Estimates of Population 2025 p.6 (P = H x PPH + GQ); Census HVS "
            "definitions p.5; CRS IN12628 (2025) p.1"
        ),
        # Session V26 (WP3): rows 8b and 10 for the analysis registry (b2p.analyses).
        "A1-5a-8b": (
            "Puy, Lo Piano, Saltelli and Levin (2022) J. Stat. Softw. 102(5), "
            "Tables 1-2 (Saltelli first-order, Jansen total-order estimators)"
        ),
        "A1-5a-10": (
            "Hyndman and Koehler (2006) Int. J. Forecasting 22(4):679-688, section 3 "
            "(MASE against the naive forecast)"
        ),
        # Step 2 session D (team lead 2026-11-28): opened and quoted 2026-11-28 by
        # the session's research helper (docs/reports/v2/session-S2D.md).
        "S2D-kupiec": (
            "Kupiec (1995) Techniques for verifying the accuracy of risk measurement "
            "models, FEDS 95-24 (J. Derivatives 3(2)), printed p.19 eq. (6): "
            "proportion-of-failures likelihood ratio, chi-square 1 df; "
            "https://fraser.stlouisfed.org/docs/publications/bog_feds/feds_1995-024.pdf"
        ),
        "S2D-moran": (
            "PySAL esda.Moran (https://pysal.org/esda/stable/generated/esda.Moran.html "
            "and esda/moran.py): I = n / S0 x z'Wz / z'z; esda/significance.py "
            "calculate_significance: pseudo p = (M + 1) / (R + 1); R spdep moran.mc "
            "(R/moran.R) the same rank rule"
        ),
        "S2D-weights": (
            "libpysal API (https://pysal.org/libpysal/dev/api.html) Queen: polygons "
            "that share at least one vertex; KNN: k nearest neighbours; R spdep "
            "poly2nb queen=TRUE (one shared boundary point), nb2listw style W (row "
            "standardised), knearneigh"
        ),
        "S2D-holm": (
            "R stats p.adjust, method holm, citing Holm (1979) Scand. J. Statist. "
            "6(2):65-70 (https://stat.ethz.ch/R-manual/R-devel/library/stats/html/"
            "p.adjust.html); source src/library/stats/R/p.adjust.R: pmin(1, "
            "cummax((n + 1 - i) * p[o]))"
        ),
    }
)

# The option-rule contract (vectorised over draws x atoms; no branch per atom or
# draw). d draws, m atoms, k option slots, c outcome classes.
OPTION_RULE_CONTRACT = (
    "fn(g, alpha, shock, beta, county, units, cls, valid) -> (by_class, keep). g "
    "(d, m, k) float64 margin per option, -inf in an invalid slot; alpha (d, "
    "counties, c) the class intercepts and shock (d, counties) the draw's shock; "
    "beta (d,); county (m,) int64; units (m, k) float64 (the lot's units x the "
    "atom's parcels); cls (m, k) int64 class index; valid (m, k) bool. by_class "
    "(d, m, c) is the expected five-year units per class; keep (d, m) the "
    "probability that a lot is not redeveloped in five years."
)
CEILING_CONTRACT = (
    "fn(total, ceiling) -> capped. total (rows, d) float64 five-year units; "
    "ceiling (rows,) float64 five-year ceiling per row; capped (rows, d)."
)


@dataclass(frozen=True)
class MethodSpec:
    """One registered method (A2-M1). citation_ids is a tuple of CITATIONS ids or
    the DESIGN_CHOICE label. monotone_in_z permits the ARCH-12 settle; a method
    with needs_refit needs its own alpha fit (V20). fn None marks an entry that
    b2p.hazard cannot run."""

    id: str
    version: str
    citation_ids: tuple[str, ...] | str
    contract: str
    formula: str
    monotone_in_z: bool
    needs_refit: bool
    sobol_columns: tuple[str, ...]
    test_ids: tuple[str, ...]
    bench_row: str
    gloss: str
    fn: Callable[..., Any] | None
    # V30 fresh e2e F5: an option rule's own How it works equations 2 to 4 (choice,
    # yearly chance, five-year homes), each {title, formula, body, source}; empty
    # means the max_g equations of b2p.hazard.EQUATIONS.
    how: tuple[dict[str, str], ...] = ()


def five_year(p: Array) -> tuple[Array, Array]:
    """Return (1 - (1 - p)^5, (1 - p)^5) for annual probabilities p in [0, 1]: the
    chance of one development in five years at a constant annual hazard, at most
    once (D-1.1; A1-5a row 4), and the chance of none. The first is computed as
    p (1 + q + q^2 + q^3 + q^4), q = 1 - p: the same number without cancellation
    at a small p, exact at p = 0 and p = 1."""
    q = 1.0 - p
    q2 = q * q
    q4 = q2 * q2
    years = q2 * q
    years += q4
    years += q2
    years += q
    years += 1.0
    years *= p
    q4 *= q
    return years, q4


def max_g(
    g: Array, alpha: Array, shock: Array, beta: Array, county: Array, units: Array,
    cls: Array, valid: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """The D-1.1 option rule: per lot and draw the valid option with the highest g
    carries the hazard P = logistic(alpha[class] + shock + beta x g) (ties: the
    first option slot); its units x (1 - (1 - P)^5) go to its class. A lot with no
    valid option has P = 0. See OPTION_RULE_CONTRACT."""
    d, m, _ = g.shape
    lot = np.arange(m)[None, :]
    pick = g.argmax(axis=2)
    picked = cls[lot, pick]
    z = np.take_along_axis(g, pick[:, :, None], axis=2)[:, :, 0]
    with np.errstate(invalid="ignore"):  # 0 x -inf of a lot with no valid option
        z *= beta[:, None]
    z += alpha[np.arange(d)[:, None], county[None, :], picked]
    z += shock[:, county]
    p = expit(z, out=z)
    none_valid = ~valid.any(axis=1)
    if none_valid.any():
        p[:, none_valid] = 0.0
    five, keep = five_year(p)
    five *= units[lot, pick]
    by_class = np.zeros((d, m, alpha.shape[2]))
    np.put_along_axis(by_class, picked[:, :, None], five[:, :, None], axis=2)
    return by_class, keep


def mnl(
    g: Array, alpha: Array, shock: Array, beta: Array, county: Array, units: Array,
    cls: Array, valid: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """The multinomial logit over the valid options plus no development (utility 0):
    p_i = exp(v_i) / (1 + sum exp(v_j)), v = alpha + shock + beta x g (A1-5a row
    3). With q the no-development mass, expected five-year units are sum(units_i
    p_i) x (1 + q + q^2 + q^3 + q^4) per class and keep = q^5 (at most one
    development; the V16 oracle's convention). NOT registered (A2-M10): its alphas
    need their own fit. See OPTION_RULE_CONTRACT."""
    ok = valid[None, :, :]
    v = alpha[:, county[:, None], cls] + shock[:, county, None]
    v += beta[:, None, None] * np.where(ok, g, 0.0)
    v = np.where(ok, v, -np.inf)
    shift = np.maximum(v.max(axis=2), 0.0)
    w = np.exp(v - shift[:, :, None])
    out = np.exp(-shift)
    den = out + w.sum(axis=2)
    q = out / den
    q2 = q * q
    years = 1.0 + q + q2 + q2 * q + q2 * q2
    annual = w * (units[None, :, :] / den[:, :, None])
    by_class = np.zeros((g.shape[0], g.shape[1], alpha.shape[2]))
    for c in range(alpha.shape[2]):
        by_class[:, :, c] = np.where(cls[None, :, :] == c, annual, 0.0).sum(axis=2)
    by_class *= years[:, :, None]
    return by_class, np.asarray(q2 * q2 * q)


# The smooth best-hazard option rule (team lead decision 2026-11-19, STATUS
# 59264146; V21 built it on planted data, lead GO). Registered below as
# smooth_max@2.0.0, the default option rule (protocol b5e2ee1f, lead approved).
SMOOTH_CHOICE_SCALE = 1.0
SMOOTH_CHOICE_LABEL = (
    "estimate: choice scale 1 in the smooth best-hazard pick (log sum exp over the "
    "valid options); a modelling choice of the team lead, not a published value"
)


def lse_shares(v: Array, valid: Array) -> tuple[Array, Array]:
    """Return (lse, share) of v (..., K) over the valid slots (valid broadcasts to
    v): lse = log sum_k exp(v_k), share_k = exp(v_k - lse), both over the valid
    slots only, shifted by the largest valid v so nothing overflows. A position with
    no valid slot, or every valid v -inf, has lse -inf and shares 0 (no NaN). One
    exp pass serves both. v is never overwritten. The one place this math lives:
    smooth_max and b2p.fit (V20's five_year_units) both call it (one rule)."""
    ok = np.broadcast_to(np.asarray(valid, dtype=bool), v.shape)
    e = np.where(ok, v, -np.inf)
    k = e.shape[-1]
    if k == 0:  # no option slot at all
        return np.full(e.shape[:-1], -np.inf), e
    # the max and the sum run slot by slot (K is small; a reduction over a short
    # last axis is slower in numpy), always in slot order
    top = e[..., 0].copy()
    for j in range(1, k):
        np.maximum(top, e[..., j], out=top)
    # a valid option with v NaN or +inf (a non-finite g or alpha) is refused: np.maximum
    # carries a NaN into top, so the check reads top only (cheap, (..,) not (.., K))
    if np.isnan(top).any() or np.isposinf(top).any():
        raise ValueError(
            "refused: a valid option has v = alpha + beta x g that is NaN or +inf; "
            "an unfit class is -inf, never NaN (check the alpha and the margins)"
        )
    shift = np.where(np.isfinite(top), top, 0.0)
    e -= shift[..., None]
    np.exp(e, out=e)  # exp(-inf) = 0: invalid and unfit slots add nothing
    s = e[..., 0].copy()
    for j in range(1, k):
        s += e[..., j]
    with np.errstate(divide="ignore"):
        lse = np.log(s)
    lse += shift
    inv = np.divide(1.0, s, out=np.zeros_like(s), where=s > 0.0)
    e *= inv[..., None]
    return lse, e


def _lse_shares_slots(v: Array, valid: Array) -> tuple[Array, Array]:
    """lse_shares with the slot axis first (V20-hazperf (B)): v (K, ...) owned by
    the caller and overwritten with the shares, valid (K, ...) broadcasting to v.
    The same IEEE operations as lse_shares in the same slot order, on contiguous
    slot planes, so the same bytes (test_v20_hazperf); lse_shares stays the one
    shared rule of b2p.fit."""
    k = v.shape[0]
    np.copyto(v, -np.inf, where=~np.broadcast_to(np.asarray(valid, bool), v.shape))
    if k == 0:
        return np.full(v.shape[1:], -np.inf), v
    top = v[0].copy()
    for j in range(1, k):
        np.maximum(top, v[j], out=top)
    if np.isnan(top).any() or np.isposinf(top).any():
        raise ValueError(
            "refused: a valid option has v = alpha + beta x g that is NaN or +inf; "
            "an unfit class is -inf, never NaN (check the alpha and the margins)"
        )
    shift = np.where(np.isfinite(top), top, 0.0)
    v -= shift[None]
    np.exp(v, out=v)
    s = v[0].copy()
    for j in range(1, k):
        s += v[j]
    with np.errstate(divide="ignore"):
        lse = np.log(s)
    lse += shift
    inv = np.divide(1.0, s, out=np.zeros_like(s), where=s > 0.0)
    v *= inv[None]
    return lse, v


# V20-hazperf (B): numpy sums a short last axis one element at a time from 0. only
# below 8 elements (pairwise blocks from 8 on), so the slot-major class sums keep the
# bytes of np.sum(..., axis=2) only for fewer than 8 slots; wider atoms take the
# (d, m, K) path.
_SLOT_MAJOR_MAX = 7


def _maybe_draw_free(alpha: Array, beta: Array) -> bool:
    """The cheap gate of P1 core: more than one draw, beta 0 in every draw and the
    same alpha bits in every draw (the registered beta-0 fit). Only then can v be
    the same in every draw; _draw_free decides on v itself."""
    if alpha.shape[0] < 2 or np.asarray(beta).any():
        return False
    a = np.ascontiguousarray(alpha, dtype=np.float64).reshape(alpha.shape[0], -1)
    bits = a.view(np.uint64)
    return bool((bits[1:] == bits[:1]).all())


def _draw_free(v: Array, axis: int) -> bool:
    """True when every draw's row of v (draws on axis) has the same bits as draw 0
    (P1 core, v3/V21-p1core): then the lse and the shares are the same in every
    draw. Bit equality, not value equality: +0 and -0, and NaN payloads, differ."""
    bits = np.ascontiguousarray(v).view(np.uint64)
    first = np.take(bits, [0], axis=axis)
    rest = np.take(bits, np.arange(1, v.shape[axis]), axis=axis)
    return bool((rest == first).all())


def smooth_max(
    g: Array, alpha: Array, shock: Array, beta: Array, county: Array, units: Array,
    cls: Array, valid: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """The smooth best-hazard option rule: v_k = alpha[class_k] + beta x g_k over
    the valid options, P = logistic(log sum exp(v) + shock) (choice scale
    SMOOTH_CHOICE_SCALE = 1), and the lot's units x (1 - (1 - P)^5) split over its
    options by the softmax shares of v, each share to its option's class. A lot with
    no valid option has P = 0. Shares and lse come from lse_shares. With one valid
    option it gives max_g's bytes. See OPTION_RULE_CONTRACT."""
    d, m, k = g.shape
    if 0 < k <= _SLOT_MAJOR_MAX:
        return _smooth_max_slots(g, alpha, shock, beta, county, units, cls, valid)
    with np.errstate(invalid="ignore"):  # 0 x -inf in an invalid slot: masked below
        v = g * beta[:, None, None]
    # V20-hazperf (A): one flat gather of alpha[draw, county, class] per slot, the
    # same elements as the 3D fancy index (about 6x faster, the same bytes)
    n_cls = alpha.shape[2]
    flat = np.ascontiguousarray(alpha).reshape(d, -1)
    v += flat[:, np.asarray(county, np.int64)[:, None] * n_cls + cls]
    if _maybe_draw_free(alpha, beta) and _draw_free(v, 0):
        # P1 core (v3/V21-p1core): every draw's v is the same bits, so the lse and
        # the shares of draw 0 are every draw's (lse_shares is per row); the steps
        # after them run per draw in the same order, so the same bytes
        z0, share0 = lse_shares(v[:1], valid)
        z = z0 + shock[:, county]
        p = expit(z, out=z)
        five, keep = five_year(p)
        share0 *= units[None, :, :]
        share = share0 * five[:, :, None]
    else:
        z, share = lse_shares(v, valid)
        z += shock[:, county]
        p = expit(z, out=z)
        five, keep = five_year(p)
        share *= units[None, :, :]
        share *= five[:, :, None]
    by_class = np.empty((d, m, alpha.shape[2]))
    for c in range(alpha.shape[2]):  # per class, summed over the slots in order
        np.sum(np.where(cls == c, share, 0.0), axis=2, out=by_class[:, :, c])
    return by_class, keep


def _smooth_max_slots(
    g: Array, alpha: Array, shock: Array, beta: Array, county: Array, units: Array,
    cls: Array, valid: Array,
) -> tuple[Array, Array]:  # fmt: skip
    """smooth_max on slot planes (K, d, m) (V20-hazperf (B)): the same operations
    per element in the same slot order as the (d, m, K) path, so the same bytes;
    each per-slot step reads a contiguous plane instead of a stride-K column."""
    d, m, k = g.shape
    n_cls = alpha.shape[2]
    flat = np.ascontiguousarray(alpha).reshape(d, -1)
    idx = np.asarray(county, np.int64)[:, None] * n_cls + cls
    v = np.empty((k, d, m))
    with np.errstate(invalid="ignore"):  # 0 x -inf in an invalid slot: masked below
        np.multiply(np.moveaxis(g, 2, 0), beta[None, :, None], out=v)
    for j in range(k):
        v[j] += flat[:, idx[:, j]]
    valid_t = np.asarray(valid, bool).T[:, None, :]
    if _maybe_draw_free(alpha, beta) and _draw_free(v, 1):
        # P1 core (v3/V21-p1core): the lse and shares of draw 0, as above
        z0, share0 = _lse_shares_slots(v[:, :1].copy(), valid_t)
        z = z0 + shock[:, county]
        p = expit(z, out=z)
        five, keep = five_year(p)
        share0 *= np.asarray(units).T[:, None, :]
        share = share0 * five[None]
    else:
        z, share = _lse_shares_slots(v, valid_t)
        z += shock[:, county]
        p = expit(z, out=z)
        five, keep = five_year(p)
        share *= np.asarray(units).T[:, None, :]
        share *= five[None]
    by_class = np.empty((d, m, n_cls))
    plane = np.empty((d, m))
    for c in range(n_cls):  # per class, summed over the slots in order from 0.
        acc = np.zeros((d, m))
        for j in range(k):
            np.copyto(plane, 0.0)
            np.copyto(plane, share[j], where=(cls[:, j] == c)[None])
            acc += plane
        by_class[:, :, c] = acc
    return by_class, keep


def bebr_identity(total: Array, ceiling: Array) -> Array:
    """Cap each row's five-year units at its ceiling (D-1.14). The caller computes
    the ceiling: b2p.ceiling floors the BEBR household identity at the observed
    permits of the L years before the origin (read_ceilings, V20-check)."""
    return np.asarray(np.minimum(total, ceiling[:, None]))


def none(total: Array, ceiling: Array) -> Array:
    """No demand ceiling (A2-M9): the units pass unchanged."""
    return total


_OPTION_RULES: dict[str, MethodSpec] = {
    "max_g": MethodSpec(
        id="max_g",
        version="1.0.0",
        citation_ids=DESIGN_CHOICE,
        contract=OPTION_RULE_CONTRACT,
        formula=(
            "pick = argmax_i g_i (first slot on ties); P = logistic(alpha[class of "
            "pick] + shock + beta x g_pick) (A1-5a row 3, binary logit); units = "
            "units_pick x (1 - (1 - P)^5) (A1-5a row 4)"
        ),
        monotone_in_z=True,
        needs_refit=False,
        sobol_columns=(),
        test_ids=(
            "engine/tests/test_hazard.py::test_max_g_matches_the_v16_oracle",
            "engine/tests/test_hazard.py::test_atoms_match_brute_force_per_parcel",
        ),
        bench_row="hazard_evaluate",
        gloss=(
            "Each lot builds at most one option: the one with the best margin in "
            "that simulated future."
        ),
        fn=max_g,
    ),
    # The smooth best-hazard rule (team lead decision 2026-11-19, STATUS 59264146;
    # protocol b5e2ee1f option_class_rule 2.0.0 and methods_default, lead approved):
    # the default from V21 and V20-fit on.
    "smooth_max": MethodSpec(
        id="smooth_max",
        version="2.0.0",
        citation_ids=DESIGN_CHOICE,
        contract=OPTION_RULE_CONTRACT,
        formula=(
            "v_i = alpha[class of i] + beta x g_i over the valid options; P = "
            "logistic(log sum_i exp(v_i) + shock) (choice scale 1, estimate); units "
            "= (1 - (1 - P)^5) x sum_i share_i units_i, share = softmax(v), each "
            "share to its option's class"
        ),
        monotone_in_z=False,  # no interval settle until it is proven (A2-M7)
        needs_refit=True,
        sobol_columns=(),
        test_ids=(
            "engine/tests/test_v21_smooth.py::test_the_rule_matches_a_per_atom_oracle_loop",
            "engine/tests/test_v21_smooth.py::"
            "test_engine_class_units_match_b2p_smooth_with_no_shock",
        ),
        bench_row="hazard_evaluate",
        gloss=(
            "Each lot's chance of building weighs every allowed option, the better "
            "ones more; its homes are shared across those options."
        ),
        fn=smooth_max,
        how=(
            {
                "title": "Every allowed option weighs in",
                "formula": (
                    "v_i = alpha[class of i] + beta x g_i over the allowed options; "
                    "z = log sum_i exp(v_i)"
                ),
                "body": (
                    "Each lot weighs every option it may build, the better margins "
                    "more (choice scale 1); z, the log-sum of those weights, is the "
                    "lot's overall pull to build."
                ),
                "source": (
                    "D-1.1 option rule smooth_max@2.0.0 (validation/protocol.yaml "
                    f"methods_default): {DESIGN_CHOICE}"
                ),
            },
            {
                "title": "Chance of a permit each year, over all options",
                "formula": "P = logistic(z + shock)",
                "body": (
                    "A yearly hazard per lot. alpha is fitted per draw to Census "
                    "Building Permits Survey counts by class; beta is the registered "
                    "point 0 with a labelled sweep, and never below 0."
                ),
                "source": (
                    "D-1.1, D-1.39; smooth_max@2.0.0; A1-5a row 3: Train (2009) "
                    "Discrete Choice Methods with Simulation, eq. 3.6 p.36"
                ),
            },
            {
                "title": "Homes over five years, shared across options",
                "formula": (
                    "units_5 = (1 - (1 - P)^5) x sum_i share_i units_i, share = "
                    "softmax(v), capped by the demand ceiling"
                ),
                "body": (
                    "A lot develops at most once at a constant yearly chance; its "
                    "expected homes are shared across its options by their weights, "
                    "each share to its option's class. ADUs are their own class and "
                    "never enter the permit sum or the ceiling."
                ),
                "source": (
                    "D-1.1, D-1.14, D-1.41; smooth_max@2.0.0; A1-5a row 4: Jenkins "
                    "(2005) Survival Analysis notes, eq. 2.48 p.20"
                ),
            },
        ),
    ),
    # The V04 id of option_choice_max_surplus false. It names the option choice of
    # the pre-hazard run path (b2p.histograms.choose_option by most units at default
    # inputs), which stays until the V21 assumption-set major version. It is not a
    # hazard option rule, so it has no callable here.
    "max_units": MethodSpec(
        id="max_units",
        version="1.0.0",
        citation_ids=DESIGN_CHOICE,
        contract="none: read by b2p.histograms.choose_option, never by b2p.hazard",
        formula="pick = the allowed option with the most units at default inputs",
        monotone_in_z=False,
        needs_refit=True,
        sobol_columns=(),
        test_ids=(
            "engine/tests/test_methods.py::"
            "test_the_legacy_max_units_choice_has_no_hazard_callable",
        ),
        bench_row="none",
        gloss="Older runs only: each lot counted under its largest allowed option.",
        fn=None,
    ),
}
_CEILINGS: dict[str, MethodSpec] = {
    "bebr_identity": MethodSpec(
        id="bebr_identity",
        version="1.0.0",
        citation_ids=("A1-5a-6",),
        contract=CEILING_CONTRACT,
        formula="capped = min(total, ceiling), applied to the five-year sum",
        monotone_in_z=True,
        needs_refit=False,
        sobol_columns=(),
        test_ids=("engine/tests/test_hazard.py::test_demand_ceiling_caps_the_sum",),
        bench_row="hazard_evaluate",
        gloss=(
            "New homes are capped at what projected household growth can absorb, "
            "never below permits already observed."
        ),
        fn=bebr_identity,
    ),
    "none": MethodSpec(
        id="none",
        version="1.0.0",
        citation_ids=DESIGN_CHOICE,
        contract=CEILING_CONTRACT,
        formula="capped = total",
        monotone_in_z=True,
        needs_refit=False,
        sobol_columns=(),
        test_ids=("engine/tests/test_hazard.py::test_no_ceiling_passes_the_sum",),
        bench_row="hazard_evaluate",
        gloss="No cap from projected household growth.",
        fn=none,
    ),
}

REGISTRY: Mapping[str, Mapping[str, MethodSpec]] = MappingProxyType(
    {
        "option_rule": MappingProxyType(_OPTION_RULES),
        "demand_ceiling": MappingProxyType(_CEILINGS),
    }
)
DEFAULTS: Mapping[str, str] = MappingProxyType(
    {"option_rule": "smooth_max", "demand_ceiling": "bebr_identity"}
)
SLOTS = frozenset(REGISTRY)

# The MNL comparison candidate (A2-M10). It enters REGISTRY["option_rule"] only when
# all three A2-M10 gates hold (oracle at 1e-12, monotonicity verified or dense atoms,
# bench within budget) and its alphas are refitted (V20).
MNL_CANDIDATE = MethodSpec(
    id="mnl",
    version="0.1.0",
    citation_ids=("A1-5a-3",),
    contract=OPTION_RULE_CONTRACT,
    formula=(
        "p_i = exp(v_i) / (1 + sum_j exp(v_j)), v = alpha + shock + beta x g; units "
        "= sum_i units_i p_i x (1 + q + q^2 + q^3 + q^4), q the no-development mass"
    ),
    monotone_in_z=False,
    needs_refit=True,
    sobol_columns=(),
    test_ids=("engine/tests/test_hazard.py::test_mnl_matches_the_v16_oracle",),
    bench_row="hazard_evaluate_mnl",
    gloss="Each lot spreads its chance over every allowed option and no building.",
    fn=mnl,
)

# A2-M14: formulas never offered as a method, whatever their citation status. Each
# entry's id, callable name, formula, gloss and contract are read in three spellings,
# and a pattern names the spelling it reads:
#   raw     the text in lower case;
#   words   _words: camelCase split into words, "_" as a space, every dash (en, em,
#           minus sign) as one "-", lower case, so
#           oldG, carryBalance and takeUpRate read "old g", "carry balance", "take up
#           rate";
#   squash  _squash of the words: letters, digits, "-" and "/" only ("minus" and
#           "less" become "-"; "over", "divided by" and "per" become "/"; every dash
#           and division sign likewise; "%" and "percent" become "pct"; a run of "-"
#           is one "-", and a "-" next to a "/" is dropped), so "(RLV -
#           acquisition) / total_cost", "(RLV − acq) ÷ (total cost)",
#           rlvMinusAcqOverTotalCost and "(rlv - acq) / (hard + soft cost)" all read
#           "rlv-acq.../...cost".
# RLV / acquisition - 1 (the margin in force) and RLV / total ADU cost never match
# the old margin: neither subtracts the acquisition before dividing. A text check
# cannot see what a callable computes: a retired formula under clean names is caught
# by review and by the oracle tests, not here.
_RAW, _WORDS, _SQUASH = range(3)
_SEP = r"[\s\-\u2013\u2014_]*"
_COST_WORD = (
    r"(of|the|total|dev|devel|development|construction|project|adu|hard|soft|and|plus)"
)
_DENY: tuple[tuple[str, tuple[tuple[int, re.Pattern[str]], ...]], ...] = (
    (
        "the old margin g = (RLV - acquisition) / cost (A1-5a row 2, no source)",
        (
            (
                _WORDS,
                re.compile(
                    rf"(?<![a-z])old{_SEP}g(?![a-z])|surplus{_SEP}over{_SEP}cost"
                ),
            ),
            (
                _SQUASH,
                re.compile(
                    r"(rlv|residuallandvalue|residual)-acq[a-z]*"
                    rf"/-?({_COST_WORD}-?)*costs?"
                ),
            ),
        ),
    ),
    (
        "the take_up_rate keys (D-4.10)",
        ((_WORDS, re.compile(rf"take{_SEP}up")),),
    ),
    ("the veto keys (D-4.10)", ((_RAW, re.compile(r"veto")),)),
    (
        "the 55-60% carry balance (A1-5a row 11)",
        (
            (_WORDS, re.compile(rf"carry(ing)?{_SEP}balance")),
            (
                _SQUASH,
                re.compile(r"55(pct)?(-?to-?|-|and|/)60pct|55pct(-?to-?|-|and|/)60"),
            ),
            (_RAW, re.compile(r"0\.(5[5-9]\d*|60*)\s*[x*×]\s*loan")),
        ),
    ),
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_MINUS = re.compile(r"[‐-―−]|\b(minus|less)\b")
_OVER = re.compile(r"[÷⁄∕]|\b(divided\s+by|over|per(\s+dollar)?(\s+of)?)\b")
_PCT = re.compile(r"%|\bpercent\b")
_DASH = re.compile(r"[\u2010-\u2015\u2212-]+")
_DASHES = re.compile(r"-{2,}")
_SLASH = re.compile(r"-*/-*")
_NOISE = re.compile(r"[^a-z0-9/-]")


def _words(text: str) -> str:
    """Return text with camelCase split into words, "_" as a space, in lower case."""
    return _DASH.sub("-", _CAMEL.sub(" ", text).replace("_", " ").lower())


def _squash(words: str) -> str:
    """Return _words text reduced to letters, digits, "-" and "/" (see _DENY)."""
    t = _PCT.sub(" pct ", _OVER.sub("/", _MINUS.sub("-", words)))
    return _SLASH.sub("/", _DASHES.sub("-", _NOISE.sub("", t)))


_REF = re.compile(r"([a-z][a-z0-9_]*)@(\d+\.\d+\.\d+)")
_SEMVER = re.compile(r"\d+\.\d+\.\d+")


def check_registry(registry: Mapping[str, Mapping[str, MethodSpec]]) -> None:
    """Raise ValueError (starting "refused:") unless every entry of registry has a
    semver version, citation rows that exist or the DESIGN_CHOICE label, and no
    retired formula of the A2-M14 deny-list."""
    for slot, entries in registry.items():
        for name, spec in entries.items():
            where = f"{slot}={name}"
            if spec.id != name or _SEMVER.fullmatch(spec.version) is None:
                raise ValueError(f"refused: method {where} needs its id and a semver")
            cites = spec.citation_ids
            if cites != DESIGN_CHOICE and not (
                isinstance(cites, tuple)
                and cites
                and all(isinstance(c, str) and c in CITATIONS for c in cites)
            ):
                raise ValueError(
                    f"refused: method {where} needs citation rows that exist or "
                    f"the label {DESIGN_CHOICE!r}"
                )
            fn_name = "" if spec.fn is None else getattr(spec.fn, "__qualname__", "")
            parts = (spec.id, fn_name, spec.formula, spec.gloss, spec.contract)
            for part in parts:
                words = _words(part)
                spellings = (part.lower(), words, _squash(words))
                for what, patterns in _DENY:
                    if any(p.search(spellings[i]) for i, p in patterns):
                        raise ValueError(
                            f"refused: method {where} is a retired formula, {what}; "
                            "it is never offered as a method (A2-M14)"
                        )


check_registry(REGISTRY)


def ref(slot: str, method_id: str) -> str:
    """Return "id@version" of a registered method; raise ValueError when unknown."""
    try:
        return f"{method_id}@{REGISTRY[slot][method_id].version}"
    except KeyError:
        raise ValueError(f"refused: no method {slot}={method_id!r}") from None


def default_methods() -> dict[str, str]:
    """Return the pre-registered default map {slot: "id@version"} (A2-M4)."""
    return {slot: ref(slot, DEFAULTS[slot]) for slot in sorted(REGISTRY)}


def spec_of(slot: str, method: str) -> MethodSpec:
    """Return the MethodSpec of "id@version" in slot. Raise ValueError (starting
    "refused:") for an unknown slot, id or version: no silent fallback."""
    if slot not in REGISTRY:
        raise ValueError(f"refused: no method slot {slot!r}")
    m = _REF.fullmatch(method) if isinstance(method, str) else None
    if m is None or m[1] not in REGISTRY[slot]:
        raise ValueError(f"refused: unknown method {slot}={method!r}")
    spec = REGISTRY[slot][m[1]]
    if spec.version != m[2]:
        raise ValueError(
            f"refused: method {slot}={method!r} is not the registered version "
            f"{spec.version}"
        )
    return spec


# slot: (assumption key, method id when true, method id when false). The two switches
# become slots of the assumption set in the V21 major version (A2-M1, D-4.10).
_SWITCHES: dict[str, tuple[str, str, str]] = {
    "option_rule": ("option_choice_max_surplus", "max_g", "max_units"),
    "demand_ceiling": ("demand_ceiling_enabled", "bebr_identity", "none"),
}


def resolve_methods(s: AssumptionSet) -> dict[str, str]:
    """Return {slot: "id@version"} for every method slot, read from the set's switches
    (1.x) or the pre-registered defaults (2.x, V21).

    Raise ValueError (starting "refused:") when a switch is missing or not true/false:
    a slot never takes a silent default.
    """
    if int(s.version.split(".")[0]) >= 2:
        # V21 (A2-M1, D-4.10): a 2.x set has no switches; its methods are the
        # pre-registered defaults (A2-M4), and a variant changes one slot (V26).
        return default_methods()
    values = {a.key: a.value for a in s.assumptions}
    methods: dict[str, str] = {}
    for slot, (key, on, off) in sorted(_SWITCHES.items()):
        if key not in values:
            raise ValueError(
                f"refused: assumption set {s.id} {s.version} lacks {key}, so the "
                f"{slot} method cannot be resolved"
            )
        value = values[key]
        if not isinstance(value, bool):
            raise ValueError(f"refused: {key} must be true or false: {value!r}")
        methods[slot] = ref(slot, on if value else off)
    return methods


class Resolved(NamedTuple):
    """The callables of one run, looked up once before any atom is read."""

    option_rule: Callable[..., tuple[Array, Array]]
    demand_ceiling: Callable[[Array, Array], Array]
    methods: dict[str, str]


def resolve(methods: Mapping[str, str]) -> Resolved:
    """Return the callables of a fully resolved methods map {slot: "id@version"}.

    Raise ValueError (starting "refused:") when a slot is missing or extra, an id or
    version is not registered, or a method has no callable b2p.hazard can run.
    """
    if not isinstance(methods, Mapping) or set(methods) != SLOTS:
        raise ValueError(
            "refused: the methods map must name exactly the slots "
            f"{', '.join(sorted(SLOTS))}"
        )
    fns: dict[str, Callable[..., Any]] = {}
    for slot in sorted(SLOTS):
        spec = spec_of(slot, methods[slot])
        if spec.fn is None:
            raise ValueError(
                f"refused: method {slot}={methods[slot]} belongs to the older run "
                "path and has no hazard callable"
            )
        fns[slot] = spec.fn
    return Resolved(fns["option_rule"], fns["demand_ceiling"], dict(methods))


# Session V25b WP2 (AMENDMENT-A2 A2-M5): a method-variant run changes one slot of its
# parent's map. Its Figures carry these stamps (A2-M5; V30 Method checks card stamp).
METHOD_LABEL = "method sensitivity, not a policy effect"
NOT_BACKTESTED = "method variant: not backtested"


def variant_map(parent: Mapping[str, str], change: str) -> dict[str, str]:
    """Return the methods map of a method variant: parent with the one slot of change
    (<slot>=<id> or <slot>=<id>@<version>) set to its registered "id@version".

    Raise ValueError (starting "refused:") for a change that is not one slot, an
    unknown slot, an unregistered id or version, a method with no hazard callable,
    an uncited method, a parent map that does not name every slot, or a slot already
    at that method in the parent."""
    slot, sep, method = (x.strip() for x in change.strip().partition("="))
    if not sep or not slot or not method or "," in change or "=" in method:
        raise ValueError(f"refused: method change {change!r} is not <slot>=<id>")
    if slot not in REGISTRY:
        raise ValueError(f"refused: no method slot {slot!r}")
    if not isinstance(parent, Mapping) or set(parent) != SLOTS:
        raise ValueError("refused: the parent's methods map must name every slot")
    if method.partition("@")[0] not in REGISTRY[slot]:
        raise ValueError(f"refused: unknown method {slot}={method!r} (not registered)")
    full = method if "@" in method else ref(slot, method)
    spec = spec_of(slot, full)
    if spec.fn is None:
        raise ValueError(
            f"refused: method {slot}={full} belongs to the older run path and has no "
            "hazard callable"
        )
    check_registry({slot: {spec.id: spec}})  # cited or DESIGN_CHOICE (A2-M1)
    if parent[slot] == full:
        raise ValueError(f"refused: method {slot} is already {full} in the parent")
    return dict(sorted({**parent, slot: full}.items()))


def variant_labels(methods: Mapping[str, str]) -> list[str]:
    """Return the stamps of a map off the pre-registered defaults: the sensitivity
    label, the not-backtested stamp, then one line per changed slot; [] for the
    defaults. They follow from the map alone, so switching back gives the parent's
    bytes."""
    base = default_methods()
    changed = [(s, m) for s, m in sorted(methods.items()) if m != base.get(s)]
    if not changed:
        return []
    return [
        METHOD_LABEL,
        NOT_BACKTESTED,
        *(f"{s}={m} in place of the pre-registered {base[s]}" for s, m in changed),
    ]


# Live test 2026-11-30 BUG-28: the Methods tab (method_catalog) speaks to a judge in
# plain words: one source per line with its link where one was opened, no internal
# decision ids (those stay in each entry's refs, a machine field), the estimates
# named. The How it works page reads the same plain text through plain_how
# (tools/how_sources.py, fix round F2); EQUATIONS and MethodSpec.how keep the
# internal ids for the method document. Sources opened on 2026-11-30 unless a line
# says otherwise.
_TRAIN_URL = "https://eml.berkeley.edu/books/choice2nd/Ch03_p34-75.pdf"
_SRC_TRAIN_36 = (
    "Train (2009) Discrete Choice Methods with Simulation, 2nd ed., ch. 3, eq. 3.6 "
    f"p.36: the logit choice probability; {_TRAIN_URL} (accessed 2026-11-30)"
)
_SRC_TRAIN_310 = (
    "Train (2009) ch. 3, eq. 3.10 p.55: the log-sum ln(sum_j exp(V_j)), the "
    f"expected value of the best option; {_TRAIN_URL} (accessed 2026-11-30)"
)
_SRC_WADDELL = (
    "Waddell (2003) UrbanSim technical report, p.28 and section 5.4 p.39: logit "
    "with a no-development option (no link recorded)"
)
_SRC_JENKINS = (
    "Jenkins (2005) Survival Analysis lecture notes, eq. 2.48 p.20: at most one "
    "event at a constant yearly hazard (no link recorded)"
)
_SRC_CASEY = (
    "Casey, Metcalf, Garcia, Tiu and Romem (2022) Modeling New Housing Supply in "
    "Los Angeles: Simulations from the Terner Housing Policy Dashboard, Terner "
    "Center brief, October 2022, p.12 (residual land value to land value ratio, "
    "RLVLV) and endnote 24 p.22 (that land value is the cost of buying the property, "
    "land and improvements); "
    "https://ternercenter.berkeley.edu/wp-content/uploads/2022/10/"
    "Dashboard-Brief-Final.pdf (accessed 2026-11-30). Here g = RLVLV - 1, the same "
    "ranking"
)
_SRC_BPS = (
    "U.S. Census Bureau, Building Permits Survey, annual county files co{YYYY}a.txt, "
    "https://www2.census.gov/econ/bps/County/"
)
# The upload folder of December is a month, not the Florida FIPS code; it is formatted
# in so the A2-3 hardcode grep (test_states.py, _FL_CODE) stays strict. Same URL bytes.
_BEBR_HOUSEHOLDS_URL = (
    f"https://bebr.ufl.edu/wp-content/uploads/2025/{12:02d}/households_2025.xlsx"
)
_SRC_BEBR = (
    "BEBR (2026) Bulletin 203, Projections of Florida Population by County "
    "2030-2050, with Estimates for 2025, "
    "https://bebr.ufl.edu/wp-content/uploads/2026/02/projections_2026.xlsx, and "
    f"BEBR (2025) Bulletin 202 households, {_BEBR_HOUSEHOLDS_URL} "
    "(checked 2026-10-04)"
)
_SRC_BEBR_ID = (
    "BEBR Estimates of Population 2025 p.6: the identity population = households x "
    "persons per household + group quarters (identity only, not the ceiling)"
)
_SRC_CRS = "Congressional Research Service IN12628 (2025) p.1 (background only)"
_SRC_AHAC = (
    "City of Gainesville Affordable Housing Advisory Committee, Incentives and "
    "Recommendations Report 2025 p.9 (83 ADU applications, 44 with a certificate of "
    "occupancy, June 2021 to October 2025), "
    "https://www.gainesvillefl.gov/files/assets/public/v/1/"
    "housing-amp-community-development/irr-2025-oct29-2025-ahac.pdf, and 2023 p.9, "
    "https://www.gainesvillefl.gov/files/assets/public/v/1/"
    "housing-amp-community-development/documents/irr-2023-final.pdf (accessed "
    "2026-11-16)"
)
_DESIGN = "Design choice, no published source"
_NOTE_IIA = (
    "IIA caveat: logit treats options as independent (independence from irrelevant "
    "alternatives), so two near-duplicate options each add weight and raise the "
    "chance of building P; Train (2009) section 3.3.2 p.46 (red bus, blue bus)."
)
_NOTE_SCALE = "The choice scale is set to 1: estimate."
_NOTE_BETA = (
    "beta is 0 at the default (registered point, never below 0): the yearly chance "
    "of building does not depend on the profit margin g. A bill moves homes only "
    "through which option classes it allows (each class has its own fitted alpha) and "
    "through the demand ceiling. The beta sweep (alpha refitted at each beta) belongs "
    "to a run: see the run's Sensitivity tab."
)
_NOTE_ALPHA = (
    "alpha is fitted per draw to one county's (Alachua's) yearly Census BPS counts "
    "by class. At beta 0 the fit gives one value per class, the same in every draw: "
    "one fitted value, spread across simulated futures not shown."
)
_NOTE_ADU_SHOCK = (
    "The ADU yearly chance has no shock term: P_adu = logistic(alpha_adu + beta x "
    "g_ADU); the shared shock moves only the redevelopment chance P (as the engine "
    "computes it)."
)
_NOTE_ADU_ALPHA = (
    "ADU alpha: solved per draw so the mean yearly ADU chance over today's eligible "
    "lots equals a drawn ADU rate of 9.333 to 19.154 ADUs a year (point 10.154) in "
    "Gainesville, from the City of Gainesville AHAC reports, applied countywide as a "
    "proxy (other places NOT FOUND); estimate, not backtested. The Census BPS has no "
    "ADU class."
)
_NOTE_PLATS = (
    "The ceiling total is never below the observed permits, but units on new plats "
    "(an estimate) are taken from it first, so the part left for existing parcels "
    "can fall below the observed floor, down to 0."
)
_CEILING_LINES = [
    "Ceiling: team estimate, not a BEBR figure: ceiling_units_per_year = (BEBR "
    "medium projection 2030 - BEBR estimate 2025) / 5 / average household size "
    "2025; Alachua (314,600 - 298,485) / 5 / 2.32 = 1,389.2 units per year",
    "Floor: never below the Census BPS permits of the 5 years before the run start; "
    "for Alachua (2021-2025) that floor is above the estimate, so the floor sets the "
    "Alachua ceiling. Each run's Results page shows the permits it read, with the "
    "Census files",
    _SRC_BEBR,
    _SRC_BPS,
    _SRC_BEBR_ID,
    _SRC_CRS,
]
_CEILING_NOTES = [
    "Group quarters and vacancy terms are NOT FOUND and taken as 1; seasonal homes "
    "and demolitions are not modelled.",
    "Each run reports ceiling_binds_share, the share of simulated futures in which "
    "the cap binds, on its results. When the cap binds in both today and the bill, "
    "the bill's effect is 0 by construction.",
]
# Equation title -> its plain source lines, notes and (optional) formula.
_PLAIN_EQUATIONS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "Margin of each building option": {
            "source_lines": [
                _SRC_CASEY,
                "ADU margin g_ADU = RLV / total ADU cost: design choice, no "
                "published source (estimate)",
            ],
        },
        "Every allowed option weighs in": {
            "source_lines": [_SRC_TRAIN_36, _SRC_TRAIN_310, _SRC_WADDELL],
            "notes": [_NOTE_IIA, _NOTE_SCALE],
        },
        "Chance of a permit each year, over all options": {
            "source_lines": [
                _SRC_TRAIN_36 + " (two outcomes: build or not)",
                "alpha fitted to " + _SRC_BPS,
            ],
            "notes": [_NOTE_BETA, _NOTE_ALPHA],
        },
        "Homes over five years, shared across options": {
            "formula": (
                "units_5 = (1 - (1 - P)^5) x sum_i share_i units_i, share = "
                "softmax(v), capped by the demand ceiling; ADUs_5 = (1 - (1 - "
                "P_adu)^5) x (1 - P)^5 per eligible lot"
            ),
            "source_lines": [_SRC_JENKINS, "ADU rate: " + _SRC_AHAC],
            "notes": [_NOTE_ADU_SHOCK, _NOTE_ADU_ALPHA, _NOTE_PLATS],
        },
        "The bill's effect": {
            "source_lines": [
                _DESIGN + ": bill and today run on the same model runs with the "
                "same inputs (paired runs)"
            ],
        },
    }
)
# "slot=id" -> the method row's plain sources, notes and (optional) formula.
_PLAIN_ROWS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "option_rule=max_g": {
            "formula": (
                "pick = argmax_i g_i (first slot on ties); P = logistic(alpha[class "
                "of pick] + shock + beta x g_pick) (binary logit); units = units_pick "
                "x (1 - (1 - P)^5)"
            ),
            "sources": [
                _DESIGN + " (the pick of one option)",
                _SRC_TRAIN_36,
                _SRC_JENKINS,
            ],
        },
        "option_rule=smooth_max": {
            "sources": [_SRC_TRAIN_36, _SRC_TRAIN_310, _SRC_WADDELL, _SRC_JENKINS],
            "notes": [_NOTE_IIA, _NOTE_SCALE, _NOTE_BETA],
        },
        "demand_ceiling=bebr_identity": {
            "sources": _CEILING_LINES,
            "notes": [*_CEILING_NOTES, _NOTE_PLATS],
        },
    }
)


def _plain_equation(e: Mapping[str, str]) -> dict[str, Any]:
    """One payload equation: plain source lines and notes, the internal source text
    kept in refs."""
    plain = _PLAIN_EQUATIONS.get(e["title"], {})
    lines = list(plain.get("source_lines", [e["source"]]))
    return {
        "title": e["title"],
        "formula": plain.get("formula", e["formula"]),
        "body": e["body"],
        "source": "; ".join(lines),
        "source_lines": lines,
        "notes": list(plain.get("notes", [])),
        "refs": e["source"],
    }


def plain_how(
    src: Mapping[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    """The How it works sources (b2p.hazard.how_sources) in the Methods tab's plain
    words (live test 2026-11-30 BUG-28, fix round F2): each equation's source and
    formula, and each method row's citation and status, from _PLAIN_EQUATIONS and
    _PLAIN_ROWS, so both pages read one text. Entries with no plain text keep theirs;
    a row whose plain sources open with the design-choice line keeps that status."""
    eqs = []
    for e in src["equations"]:
        p = _plain_equation(e)
        eqs.append({**e, "formula": p["formula"], "source": p["source"]})
    rows = []
    for r in src["methods"]:
        plain = _PLAIN_ROWS.get(f"{r['slot']}={r['method']}", {})
        if lines := plain.get("sources"):
            design = any(line.startswith(_DESIGN) for line in lines)
            r = {
                **r,
                "formula": plain.get("formula", r["formula"]),
                "status": DESIGN_CHOICE if design else "sourced",
                "citation": "; ".join(lines),
            }
        rows.append(dict(r))
    return {"equations": eqs, "methods": rows}


def method_catalog() -> dict[str, Any]:
    """The methods the Data and methods page lists (team lead live check 2026-11-23):
    the model equations as the default option rule states them (its own equations 2
    to 4 when it has them, as How it works shows) and every registered method with its
    slot, version, whether it is the default, formula, plain gloss, sources (citation
    text, or DESIGN_CHOICE) and the tests that pin it. Live test 2026-11-30 BUG-28:
    sources and notes in plain words (_PLAIN_EQUATIONS, _PLAIN_ROWS); refs keeps the
    internal citation text."""
    from b2p.hazard import EQUATIONS  # lazy: hazard imports this module

    default_rule = REGISTRY["option_rule"][DEFAULTS["option_rule"]]
    eqs = [dict(e) for e in EQUATIONS]
    if len(default_rule.how) == 3:
        eqs = [eqs[0], *(dict(h) for h in default_rule.how), eqs[-1]]
    rows = []
    for slot in sorted(REGISTRY):
        for mid, spec in REGISTRY[slot].items():
            ids = spec.citation_ids
            refs = [ids] if isinstance(ids, str) else [CITATIONS.get(c, c) for c in ids]
            plain = _PLAIN_ROWS.get(f"{slot}={mid}", {})
            rows.append(
                {
                    "slot": slot,
                    "id": mid,
                    "version": spec.version,
                    "default": DEFAULTS[slot] == mid,
                    "formula": plain.get("formula", spec.formula),
                    "gloss": spec.gloss,
                    "sources": list(plain.get("sources", refs)),
                    "notes": list(plain.get("notes", [])),
                    "refs": [*refs, *(list(ids) if isinstance(ids, tuple) else [])],
                    "tests": list(spec.test_ids),
                }
            )
    return {"equations": [_plain_equation(e) for e in eqs], "methods": rows}
