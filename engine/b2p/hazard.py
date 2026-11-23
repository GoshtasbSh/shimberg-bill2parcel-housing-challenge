"""This module is the hazard evaluator (ARCH-11, D-1.1, D-4.5): evaluate(atoms, U,
overrides) turns atoms and draws into expected five-year units per row, class and
draw, and is the one function a job, a slider and the inspector call.

Session V17 made it. Per atom and draw each building option gets a margin g, the
option rule of b2p.methods gives the annual hazard P = logistic(alpha + shock + beta
x g) and the five-year units, ADUs are a separate class that competes with
redevelopment on the same lot (D-1.41), and the demand ceiling caps the five-year
sum (D-1.14). alpha and beta are inputs: planted until V20 fits them.

Margin (team lead, 2026-11-11): a redevelopment option reads g = RLV / acquisition
- 1 (AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and fn 24),
computed as (RLV - acquisition) / acquisition. An ADU has no acquisition (the lot
keeps its house), so g_ADU = RLV / total ADU cost: design choice, no published
source, `estimate` (D-1.41 labels the ADU response estimate, not backtested).

Session V18 added the interval settle (ARCH-12, D-1.2), the registry-axis monotonicity
gate (ARCH-12b, A2-M7) and the chunk contract (D-4.1: fixed blocks of 4,096 atoms by
global index, block sums merged in block order).
"""

import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt
from scipy.special import expit  # type: ignore[import-untyped]

from b2p import methods as registry
from b2p.draws import DrawFrame, RentSplit, cap_factor
from b2p.histograms import NFIN, FinanceTerms, financed_cols, financed_g
from b2p.methods import Resolved, five_year
from b2p.options import (
    BPS_CLASSES,
    COST_GROUPS,
    R_DEV_CLASSES,
    cost_group_index,
    spec,
)

Array = npt.NDArray[Any]

# The outcome classes of the redevelopment hazard, D-1.1: the four BPS classes.
CLASSES: tuple[str, ...] = BPS_CLASSES
ADU_GROUP = COST_GROUPS.index("adu")
ADU_MARGIN_LABEL = (
    "g_ADU = RLV / total ADU cost: design choice, no published source (estimate)"
)
# The registry box axes (D-1.2, FI-3): every drawn input evaluate reads. G_AXES are
# the assumption-set keys that enter g through Draws.from_frame (cost per group from
# the three hard-cost keys and the soft share, the rent premium, the cap rate, k = 1
# + builder margin, the interest rate, loan-to-cost and the wind multiplier);
# Z_AXES enter z = alpha + shock + beta x g beside g. alpha is planted until V20
# draws it (D-1.3), so it is not an axis yet. validation/protocol.yaml lists
# exactly these (test_protocol.py).
G_AXES: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "hard_cost_scale_1_to_4_units",
    "hard_cost_scale_5_plus_units",
    "soft_cost_share",
    "builder_margin",
    "cap_rate",
    "interest_rate",
    "loan_to_cost",
    "rent_premium_new_build",
    "wind_insurance_multiplier",
)
Z_AXES: tuple[str, ...] = ("beta", "shock")
# V18 WP2 (ARCH-12b, FI-3): the evaluator input each registry axis moves, with the
# cost groups it scales (b2p.draws: cost = hard x (1 + soft) over its set value per
# group, premium = (1 + key) / (1 + value), k = 1 + margin; each increasing in its
# key). G_FIELDS are the evaluator's g inputs in the order of Bounds.signs.
G_FIELDS: tuple[str, ...] = ("cost", "k", "rate", "ltc", "premium", "wind", "cap_rate")
_ALL_GROUPS = tuple(range(len(COST_GROUPS)))
# V21 WP2 (lead decision "For-sale stack in simulation"): with the fixed for-sale
# keys, these axes move rental slots only; a for-sale slot reads the fixed values.
RENTAL_ONLY_AXES: frozenset[str] = frozenset({"soft_cost_share", "builder_margin"})
AXIS_FIELDS: dict[str, tuple[str, tuple[int, ...]]] = {
    "hard_cost_per_sqft": ("cost", (COST_GROUPS.index("adu"),)),
    "hard_cost_scale_1_to_4_units": ("cost", (COST_GROUPS.index("classes_1_4"),)),
    "hard_cost_scale_5_plus_units": ("cost", (COST_GROUPS.index("class_5plus"),)),
    "soft_cost_share": ("cost", _ALL_GROUPS),
    "builder_margin": ("k", ()),
    "cap_rate": ("cap_rate", ()),
    "interest_rate": ("rate", ()),
    "loan_to_cost": ("ltc", ()),
    "rent_premium_new_build": ("premium", ()),
    "wind_insurance_multiplier": ("wind", ()),
    "beta": ("beta", ()),
    "shock": ("shock", ()),
}
# Binary axes, tested as steps (ARCH-12b): fee presence (Overrides fee_per_unit 0 or
# not). The school switch ARCH-12b names is NOT FOUND in the evaluator's inputs.
STEP_AXES: tuple[str, ...] = ("fee_presence",)
_MONO = "engine/tests/test_monotone.py::"
# Every axis and step with the monotonicity test that covers it. An axis without
# one blocks the settle (ARCH-12b); test_monotone.py checks this map.
MONOTONE_TESTS: dict[str, str] = {
    **{a: f"{_MONO}test_g_is_monotone_along_every_registry_axis[{a}-synthetic]"
       for a in G_AXES},
    **{a: f"{_MONO}test_z_is_monotone_along_beta_and_shock[{a}]" for a in Z_AXES},
    "fee_presence": f"{_MONO}test_fee_presence_is_a_binary_step_that_never_raises_g",
}  # fmt: skip
# The model in five equations, as evaluate computes them: the How it works page
# reads them through how_sources (tools/how_sources.py writes the app copy; D6,
# lead decision "V17 app feature gate" option (a)). Each cites its source or the
# design-choice label; no value is written here.
EQUATIONS: tuple[dict[str, str], ...] = (
    {
        "title": "Margin of each building option",
        "formula": "g = RLV / acquisition - 1",
        "body": (
            "Residual land value of the option over what the lot costs to buy. An "
            "ADU keeps the house, so it reads g_ADU = RLV / total ADU cost."
        ),
        "source": (
            "AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and "
            f"fn 24 (team lead, 2026-11-11). ADU margin: {ADU_MARGIN_LABEL}"
        ),
    },
    {
        "title": "One option per lot in each simulated future",
        "formula": "pick = argmax g over the allowed options (first option on ties)",
        "body": (
            "Each lot builds at most one option: the one with the best margin in "
            "that future. Options are never summed."
        ),
        "source": "D-1.1 option rule (max_g): design choice, no published source",
    },
    {
        "title": "Chance of a permit each year",
        "formula": "P = logistic(alpha[county, class] + shock + beta x g)",
        "body": (
            "A yearly hazard per BPS class (1, 2, 3-4, 5+ units). alpha and beta "
            "are planted until session V20 fits them to Census Building Permits "
            "Survey counts; beta is never below 0."
        ),
        "source": (
            "D-1.1, D-1.39; A1-5a row 3: Train (2009) Discrete Choice Methods with "
            "Simulation, eq. 3.6 p.36"
        ),
    },
    {
        "title": "Homes over five years",
        "formula": "units_5 = units x (1 - (1 - P)^5), capped by the demand ceiling",
        "body": (
            "A lot develops at most once at a constant yearly chance. ADUs are their "
            "own class, (1 - (1 - P_adu)^5) x (1 - P)^5, and never enter the "
            "permit sum or the ceiling."
        ),
        "source": (
            "D-1.1, D-1.14, D-1.41; A1-5a row 4: Jenkins (2005) Survival Analysis "
            "notes, eq. 2.48 p.20"
        ),
    },
    {
        "title": "The bill's effect",
        "formula": "effect = homes(bill) - homes(today)",
        "body": (
            "Bill minus today on the same model runs with the same inputs, so the "
            "difference is not run-to-run noise."
        ),
        "source": "D-1.1 (bill effect on the same model runs), D-4.5",
    },
)
# D-4.1, D-4.5: atoms are read in blocks of this many, in atom order (the block
# contract under fractional P is V18's). The draws of a block are read in tiles of
# _TILE_DRAWS; a speed setting only, every value is the same at any tile size.
ATOM_CHUNK = 4096
_TILE_DRAWS = 16
# V21 WP1 FIX2: threads per block for the draw tiles; a speed setting only (every
# value is the same at any count). Four leaves cores for the API and the store.
EVAL_THREADS = min(4, os.cpu_count() or 1)


class Adu(NamedTuple):
    """The ADU option per atom (D-1.41): fin (A, NFIN) (b2p.histograms.FIN_COLUMNS),
    the loan's carry factor and loan-to-value cap (A,), and valid (A,), True where
    the lot may add an ADU. One ADU per lot, valued by rent capitalisation."""

    fin: Array
    carry: Array
    cap: Array
    valid: Array


class RDevTerms(NamedTuple):
    """Developer-provided parking on the hazard path (V21 WP2, D-1.43, benchmark 4):
    per atom and slot the local spaces per unit before r_dev (base), the fees and
    the review cost (USD), and dep, True where the slot's parking depends on r_dev
    (base below the class high); per slot the cost per space (cps) and the r_dev
    class index into R_DEV_CLASSES (rcls); the same for the ADU option. A dependent
    slot's other cost is (fees + units x max(max(base, r), 0) x cps) + review at the
    draw's r, the pipeline's operation order (b2p.rdev._price)."""

    base: Array
    fees: Array
    review: Array
    dep: Array
    cps: Array
    rcls: Array
    adu_base: Array
    adu_fees: Array
    adu_review: Array
    adu_dep: Array
    adu_cps: float
    adu_rcls: int
    adu_units: Array | None = None  # (A,) ADU units per lot; None reads 1

    def take(self, idx: Array) -> "RDevTerms":
        """The terms of the atoms at idx."""
        return self._replace(
            base=np.asarray(self.base)[idx], fees=np.asarray(self.fees)[idx],
            review=np.asarray(self.review)[idx], dep=np.asarray(self.dep)[idx],
            adu_base=np.asarray(self.adu_base)[idx],
            adu_fees=np.asarray(self.adu_fees)[idx],
            adu_review=np.asarray(self.adu_review)[idx],
            adu_dep=np.asarray(self.adu_dep)[idx],
            adu_units=None if self.adu_units is None
            else np.asarray(self.adu_units)[idx],
        )  # fmt: skip

    def dependent(self) -> Array:
        """Per atom: True when any slot or its ADU option depends on r_dev."""
        dep = np.asarray(self.dep, bool).any(axis=1)
        return np.asarray(dep | np.asarray(self.adu_dep, bool), dtype=bool)


@dataclass(frozen=True, eq=False)
class Atoms:
    """A atoms with K redevelopment option slots each (ARCH-11). An atom stands for
    `parcels` lots with the same numbers.

    row (A,) is the output row of each atom (a county, scenario and side, or a geo
    cell), sorted, below n_rows; county (A,) indexes the county axis of the draws'
    alpha and shock; millage (A,) is total_millage in mills (D-1.36). Per option
    slot, in the fixed option order that breaks ties (D-1.1): fin (A, K, NFIN) holds
    value, hard, other, floor (the acquisition), flood and wind insurance in USD
    (b2p.histograms.FIN_COLUMNS, the numbers financed_g reads); carry (A, K) the
    loan's alpha = 0.5 x (months + 2) / 12 and cap (A, K) its loan-to-value cap
    (D-1.17); units (A, K); cls (A, K) the index into CLASSES; group (A, K) the
    index into b2p.options.COST_GROUPS; for_sale (A, K) True where the option is
    valued for sale (D-1.44: value multiplier 1); valid (A, K) False for an empty
    slot. tau is the loan taxes per loan dollar. adu is the ADU option or None.
    """

    row: Array
    n_rows: int
    county: Array
    parcels: Array
    millage: Array
    fin: Array
    carry: Array
    cap: Array
    units: Array
    cls: Array
    group: Array
    for_sale: Array
    valid: Array
    tau: float
    adu: Adu | None = None
    rdev: RDevTerms | None = None  # V21 WP2: benchmark-4 parking (D-1.43)

    def __post_init__(self) -> None:
        a = np.asarray(self.row).shape[0]
        k = np.asarray(self.valid).shape[1] if np.asarray(self.valid).ndim == 2 else -1
        one = (self.row, self.county, self.parcels, self.millage)
        per_slot = (self.carry, self.cap, self.units, self.cls, self.group,
                    self.for_sale, self.valid)  # fmt: skip
        if (
            k < 0
            or any(np.asarray(x).shape != (a,) for x in one)
            or any(np.asarray(x).shape != (a, k) for x in per_slot)
            or np.asarray(self.fin).shape != (a, k, NFIN)
        ):
            raise ValueError(
                "atoms need one row, county, parcels and millage per atom and one "
                f"value per option slot, with fin (atoms, slots, {NFIN})"
            )
        raw = np.asarray(self.row)
        if raw.dtype.kind not in "iu" or np.asarray(self.county).dtype.kind not in "iu":
            raise ValueError("atom rows and counties must be whole numbers")
        row = raw.astype(np.int64)  # unsigned rows would wrap in np.diff
        if a and (
            row.min() < 0 or row.max() >= self.n_rows or (np.diff(row) < 0).any()
        ):
            raise ValueError(f"atom rows must be sorted and lie in 0..{self.n_rows}")
        parcels = np.asarray(self.parcels, dtype=np.float64)
        if not np.isfinite(parcels).all() or (parcels < 0.0).any():
            raise ValueError("atom parcels must be finite counts of at least 0")
        millage = np.asarray(self.millage, dtype=np.float64)
        if not np.isfinite(millage).all() or (millage < 0.0).any():
            raise ValueError("atom millage must be finite and at least 0")
        ok = np.asarray(self.valid, dtype=bool)
        numbers = (self.fin, self.carry, self.cap, self.units)
        finite = all(np.isfinite(np.asarray(x)[ok]).all() for x in numbers)
        if not (finite and np.isfinite(self.millage).all() and np.isfinite(self.tau)):
            raise ValueError("atoms must hold finite numbers in every valid slot")
        if (np.asarray(self.fin)[..., 3][ok] <= 0.0).any():
            raise ValueError(
                "refused: a redevelopment option needs an acquisition above 0 "
                "(g = RLV / acquisition - 1)"
            )
        cls, group = np.asarray(self.cls)[ok], np.asarray(self.group)[ok]
        if cls.size and (cls.min() < 0 or cls.max() >= len(CLASSES)):
            raise ValueError(f"an option's class must index {CLASSES}")
        if group.size and (group.min() < 0 or group.max() >= len(COST_GROUPS)):
            raise ValueError(f"an option's cost group must index {COST_GROUPS}")
        if self.adu is not None:
            d = self.adu
            if np.asarray(d.fin).shape != (a, NFIN) or any(
                np.asarray(x).shape != (a,) for x in (d.carry, d.cap, d.valid)
            ):
                raise ValueError("the ADU option needs one fin row per atom")
            v = np.asarray(d.valid, dtype=bool)
            f = np.asarray(d.fin, dtype=np.float64)[v]
            terms = (
                f,
                np.asarray(d.carry, np.float64)[v],
                np.asarray(d.cap, np.float64)[v],
            )
            if not all(np.isfinite(x).all() for x in terms):
                raise ValueError(
                    "a valid ADU option needs finite fin, carry and loan-to-value cap"
                )
            if (f[:, 1:3] < 0.0).any() or (f[:, 1] + f[:, 2] <= 0.0).any():
                raise ValueError(
                    "refused: a valid ADU option needs hard and other cost of at "
                    "least 0 and a total above 0 (g_ADU = RLV / total ADU cost)"
                )
        if self.rdev is not None:
            r = self.rdev
            if (
                any(
                    np.asarray(x).shape != (a, k)
                    for x in (r.base, r.fees, r.review, r.dep)
                )
                or any(
                    np.asarray(x).shape != (a,)
                    for x in (r.adu_base, r.adu_fees, r.adu_review, r.adu_dep)
                )
                or np.asarray(r.cps).shape != (k,)
                or np.asarray(r.rcls).shape != (k,)
            ):
                raise ValueError("r_dev terms need one value per atom and slot")
            if self.adu is None and np.asarray(r.adu_dep).any():
                raise ValueError("r_dev ADU terms need the ADU option")

    @property
    def size(self) -> int:
        """The number of atoms."""
        return int(np.asarray(self.row).shape[0])


@dataclass(frozen=True, eq=False)
class Draws:
    """U: one value per draw of everything evaluate reads (n draws).

    cost (n, len(COST_GROUPS)) scales hard and soft cost per group; premium (n,) is
    the rent premium ratio, cap_rate (n,) the drawn cap rate and cap0 the default
    one (an atom's value multiplier is premium x cap_factor(cap0, cap_rate, its
    millage), D-1.36); k = 1 + builder margin, rate, ltc and wind (n,) are the
    finance draws (D-1.17 to D-1.19). alpha (n, counties, len(CLASSES)) is the
    hazard intercept, shock (n, counties) the county, region and state shock of
    the draw, which persists over the five years (D-1.1, FI-8), beta (n,) the
    slope (>= 0, D-1.39) and alpha_adu (n, counties) the ADU intercept (D-1.41).
    """

    cost: Array
    premium: Array
    cap_rate: Array
    cap0: float
    k: Array
    rate: Array
    ltc: Array
    wind: Array
    alpha: Array
    shock: Array
    beta: Array
    alpha_adu: Array
    # V21 WP2 (D-1.43): r_dev (n, len(R_DEV_CLASSES)) spaces per unit per class,
    # from the one comonotone column-14 uniform; None when the run has no r_dev.
    r_dev: Array | None = None
    # V21 WP2 (lead decision "For-sale stack in simulation"): a for-sale slot's cost
    # multiplier (n, len(COST_GROUPS)) and its 1 + fixed margin (b2p.draws
    # FOR_SALE_KEYS); None: every slot reads cost and k.
    cost_fs: Array | None = None
    k_fs: float | None = None

    def __post_init__(self) -> None:
        n = np.asarray(self.beta).shape[0] if np.asarray(self.beta).ndim == 1 else -1
        per_draw = (self.premium, self.cap_rate, self.k, self.rate, self.ltc, self.wind)
        if n < 1 or any(np.asarray(x).shape != (n,) for x in per_draw):
            raise ValueError("draws need one value per draw, and at least one draw")
        if np.asarray(self.cost).shape != (n, len(COST_GROUPS)):
            raise ValueError(f"cost must have shape ({n}, {len(COST_GROUPS)})")
        alpha, shock = np.asarray(self.alpha), np.asarray(self.shock)
        if (
            alpha.ndim != 3
            or alpha.shape[0] != n
            or alpha.shape[2] != len(CLASSES)
            or shock.shape != alpha.shape[:2]
            or np.asarray(self.alpha_adu).shape != alpha.shape[:2]
        ):
            raise ValueError(
                f"alpha must have shape ({n}, counties, {len(CLASSES)}), shock and "
                f"alpha_adu ({n}, counties)"
            )
        finite = (self.cost, *per_draw, self.shock, self.beta, np.float64(self.cap0))
        if not all(np.isfinite(x).all() for x in finite):
            raise ValueError("draws must be finite numbers")
        if np.isnan(alpha).any() or np.isnan(self.alpha_adu).any():
            raise ValueError("alpha must not be NaN")
        if (np.asarray(self.beta) < 0.0).any():
            raise ValueError("beta must not be negative (D-1.39)")
        if not (np.asarray(self.cap_rate) > 0.0).all() or not self.cap0 > 0.0:
            raise ValueError("the drawn and the default cap rate must be above 0")
        if not (np.asarray(self.k) > 0.0).all() or (np.asarray(self.ltc) > 1.0).any():
            raise ValueError("finance k must be above 0 and loan-to-cost at most 1")
        if self.r_dev is not None:
            r = np.asarray(self.r_dev)
            if r.shape != (n, len(R_DEV_CLASSES)) or not np.isfinite(r).all():
                raise ValueError(
                    f"r_dev must be finite with shape ({n}, {len(R_DEV_CLASSES)})"
                )
        if (self.cost_fs is None) != (self.k_fs is None):
            raise ValueError("cost_fs and k_fs come together (the for-sale stack)")
        if self.cost_fs is not None:
            c = np.asarray(self.cost_fs)
            if c.shape != (n, len(COST_GROUPS)) or not np.isfinite(c).all():
                raise ValueError(f"cost_fs must be finite with shape ({n}, groups)")
            k_fs = float(self.k_fs)  # type: ignore[arg-type]
            if not (np.isfinite(k_fs) and k_fs > 0.0):
                raise ValueError("k_fs (1 + the for-sale margin) must be above 0")

    @property
    def n(self) -> int:
        """The number of draws."""
        return int(np.asarray(self.beta).shape[0])

    @classmethod
    def from_frame(
        cls,
        frame: DrawFrame,
        terms: FinanceTerms,
        alpha: Any,
        beta: Any,
        shock: Any = None,
        alpha_adu: Any = None,
    ) -> "Draws":
        """Return the Draws of a b2p.draws.DrawFrame and a run's FinanceTerms.
        alpha (counties, classes) or per draw, beta a number or per draw; shock
        None is 0; alpha_adu None is -inf (no ADU response)."""
        n = int(np.asarray(frame.rent_mult).shape[0])
        split = frame.rent_split()
        if isinstance(split, RentSplit):
            premium, cap_rate, cap0 = split.premium, split.cap, split.cap0
        else:  # a frame by hand: one value multiplier at every millage
            premium, cap_rate, cap0 = split, np.ones(n), 1.0
        cost = np.asarray(frame.cost_mult, dtype=np.float64)
        if cost.ndim == 1:
            cost = np.repeat(cost[:, None], len(COST_GROUPS), axis=1)
        f = frame.finance()
        cost_fs, k_fs = frame.cost_mult_for_sale, frame.margin_k_for_sale
        sale_k0 = terms.sale_k0()  # V21 WP2: the k0_of value _agree_fin reads
        if k_fs is None and f is None and sale_k0 is not None:
            # deterministic terms, as simulate._for_sale_of: the frame's own cost
            # and the terms' for-sale margin
            cost_fs, k_fs = cost, sale_k0
        elif k_fs is not None and sale_k0 is not None and k_fs != sale_k0:
            raise ValueError(
                f"the frame's for-sale margin {k_fs} differs from the run's "
                f"for-sale margin {sale_k0} (FinanceTerms.k0_of)"
            )
        a = np.asarray(alpha, dtype=np.float64)
        a = np.broadcast_to(a, (n, *a.shape[-2:]))
        zero = np.zeros(a.shape[:2])
        return cls(
            cost=cost,
            premium=np.asarray(premium, dtype=np.float64),
            cap_rate=np.asarray(cap_rate, dtype=np.float64),
            cap0=float(cap0),
            k=np.full(n, terms.k0) if f is None else f.k,
            rate=np.full(n, terms.rate0) if f is None else f.rate,
            ltc=np.full(n, terms.ltc0) if f is None else f.ltc,
            wind=np.full(n, terms.w0) if f is None or f.wind is None else f.wind,
            alpha=a,
            shock=zero if shock is None else np.broadcast_to(shock, zero.shape),
            beta=np.broadcast_to(np.asarray(beta, dtype=np.float64), (n,)),
            alpha_adu=(
                zero - np.inf
                if alpha_adu is None
                else np.broadcast_to(alpha_adu, zero.shape)
            ),
            cost_fs=cost_fs,
            k_fs=k_fs,
        )


class Overrides(NamedTuple):
    """What a slider changes (D-3.2, D-4.5); every value is recomputed per draw from
    the atoms' components, never by an incremental change. cost_scale multiplies
    every cost multiplier and rent_scale every rent-capitalised value multiplier;
    fee_per_unit x fee_multiplier (USD per unit) is added to each option's other
    cost, so it enters g through the total cost and the residual (x k)."""

    cost_scale: float = 1.0
    rent_scale: float = 1.0
    fee_per_unit: float = 0.0
    fee_multiplier: float = 1.0


NO_OVERRIDES = Overrides()


class Evaluated(NamedTuple):
    """evaluate's result. units (rows, len(CLASSES), n) is the expected five-year
    redevelopment units per row, BPS class and draw, after the demand ceiling;
    uncapped (rows, n) their sum over classes before it; adu (rows, n) the expected
    five-year ADUs, never part of the BPS sum or the ceiling (D-1.41). V23: when
    evaluate is given sub rows, sub_units (n_sub, n) holds each sub row's units summed
    over classes before the ceiling and sub_adu (n_sub, n) its ADUs, from the same
    pass (A2-10 place rollup, D-4.4 geo-cell outputs); None otherwise."""

    units: Array
    uncapped: Array
    adu: Array
    sub_units: Array | None = None
    sub_adu: Array | None = None


def _checked(overrides: Overrides | None) -> Overrides:
    ov = NO_OVERRIDES if overrides is None else overrides
    if not all(np.isfinite(x) for x in ov) or ov.cost_scale <= 0 or ov.rent_scale < 0:
        raise ValueError(f"overrides must be finite with a cost scale above 0: {ov}")
    return ov


def _rent(u: Draws, t: slice, millage: Array, ov: Overrides) -> tuple[Array, Array]:
    """Return (value multiplier r, cap factor q) per draw of t and atom, (d, m)."""
    q = cap_factor(u.cap0, u.cap_rate[t, None], millage[None, :])
    return u.premium[t, None] * q * ov.rent_scale, q


def margins(atoms: Atoms, u: Draws, overrides: Overrides | None = None) -> Array:
    """Return g per draw, atom and option slot, shape (n, A, K): RLV / acquisition
    - 1 (NaN in an invalid slot). The inspector and the tests read it; evaluate
    computes the same numbers block by block."""
    ov = _checked(overrides)
    out = np.full((u.n, atoms.size, np.asarray(atoms.valid).shape[1]), np.nan)
    if out.shape[2] == 0:
        return out
    for lo in range(0, atoms.size, ATOM_CHUNK):
        block = _Block(atoms, slice(lo, lo + ATOM_CHUNK), ov)
        for dlo in range(0, u.n, _TILE_DRAWS):
            t = slice(dlo, dlo + _TILE_DRAWS)
            g = block.g(u, t, ov, _rent(u, t, block.millage, ov))
            out[t, block.at] = np.where(block.valid[None], g, np.nan)
    return out


def adu_margins(atoms: Atoms, u: Draws, overrides: Overrides | None = None) -> Array:
    """Return g_ADU per draw and atom, shape (n, A): the ADU's financed residual
    over its total cost, exactly as evaluate computes it (_adu_g with the block's
    rents and r_dev terms); NaN where the lot has no ADU option. The ADU alpha root
    reads it (V21 WP2, D-1.41)."""
    ov = _checked(overrides)
    out = np.full((u.n, atoms.size), np.nan)
    d = atoms.adu
    if d is None:
        return out
    valid = np.asarray(d.valid, dtype=bool)
    for lo in range(0, atoms.size, ATOM_CHUNK):
        at = slice(lo, lo + ATOM_CHUNK)
        v = valid[at]
        if not v.any():
            continue
        block = _Block(atoms, at, ov)
        for dlo in range(0, u.n, _TILE_DRAWS):
            t = slice(dlo, dlo + _TILE_DRAWS)
            rq = _rent(u, t, block.millage, ov)
            ga = _adu_g(d, at, v, block.tau, u, t, ov, rq, atoms.rdev)
            out[t, at] = np.where(v[None], ga, np.nan)
    return out


def _cited(ids: tuple[str, ...] | str) -> str:
    return "; ".join(registry.CITATIONS[c] for c in ids)


def equations() -> list[dict[str, str]]:
    """The model's five equations as How it works and the method doc show them (V30
    fresh e2e F5): EQUATIONS, with equations 2 to 4 (choice, yearly chance, five-year
    homes) taken from the default option rule's registry entry when it names its own
    (b2p.methods MethodSpec.how), so the page follows the registered default."""
    rid, version = registry.default_methods()["option_rule"].split("@")
    spec = registry.REGISTRY["option_rule"].get(rid)
    out = [dict(e) for e in EQUATIONS]
    if spec is not None and spec.version == version and spec.how:
        out[1:4] = [dict(e) for e in spec.how]
    return out


def how_sources() -> dict[str, list[dict[str, Any]]]:
    """Return the How it works sources: equations() and one row per registry entry
    (slot, method, version, status, default, backtested, citation, formula, gloss).
    status is "sourced" or the design-choice label; backtested is False for every
    entry until session V26 registers the pass rule (validation/protocol.yaml)."""
    defaults = registry.default_methods()
    rows: list[dict[str, Any]] = []
    for slot, entries in registry.REGISTRY.items():
        for entry in entries.values():
            design = entry.citation_ids == registry.DESIGN_CHOICE
            rows.append(
                {
                    "slot": slot,
                    "method": entry.id,
                    "version": entry.version,
                    "status": registry.DESIGN_CHOICE if design else "sourced",
                    "default": defaults[slot] == f"{entry.id}@{entry.version}",
                    "backtested": False,
                    "citation": "" if design else _cited(entry.citation_ids),
                    "formula": entry.formula,
                    "gloss": entry.gloss,
                }
            )
    return {"equations": equations(), "methods": rows}


# The parcel inspector (ARCH-11, retires p_profit): one atom per option row of a lot.
_INSPECT_ADU = "adu"


def lot_atoms(
    terms: FinanceTerms,
    options: Sequence[str],
    fin: Any,
    millage: Any,
    for_sale: Any,
    units: Any,
) -> Atoms:
    """Return one atom per option row of a lot, each with one slot (the ADU row as
    the atom's ADU option): fin (rows, NFIN) as b2p.atoms reads a run's files,
    millage the row's effective millage, for_sale its valuation path. A row the
    model cannot read (a number not finite, millage below 0, a redevelopment
    option with no acquisition above 0, an ADU with no cost above 0) is not valid;
    the inspector reports it as NaN. The loan terms are the run's (carry, loan cap
    and tau; tau not finite reads 0, as b2p.atoms.keyed_atoms reads it)."""
    names = [str(o) for o in options]
    a = len(names)
    f = np.asarray(fin, dtype=np.float64)
    if f.shape != (a, NFIN):
        raise ValueError(f"the inspector needs one fin row of {NFIN} per option")
    m = np.asarray(millage, dtype=np.float64).reshape(a)
    sale = np.asarray(for_sale, dtype=bool).reshape(a)
    n_units = np.asarray(units, dtype=np.float64).reshape(a)
    is_adu = np.array([o == _INSPECT_ADU for o in names], dtype=bool)
    m_ok = np.isfinite(m) & (m >= 0.0)
    ok = np.isfinite(f).all(axis=1) & m_ok & np.isfinite(n_units)
    redev = ok & ~is_adu & (f[:, 3] > 0.0)
    adu = ok & is_adu & (f[:, 1] >= 0.0) & (f[:, 2] >= 0.0) & (f[:, 1] + f[:, 2] > 0.0)
    cls = np.array(
        [
            0 if a_ else CLASSES.index(str(spec(o).bps_class))
            for o, a_ in zip(names, is_adu, strict=True)
        ],
        dtype=np.int64,
    )
    group = np.array([cost_group_index(o) for o in names], dtype=np.int64)
    carry = np.array([terms.alpha[o] for o in names], dtype=np.float64)
    cap = np.array([terms.cap[o] for o in names], dtype=np.float64)
    tau = float(terms.tau) if np.isfinite(terms.tau) else 0.0
    clean = np.where(redev[:, None] | adu[:, None], f, 0.0)
    return Atoms(
        row=np.zeros(a, dtype=np.int64),
        n_rows=1,
        county=np.zeros(a, dtype=np.int64),
        parcels=np.ones(a),
        millage=np.where(m_ok, m, 0.0),
        fin=np.where(redev[:, None], clean, 0.0)[:, None, :],
        carry=carry[:, None],
        cap=cap[:, None],
        units=np.where(redev, n_units, 0.0)[:, None],
        cls=cls[:, None],
        group=group[:, None],
        for_sale=(sale & redev)[:, None],
        valid=redev[:, None],
        tau=tau,
        adu=Adu(np.where(adu[:, None], clean, 0.0), carry, cap, adu),
    )


def inspect_lot(
    frame: DrawFrame,
    terms: FinanceTerms,
    options: Sequence[str],
    fin: Any,
    millage: Any,
    for_sale: Any,
    overrides: Overrides | None = None,
) -> Array:
    """Return, per option row of one lot, the share of the run's draws in which its
    margin g is at least 0 (NaN for a row the model cannot read; lot_atoms).

    The parcel inspector (ARCH-11): g comes from the blocks evaluate reads (margins
    for a redevelopment option, RLV / acquisition - 1; the ADU margin RLV / total
    ADU cost, D-1.41), at the frame's own draws and the overrides. It replaces the
    break-even p_profit of b2p.simulate and gives the same shares on financed rows
    (test_inspect.py). alpha and beta are never read here: until V20 fits them they
    are planted, and the inspector shows no hazard probability made of them."""
    names = [str(o) for o in options]
    atoms = lot_atoms(terms, names, fin, millage, for_sale, np.ones(len(names)))
    out = np.full(atoms.size, np.nan)
    if atoms.size == 0:
        return out
    u = Draws.from_frame(frame, terms, np.zeros((1, len(CLASSES))), 0.0)
    ov = _checked(overrides)
    valid = np.asarray(atoms.valid)[:, 0]
    if valid.any():
        g = margins(atoms, u, ov)[:, valid, 0]
        out[valid] = (g >= 0.0).sum(axis=0) / u.n
    assert atoms.adu is not None  # noqa: S101 (lot_atoms sets it)
    for i in np.flatnonzero(np.asarray(atoms.adu.valid)):
        at = slice(int(i), int(i) + 1)
        whole = slice(0, u.n)
        rq = _rent(u, whole, np.asarray(atoms.millage)[at], ov)
        try:
            g_adu = _adu_g(
                atoms.adu, at, np.ones(1, bool), atoms.tau, u, whole, ov, rq, atoms.rdev
            )
        except ValueError:  # no total ADU cost above 0 at some draw: no margin
            continue
        out[i] = (g_adu[:, 0] >= 0.0).sum() / u.n
    return out


class _Block:
    """One block of atoms, with every array evaluate reads per draw tile."""

    def __init__(self, atoms: Atoms, at: Any, ov: Overrides) -> None:
        self.at = at
        self.millage = np.asarray(atoms.millage, dtype=np.float64)[at]
        self.county = np.asarray(atoms.county, dtype=np.int64)[at]
        self.valid = np.asarray(atoms.valid, dtype=bool)[at]
        units = np.asarray(atoms.units, dtype=np.float64)[at]
        self.units = np.where(self.valid, units, 0.0)  # an invalid slot adds nothing
        self.cls = np.where(self.valid, np.asarray(atoms.cls, dtype=np.int64)[at], 0)
        self.group = np.where(self.valid, np.asarray(atoms.group, np.int64)[at], 0)
        self.for_sale = np.asarray(atoms.for_sale, dtype=bool)[at]
        fin = np.where(self.valid[:, :, None], np.asarray(atoms.fin, np.float64)[at], 0)
        fee = ov.fee_per_unit * ov.fee_multiplier
        if fee != 0.0:
            fin[:, :, 2] += fee * self.units
        self.fin = fin[None]
        # V20-hazperf (C): each fin column once as its own contiguous (1, m, K) array,
        # so the per-tile financed residual reads them unstrided (same values)
        self.fin_cols = tuple(
            np.ascontiguousarray(fin[None, :, :, j]) for j in range(fin.shape[-1])
        )
        self.acq = np.where(self.valid, fin[:, :, 3], 1.0)[None]
        self.carry = np.where(self.valid, np.asarray(atoms.carry, np.float64)[at], 0)
        self.cap = np.where(self.valid, np.asarray(atoms.cap, np.float64)[at], 0)
        self.tau = float(atoms.tau)
        self.fee = fee
        # V21 WP2 (D-1.43): the block's r_dev terms, only when a slot depends on r
        self.rdev = None
        if atoms.rdev is not None and np.asarray(atoms.rdev.dep, bool)[at].any():
            rd = atoms.rdev.take(at)
            self.rdev = rd
            # read once per block, not per tile (V21 WP2, performance)
            self.rd_rcls = np.asarray(rd.rcls, dtype=np.int64)
            self.rd_base = np.asarray(rd.base, np.float64)[None]
            self.rd_cps = np.asarray(rd.cps, dtype=np.float64)[None, None, :]
            self.rd_fees = np.asarray(rd.fees, np.float64)[None]
            self.rd_review = np.asarray(rd.review, np.float64)[None]
            self.rd_keep = ~np.asarray(rd.dep, bool)[None]
            self.rd_stored = np.ascontiguousarray(fin[None, :, :, 2])
        self.all_rent = not self.for_sale.any()
        self.any_sale = bool((self.for_sale & self.valid).any())
        self.invalid = ~self.valid
        self.some_invalid = bool(self.invalid.any())

    def g(self, u: Draws, t: slice, ov: Overrides, rq: tuple[Array, Array]) -> Array:
        """Return g of the block's option slots at the draws of t, (d, m, K): the
        financed residual minus the acquisition (histograms.financed_g, the one
        expression every financed number of the engine uses) over the acquisition;
        -inf in an invalid slot."""
        r, q = rq
        if self.all_rent:
            r3, q3 = r[:, :, None], q[:, :, None]
        else:
            sale = self.for_sale[None]
            r3 = np.where(sale, 1.0, r[:, :, None])
            q3 = np.where(sale, 1.0, q[:, :, None])
        c = u.cost[t][:, self.group]
        k = u.k[t, None, None]
        if u.cost_fs is not None and self.any_sale:
            # V21 WP2: a for-sale slot reads the fixed soft share and margin
            sale = self.for_sale[None]
            c = np.where(sale, np.asarray(u.cost_fs)[t][:, self.group], c)
            k = np.where(sale, float(u.k_fs or 1.0), k)
        if ov.cost_scale != 1.0:
            c = c * ov.cost_scale
        other = None if self.rdev is None else self._rdev_other(u, t)
        fc = self.fin_cols  # V20-hazperf (C): financed_g on contiguous columns
        s = financed_cols(
            fc[0], fc[1], fc[2] if other is None else other, fc[3],
            fc[4] if len(fc) > 4 else None, fc[5] if len(fc) > 5 else None,
            self.carry[None], self.cap[None], self.tau, c, r3,
            k, u.rate[t, None, None], u.ltc[t, None, None], q3,
            u.wind[t, None, None],
        )  # fmt: skip
        s /= self.acq
        if self.some_invalid:
            s[:, self.invalid] = -np.inf
        return s

    def _rdev_other(self, u: Draws, t: slice) -> Array:
        """The other cost (fin column 2) per draw of t, (d, m, K): a dependent slot's
        re-priced at the draw's r_dev in the pipeline's operation order (b2p.rdev.
        _price: (fees + units max(max(base, r), 0) cps) + review), the fee override
        added as for every slot; other slots keep their stored numbers. In place on
        one buffer: each step is the same IEEE operation (a x b == b x a, a + b ==
        b + a), so the bits equal the plain expression (V21 WP2, performance)."""
        if u.r_dev is None:
            raise ValueError(
                "refused: the atoms carry r_dev terms (benchmark 4) but the draws "
                "have no r_dev (Draws.r_dev)"
            )
        r = np.asarray(u.r_dev, dtype=np.float64)[t][:, self.rd_rcls][:, None, :]
        return self._rdev_other_at(r)

    def _rdev_other_at(self, r: Array) -> Array:
        """The other cost at r (d, 1, K), the operation order of _rdev_other (one
        body: the per-draw path and the r_dev bounds read the same bits)."""
        o = np.maximum(self.rd_base, r)
        np.maximum(o, 0.0, out=o)
        o *= self.units[None]
        o *= self.rd_cps
        o += self.rd_fees
        o += self.rd_review
        if self.fee != 0.0:
            o += self.fee * self.units[None]
        np.copyto(o, self.rd_stored, where=self.rd_keep)
        return o


def _adu_rdev_other(
    rd: RDevTerms, at: Any, valid: Array, fin: Array, ov: Overrides, u: Draws,
    t: slice,
) -> Array:  # fmt: skip
    """The ADU's other cost per draw of t, (d, m): re-priced at r_dev where its
    parking depends on r (D-1.43), the stored number elsewhere."""
    if u.r_dev is None:
        raise ValueError(
            "refused: the atoms carry r_dev terms (benchmark 4) but the draws have "
            "no r_dev (Draws.r_dev)"
        )
    dep = np.asarray(rd.adu_dep, bool)[at] & valid
    units = (
        np.ones(dep.shape)
        if rd.adu_units is None
        else np.asarray(rd.adu_units, np.float64)[at]
    )
    units = np.where(valid, units, 0.0)
    r = np.asarray(u.r_dev, dtype=np.float64)[t][:, int(rd.adu_rcls)][:, None]
    per_unit = np.maximum(np.asarray(rd.adu_base, np.float64)[at][None], r)
    spaces = units[None] * np.maximum(per_unit, 0.0)
    other = (np.asarray(rd.adu_fees, np.float64)[at][None] + spaces * rd.adu_cps) + (
        np.asarray(rd.adu_review, np.float64)[at][None]
    )
    other = other + ov.fee_per_unit * ov.fee_multiplier
    stored = (fin[:, 2] + ov.fee_per_unit * ov.fee_multiplier)[None]
    return np.where(dep[None], other, stored)


def _adu_g(d: Adu, at: slice, valid: Array, tau: float, u: Draws, t: slice,
           ov: Overrides, rq: tuple[Array, Array],
           rdev: RDevTerms | None = None) -> Array:  # fmt: skip
    """Return g_ADU per draw of t and atom of the block, (d, m): the financed
    residual over the total ADU cost k T + phi x loan (ADU_MARGIN_LABEL); 0 where
    the lot has no ADU option (valid False). Raise ValueError when a valid ADU's
    total cost is not above 0 at some draw (an override or a loan cap on a negative
    value can do that): the margin has no value there, and no NaN is passed on."""
    r, q = rq
    fin = np.where(valid[:, None], np.asarray(d.fin, dtype=np.float64)[at], 0.0)
    carry = np.where(valid, np.asarray(d.carry, dtype=np.float64)[at], 0.0)[None]
    cap = np.where(valid, np.asarray(d.cap, dtype=np.float64)[at], 0.0)[None]
    other = (fin[:, 2] + ov.fee_per_unit * ov.fee_multiplier)[None]
    if rdev is not None and np.asarray(rdev.adu_dep, bool)[at].any():
        other = _adu_rdev_other(rdev, at, valid, fin, ov, u, t)
    k, rate, ltc = u.k[t, None], u.rate[t, None], u.ltc[t, None]
    total = (u.cost[t, ADU_GROUP, None] * ov.cost_scale) * fin[None, :, 1] + other
    value = r * fin[None, :, 0] - (
        q * fin[None, :, 4] + (q * u.wind[t, None]) * fin[None, :, 5]
    )
    phi = carry * rate + tau
    cost = k * total + phi * np.minimum(ltc * total, cap * value)
    bad = ~(cost > 0.0)
    bad &= valid[None, :]
    if bad.any():
        raise ValueError(
            "refused: the total ADU cost is not above 0 for a lot with an ADU option "
            "at these draws and overrides (g_ADU = RLV / total ADU cost)"
        )
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.asarray(np.where(valid[None, :], (value - cost) / cost, 0.0))


# The interval settle (ARCH-12 FA11', D-1.2 as amended 2026-11-15; Session V18 WP1).
# An atom settles when its outcome is the same at every draw: its hazard is P = 1
# (z_min > z*) or P = 0 (z_max < -z*) over the whole box the draws span. z* = max(37,
# ln(5 U_c / SETTLE_ERROR)) per county, U_c the county's units over atoms, so the
# units a P = 0 settle drops sum to at most SETTLE_ERROR per county and draw (P <
# e^-z*, five-year chance < 5 P); at z > 37 the logistic is 1.0 in float64, so a P = 1
# settle adds the dense bytes of that atom. 37 and 1e-13 are design choices of D-1.2
# (no published source). The 150 ms live budget is ARCH-12 and ARCH-16's.
Z_FLOOR = 37.0
SETTLE_ERROR = 1e-13
LIVE_BUDGET_S = 0.150
# FI-3 same-option float guard (ARCH-12): inside the option comparison only, the
# best option's lowest g must clear every other option's highest g by this share of
# the size M of g's terms. A numeric guard, far above rounding (about 1e-15).
_SAME_OPTION_GUARD = 1e-12
# A block skips its settled atoms only when at least this share of them settled;
# below it the block is evaluated whole (a settled P = 1 atom gives the same bytes
# there; a P = 0 one its exact tiny value). A speed setting only (V18 WP3 builder
# timing: the scatter into the block costs more than it saves below about 4 to 5%,
# it pays from 5%); the
# choice depends only on the run's settle, never on the chunk size (D-4.1).
SETTLE_BLOCK_SHARE = 0.05
# Slack in z of the one-draw settle gate (_can_settle): far above the rounding of z
# (about 1e-14 at |z| near 37), so the gate only skips atoms that cannot settle.
_GATE_SLACK = 1e-6
# Outward widening of every interval step (relative, about 8 x 2^-53): a numeric
# guard so that a rounded bound never claims a sign the true bound does not have.
_WIDEN = 2.0**-50

_Iv = tuple[Any, Any]


class Bounds(NamedTuple):
    """Per atom and option slot (A, K): the lowest and highest g over the box of the
    draws (-inf in an invalid slot), and sure, True where the sign of g's partial
    derivative along every axis is certified over the whole box by an interval
    bound (then g_lo and g_hi are g at two corners of the box, exactly the box's
    extremes). scale (A,) is the size M of g's terms (the same-option guard).
    signs (A, K, len(G_FIELDS)) is the certified sign of g along each evaluator
    field: 1, -1, 0 (constant) or 2 (varies), V18 WP2."""

    g_lo: Array
    g_hi: Array
    sure: Array
    scale: Array
    signs: Array


class Settled(NamedTuple):
    """The settle of the atoms (A,): p1 and p0 True where the atom settles at P = 1
    or P = 0, skip where it has no valid option and no ADU (it adds exactly 0),
    best the option slot a P = 1 atom builds; z_star per county; wall_s the settle
    seconds per county shard (ARCH-12: gated per shard)."""

    p1: Array
    p0: Array
    skip: Array
    best: Array
    z_star: Array
    wall_s: dict[int, float]


def _iv(x: Any) -> _Iv:
    return x, x


def _add(a: _Iv, b: _Iv) -> _Iv:
    lo, hi = a[0] + b[0], a[1] + b[1]
    return (
        lo - _WIDEN * (np.abs(a[0]) + np.abs(b[0])),
        hi + _WIDEN * (np.abs(a[1]) + np.abs(b[1])),
    )


def _neg(a: _Iv) -> _Iv:
    return -a[1], -a[0]


def _mul(a: _Iv, b: _Iv) -> _Iv:
    p, q, r, s = a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1]
    lo = np.minimum(np.minimum(p, q), np.minimum(r, s))
    hi = np.maximum(np.maximum(p, q), np.maximum(r, s))
    return lo - _WIDEN * np.abs(lo), hi + _WIDEN * np.abs(hi)


def _sign(a: _Iv) -> Array:
    """1 nondecreasing, -1 nonincreasing, 0 constant, 2 the sign varies."""
    lo, hi = np.asarray(a[0]), np.asarray(a[1])
    out = np.where(lo >= 0.0, 1, np.where(hi <= 0.0, -1, 2))
    return np.asarray(np.where((lo >= 0.0) & (hi <= 0.0), 0, out), dtype=np.int8)


def _join(sa: Array, sb: Array, use_a: Array, use_b: Array) -> Array:
    """The sign of max(A, B) along one axis from the signs of the lines it uses."""
    a = np.where(use_a, sa, 0)
    b = np.where(use_b, sb, 0)
    varies = (a == 2) | (b == 2) | (a * b == -1)
    return np.asarray(np.where(varies, 2, np.where(a != 0, a, b)), dtype=np.int8)


def _rdev_box(b: "_Block", u: Draws) -> tuple[Array, Array, Array] | None:
    """The other cost (fin column 2) of the block's slots at the lowest and highest
    r_dev the draws span, per class (v3/V21-hazfast P1r), and where that interval
    is certified: a dependent slot's cost max(max(base, r), 0) x units x cps +
    fees + review never falls as r rises when units x cps >= 0, so its ends are at
    the ends of r; a slot that does not depend on r keeps its stored number. None
    when the block has no r_dev terms or the draws no r_dev."""
    if b.rdev is None or u.r_dev is None:
        return None
    r = np.asarray(u.r_dev, dtype=np.float64)[:, b.rd_rcls]
    lo = b._rdev_other_at(r.min(axis=0)[None, None, :])[0]
    hi = b._rdev_other_at(r.max(axis=0)[None, None, :])[0]
    ok = b.rd_keep[0] | ((b.units * b.rd_cps[0]) >= 0.0)
    return lo, hi, ok


def _bounds_at(
    atoms: Atoms, u: Draws, ov: Overrides, at: Any, rdev_box: bool = False
) -> Bounds:
    """bounds of the atoms at `at` (a slice or sorted positions). rdev_box (P1r,
    the g_free certificate only) widens a dependent slot's other cost to its
    interval over the draws' r_dev range; g falls in that cost (dA = -(k + phi l),
    dB = -k), so the lowest g reads its high end. A slot whose interval is not
    certified, or whose k + phi l is not positive over the box, is not sure; with
    r_dev terms but draws without r_dev a dependent slot is never sure, so the
    full pass refuses it as before (checker of 3eeab94)."""
    b = _Block(atoms, at, ov)
    fin = b.fin[0]
    box = _rdev_box(b, u) if rdev_box else None
    m = b.valid.shape[0]
    rent = ~b.for_sale
    v, h, o, f, i_f, i_w = (fin[..., j] for j in range(NFIN))
    cost = np.asarray(u.cost, dtype=np.float64)
    c_lo, c_hi = cost.min(axis=0)[b.group], cost.max(axis=0)[b.group]
    k_lo, k_hi = float(u.k.min()), float(u.k.max())
    k_box: _Iv = (k_lo, k_hi)
    if u.cost_fs is not None and b.any_sale:  # V21 WP2: each slot's own stack
        fs = np.asarray(u.cost_fs, dtype=np.float64)
        sale = b.for_sale
        c_lo = np.where(sale, fs.min(axis=0)[b.group], c_lo)
        c_hi = np.where(sale, fs.max(axis=0)[b.group], c_hi)
        kf = float(u.k_fs or 1.0)
        k_box = (np.where(sale, kf, k_lo), np.where(sale, kf, k_hi))
    cs = ov.cost_scale
    c_box = (c_lo * cs, c_hi * cs) if cs != 1.0 else (c_lo, c_hi)
    p0, p1 = float(u.premium.min()), float(u.premium.max())
    s0, s1 = float(u.cap_rate.min()), float(u.cap_rate.max())
    rt_box = (float(u.rate.min()), float(u.rate.max()))
    l_box = (float(u.ltc.min()), float(u.ltc.max()))
    w_box = (float(u.wind.min()), float(u.wind.max()))
    rho = ov.rent_scale
    q_s0 = cap_factor(u.cap0, s0, b.millage)[:, None]  # q falls as the cap rate rises
    q_s1 = cap_factor(u.cap0, s1, b.millage)[:, None]
    q = (np.where(rent, q_s1, 1.0), np.where(rent, q_s0, 1.0))
    pr = (np.where(rent, p0 * rho, 1.0), np.where(rent, p1 * rho, 1.0))
    carry, capv = b.carry, b.cap
    e = _add(_mul(pr, _iv(v)), _neg(_add(_iv(i_f), _mul(w_box, _iv(i_w)))))
    qe = _mul(q, e)
    phi = _add(_mul(_iv(carry), rt_box), _iv(b.tau))
    o_iv: _Iv = _iv(o) if box is None else (box[0], box[1])
    t = _add(_mul(c_box, _iv(h)), o_iv)
    om = _add(_iv(1.0), _neg(_mul(phi, _iv(capv))))
    kpl = _add(k_box, _mul(phi, l_box))
    zero = np.zeros_like(v)
    # Line A (loan-to-cost binds) = qE - (k + phi l) T - F; line B (loan-to-value
    # binds) = qE (1 - phi cap) - k T - F; g = (max(A, B)) / F. D = A - B.
    d = _mul(phi, _add(_mul(qe, _iv(capv)), _neg(_mul(l_box, t))))
    use_a = ~(np.asarray(d[1]) < 0.0)
    use_b = ~(np.asarray(d[0]) > 0.0)
    neg_t = _neg(t)
    qv = _mul(q, _iv(np.where(rent, v, 0.0)))
    partials = (  # axis: (dA, dB); the cap rate's are the sign of q'(s) E, q' < 0
        (_neg(_mul(kpl, _iv(h))), _neg(_mul(k_box, _iv(h)))),
        (neg_t, neg_t),
        (_neg(_mul(_iv(carry), _mul(l_box, t))), _neg(_mul(_iv(carry * capv), qe))),
        (_neg(_mul(phi, t)), _iv(zero)),
        (qv, _mul(qv, om)),
        (_neg(_mul(q, _iv(i_w))), _neg(_mul(_mul(q, _iv(i_w)), om))),
        (
            _neg(_mul(_iv(np.where(rent, 1.0, 0.0)), e)),
            _neg(_mul(_iv(np.where(rent, 1.0, 0.0)), _mul(e, om))),
        ),
    )  # fmt: skip
    signs = [_join(_sign(pa), _sign(pb), use_a, use_b) for pa, pb in partials]
    sure = np.logical_and.reduce([s != 2 for s in signs]) & b.valid
    if box is not None:  # P1r: g falls in the other cost only where k + phi l > 0
        falls = (np.asarray(kpl[0]) > 0.0) & (np.asarray(k_box[0]) > 0.0)
        sure &= box[2] & (b.rd_keep[0] | falls)
    elif rdev_box and b.rdev is not None:  # draws without r_dev: a dependent slot
        sure &= b.rd_keep[0]  # cannot be priced, so it is never certified (refusal)
    down = [s == -1 for s in signs]  # take the high end for the lowest g
    box_c = (c_lo, c_hi)
    boxes: tuple[_Iv, ...] = (box_c, k_box, rt_box, l_box, (p0, p1), w_box, (s0, s1))

    def corner(high: bool) -> Array:
        x = [
            np.where(dn != high, bx[1], bx[0])
            for dn, bx in zip(down, boxes, strict=True)
        ]
        cc, kk, rr, ll, pp, ww, ss = x
        if cs != 1.0:
            cc = cc * cs
        qq = cap_factor(u.cap0, ss, b.millage[:, None])
        r3 = np.where(rent, pp * qq * rho, 1.0)
        q3 = np.where(rent, qq, 1.0)
        f_c = fin
        if box is not None:  # the lowest g at the highest other cost, and back
            f_c = fin.copy()
            f_c[..., 2] = box[0] if high else box[1]
        g = financed_g(f_c, carry, capv, b.tau, cc, r3, kk, rr, ll, q3, ww)
        g /= b.acq[0]
        return np.asarray(np.where(b.valid, g, -np.inf))

    big = np.maximum(np.abs(qe[0]), np.abs(qe[1]))
    big = big + np.maximum(np.abs(kpl[0]), np.abs(kpl[1])) * np.maximum(
        np.abs(t[0]), np.abs(t[1])
    )
    big = (big + np.abs(f)) / np.abs(b.acq[0])
    scale = np.where(b.valid, big, 0.0).max(axis=1) if big.shape[1] else np.zeros(m)
    return Bounds(corner(False), corner(True), sure, scale, np.stack(signs, axis=-1))


def bounds(atoms: Atoms, u: Draws, overrides: Overrides | None = None) -> Bounds:
    """Return the interval bounds of g per atom and option slot over the box the
    draws span (ARCH-12 FA11'). Per slot and per axis (the cost of the slot's
    group, k = 1 + margin, the rate, loan-to-cost, the rent premium, the wind
    multiplier and the cap rate: the evaluator's inputs, each a monotone function
    of its registry keys in validation/protocol.yaml), the sign of the partial
    derivative of g is bounded by interval arithmetic over the whole box, never
    sampled at the centre (TALLY-R2 A08, A13). g = max(A, B) / acquisition of two
    lines; a line the other dominates over the box is dropped. When every sign is
    certified, the corner taken per axis from that sign gives g's lowest and
    highest value in O(d) per option; else sure is False and the atom goes dense.
    The 2^d corner check is a test oracle only (tests/test_settle.py)."""
    return _bounds_at(atoms, u, _checked(overrides), slice(None))


def z_star(atoms: Atoms, counties: int) -> Array:
    """Return z* per county: max(Z_FLOOR, ln(5 U_c / SETTLE_ERROR)), U_c = the sum
    over the county's atoms of parcels x the largest valid option's units."""
    valid = np.asarray(atoms.valid, dtype=bool)
    if valid.shape[1]:
        most = np.where(valid, np.asarray(atoms.units, np.float64), 0.0).max(axis=1)
    else:
        most = np.zeros(atoms.size)
    u_c = np.bincount(
        np.asarray(atoms.county, dtype=np.int64),
        weights=most * np.asarray(atoms.parcels, dtype=np.float64),
        minlength=counties,
    )[:counties]
    with np.errstate(divide="ignore"):
        z = np.log(5.0 * u_c / SETTLE_ERROR)
    return np.asarray(np.maximum(Z_FLOOR, np.where(u_c > 0.0, z, Z_FLOOR)))


# A2-M7 check 7: a method whose Alachua bench wall exceeds the reference by more than
# this factor runs in the job lane only (design choice of A2, no published source).
BENCH_BUDGET = 1.15


def method_lane(wall: float, reference: float) -> str:
    """Return "live" when a method's bench wall is within BENCH_BUDGET x the
    reference method's, else "job" (AMENDMENT-A2 A2-M7 check 7)."""
    return "live" if wall <= BENCH_BUDGET * reference else "job"


def settle_allowed(rule: Any) -> bool:
    """Return True when the ARCH-12 settle may run for this option rule (A2-M7,
    ARCH-12b): it is a registered method with monotone_in_z, its settle is proven
    (the max_g form, V18), and every registry axis and step has a monotonicity
    test in MONOTONE_TESTS. Anything else sends every atom to the dense path."""
    spec = next(
        (s for s in registry.REGISTRY["option_rule"].values() if s.fn is rule), None
    )
    tested = all(a in MONOTONE_TESTS for a in (*G_AXES, *Z_AXES, *STEP_AXES))
    return bool(
        spec is not None and spec.monotone_in_z and rule is registry.max_g and tested
    )


def registry_signs(
    atoms: Atoms, u: Draws, overrides: Overrides | None = None
) -> dict[str, Array]:
    """Return per g axis of the registry (G_AXES) the certified sign of g along it
    per atom and slot (A, K): 1, -1, 0 (constant, or the axis does not enter the
    slot: a cost key of another group), 2 (the sign varies; that slot goes dense).
    Each comes from the atom's own derivative (bounds); the registry sign in
    validation/protocol.yaml is never used here (ARCH-12b: assertion only)."""
    b = bounds(atoms, u, overrides)
    group = np.asarray(atoms.group, dtype=np.int64)
    out: dict[str, Array] = {}
    sale = np.asarray(atoms.for_sale, dtype=bool)
    for axis in G_AXES:
        field, groups = AXIS_FIELDS[axis]
        own = b.signs[..., G_FIELDS.index(field)]
        if field == "cost":
            own = np.where(np.isin(group, groups), own, 0).astype(np.int8)
        if u.cost_fs is not None and axis in RENTAL_ONLY_AXES:
            # V21 WP2: the fixed for-sale stack; soft and margin never enter
            own = np.where(sale, 0, own).astype(np.int8)
        out[axis] = own
    return out


def lane(settle_walls: Sequence[float]) -> str:
    """Return "live" when the settle seconds of the shards a slider touches stay
    within LIVE_BUDGET_S, else "job" (ARCH-12, ARCH-16: never a silent slow path)."""
    return "live" if float(sum(settle_walls)) <= LIVE_BUDGET_S else "job"


def _settle(
    atoms: Atoms, u: Draws, ov: Overrides, rule: Any, gate: bool = True
) -> Settled:
    """The interval settle (below); V21 WP2: an atom whose parking depends on r_dev
    is never settled (its g moves with the draw's r, D-1.43)."""
    st = _settle_core(atoms, u, ov, rule, gate)
    if atoms.rdev is None:
        return st
    dep = atoms.rdev.dependent()
    if not dep.any():
        return st
    return st._replace(p1=st.p1 & ~dep, p0=st.p0 & ~dep, skip=st.skip & ~dep)


def _settle_core(
    atoms: Atoms, u: Draws, ov: Overrides, rule: Any, gate: bool = True
) -> Settled:
    a = atoms.size
    counties = int(np.asarray(u.alpha).shape[1])
    county = np.asarray(atoms.county, dtype=np.int64)
    if county.size and (county.min() < 0 or county.max() >= counties):
        raise ValueError(f"atom counties must index the {counties} counties of alpha")
    zs = z_star(atoms, counties)
    none = np.zeros(a, dtype=bool)
    best = np.zeros(a, dtype=np.int64)
    if not settle_allowed(rule) or a == 0:  # A2-M7: dense unless proven and tested
        return Settled(none, none.copy(), none.copy(), best, zs, {})
    valid = np.asarray(atoms.valid, dtype=bool)
    has_adu = (
        np.zeros(a, dtype=bool)
        if atoms.adu is None
        else np.asarray(atoms.adu.valid, dtype=bool)
    )
    any_valid = valid.any(axis=1) if valid.shape[1] else np.zeros(a, dtype=bool)
    skip = ~any_valid & ~has_adu
    p1, p0 = none.copy(), none.copy()
    walls: dict[int, float] = {}
    if not valid.shape[1]:
        return Settled(p1, p0, skip, best, zs, walls)
    az = np.asarray(u.alpha, np.float64) + np.asarray(u.shock, np.float64)[:, :, None]
    az_lo, az_hi = az.min(axis=0), az.max(axis=0)  # (counties, classes)
    b0, b1 = float(np.min(u.beta)), float(np.max(u.beta))
    cls = np.asarray(atoms.cls, dtype=np.int64)
    for c in np.unique(county):
        t0 = time.perf_counter()
        at = np.flatnonzero((county == c) & any_valid & ~has_adu)
        if at.size and gate:
            at = at[_can_settle(atoms, u, ov, at, az_lo[c], az_hi[c], b0, b1, zs[c])]
        if at.size:
            bd = _bounds_at(atoms, u, ov, at)
            ok = valid[at]
            lo = np.where(ok, bd.g_lo, -np.inf)
            pick = lo.argmax(axis=1)
            row = np.arange(at.size)
            g_lo = lo[row, pick]
            g_hi = np.where(ok, bd.g_hi, -np.inf)[row, pick]
            other = np.where(ok, bd.g_hi, -np.inf)
            other[row, pick] = -np.inf
            same = g_lo - other.max(axis=1) > _SAME_OPTION_GUARD * bd.scale
            sure = (bd.sure | ~ok).all(axis=1)
            k = cls[at, pick]
            z_lo = az_lo[c, k] + np.where(g_lo >= 0.0, b0 * g_lo, b1 * g_lo)
            z_hi = az_hi[c, k] + np.where(g_hi >= 0.0, b1 * g_hi, b0 * g_hi)
            fit = sure & same
            p1[at] = fit & (z_lo > zs[c])
            p0[at] = fit & (z_hi < -zs[c])
            best[at] = pick
        walls[int(c)] = time.perf_counter() - t0
    return Settled(p1, p0, skip, best, zs, walls)


def _can_settle(
    atoms: Atoms, u: Draws, ov: Overrides, at: Array, az_lo: Array, az_hi: Array,
    b0: float, b1: float, zs: float,
) -> Array:  # fmt: skip
    """Return, per atom of at, False where a one-draw bound proves it cannot settle,
    so the interval bounds are skipped for it (V18 perf fix; the verdicts do not
    change). For a settled atom g_lo <= g at draw 0 <= g_hi on its best option,
    and z_lo, z_hi rise with g, so P = 1 needs max over valid slots of az_lo[class]
    + f_lo(g0) > z* and P = 0 needs min of az_hi[class] + f_hi(g0) < -z*; a slack
    of _GATE_SLACK in z keeps rounding on the safe side (more atoms pass)."""
    b = _Block(atoms, at, ov)
    t = slice(0, 1)
    g0 = b.g(u, t, ov, _rent(u, t, b.millage, ov))[0]  # (m, K), -inf if invalid
    ok = b.valid
    cls = b.cls
    with np.errstate(invalid="ignore"):  # beta 0 x g -inf (an invalid slot): masked
        f_lo = np.where(g0 >= 0.0, b0 * g0, b1 * g0)
        f_hi = np.where(g0 >= 0.0, b1 * g0, b0 * g0)
        up = np.where(ok, az_lo[cls] + f_lo, -np.inf).max(axis=1)
        down = np.where(ok, az_hi[cls] + f_hi, np.inf).min(axis=1)
    return np.asarray((up > zs - _GATE_SLACK) | (down < -zs + _GATE_SLACK))


def settle(
    atoms: Atoms,
    u: Draws,
    overrides: Overrides | None = None,
    methods: Resolved | None = None,
    gate: bool = True,
) -> Settled:
    """Return which atoms settle (ARCH-12 FA11', D-1.2): an atom settles only when
    every option sign is certified (bounds), its max-g option is the same over the
    whole box (lowest g of the best clears the highest g of every other option by
    the 1e-12 x M guard, else it is a near tie and goes dense), and z = alpha +
    shock + beta g of that option stays above z* (P = 1) or below -z* (P = 0) over
    the box; mixed signs are evaluated, never settled. Atoms with a valid ADU option
    go dense (their ADU hazard is evaluated, V18 WP1). Only the default option rule
    max_g is settled; any other rule evaluates every atom. Run per county shard."""
    run = registry.resolve(registry.default_methods()) if methods is None else methods
    return _settle(atoms, u, _checked(overrides), run.option_rule, gate)


class BlockSum(NamedTuple):
    """One block's sums (D-4.1): block is its index; rows (r,) the output rows its
    atoms reach, in order; units (r, len(CLASSES), n) and adu (r, n) the block's
    expected five-year units per row before the demand ceiling."""

    block: int
    rows: Array
    units: Array
    adu: Array
    # V23: the sub rows the block's atoms reach, in order, with their units summed
    # over classes (s, n) and ADUs (s, n); None without sub rows
    sub_rows: Array | None = None
    sub_units: Array | None = None
    sub_adu: Array | None = None


def block_bounds(atoms: Atoms) -> Array:
    """The block boundaries (B + 1,): each row's atoms in blocks of ATOM_CHUNK from
    the row's first atom, so a block never holds two rows and two rows with the same
    atoms in the same order sum in the same order, byte for byte (V21 WP2, A2 gate:
    a variant identical to its parent gives delta 0 in every draw)."""
    n = atoms.size
    if n == 0:
        return np.zeros(1, dtype=np.int64)
    row = np.asarray(atoms.row, dtype=np.int64)
    s = np.flatnonzero(np.r_[True, row[1:] != row[:-1]])
    e = np.r_[s[1:], n]
    count = -(-(e - s) // ATOM_CHUNK)
    starts = np.repeat(s, count) + ATOM_CHUNK * (
        np.arange(int(count.sum())) - np.repeat(np.cumsum(count) - count, count)
    )
    return np.asarray(np.r_[starts, n], dtype=np.int64)


def block_count(atoms: Atoms) -> int:
    """The number of blocks the atoms make (block_bounds)."""
    return int(block_bounds(atoms).size - 1)


def _counties_ok(atoms: Atoms, u: Draws) -> None:
    county = np.asarray(atoms.county, dtype=np.int64)
    counties = np.asarray(u.alpha).shape[1]
    if county.size and (county.min() < 0 or county.max() >= counties):
        raise ValueError(f"atom counties must index the {counties} counties of alpha")


def g_free(
    atoms: Atoms, u: Draws, overrides: Overrides | None = None, rule: Any = None
) -> Array | None:
    """Return the atoms (A,) whose g need not be priced per draw, or None (V21 fast
    path, lead decision 2026-11-19 item (2)). Only the max_g rule (settle_allowed):
    an atom with no valid option has P = 0 at every beta, whatever g is. At beta 0
    in every draw, z = alpha + shock + 0 x g of the max-g option: an atom with one
    valid option picks that option in every draw once its g is finite, which the
    box bounds certify (sure on that slot, g_lo and g_hi finite; ARCH-12 FA11'), so
    its P needs no g. An atom whose r_dev moves its g (D-1.43) is always priced.

    The smooth best-hazard rule (methods.smooth_max, team lead 2026-11-19): at beta
    0, v_k = alpha[class_k] + 0 x g_k for every valid option, so an atom whose valid
    options all have a certified finite g needs no g, however many options it has;
    an atom with no valid option has P = 0 at every beta."""
    smooth = rule is registry.smooth_max
    if not (smooth or settle_allowed(rule)) or atoms.size == 0:
        return None
    valid = np.asarray(atoms.valid, dtype=bool)
    if not valid.shape[1]:
        return None
    nv = valid.sum(axis=1)
    free = nv == 0
    if (np.asarray(u.beta) == 0.0).all():
        one = nv >= 1 if smooth else nv == 1
        if atoms.rdev is not None and not smooth:
            one &= ~atoms.rdev.dependent()
        at = np.flatnonzero(one)
        if at.size:
            # P1r (v3/V21-hazfast): under smooth_max an r_dev atom is certified over
            # the draws' r_dev range (its g is never read at beta 0, only checked)
            bd = _bounds_at(atoms, u, _checked(overrides), at, rdev_box=smooth)
            if smooth:
                fin = bd.sure & np.isfinite(bd.g_lo) & np.isfinite(bd.g_hi)
                ok = (fin | ~valid[at]).all(axis=1)
            else:
                slot = valid[at].argmax(axis=1)
                r = np.arange(at.size)
                lo, hi = bd.g_lo[r, slot], bd.g_hi[r, slot]
                ok = bd.sure[r, slot] & np.isfinite(lo) & np.isfinite(hi)
            free[at[ok]] = True
    return free if free.any() else None


def _free_units(
    alpha: Array, shock: Array, county: Array, cls: Array, units: Array, none: Array,
    n_cls: int,
) -> tuple[Array, Array]:  # fmt: skip
    """max_g's (by_class, keep) for g_free atoms at the draws of alpha (d, ...): the
    same operations in the same order, with beta x g = 0 (a finite g at beta 0, or
    no valid option, where P is set to 0 as max_g does). One slot per atom: cls,
    units (units x parcels of the option) and county per atom."""
    d, m = alpha.shape[0], county.size
    z = np.zeros((d, m))  # max_g: g x beta = +-0 here; x + (+-0) = x for x != 0
    z += alpha[np.arange(d)[:, None], county[None, :], cls[None, :]]
    z += shock[:, county]
    p = expit(z, out=z)
    if none.any():
        p[:, none] = 0.0
    five, keep = five_year(p)
    five *= units[None, :]
    by_class = np.zeros((d, m, n_cls))
    pick = np.broadcast_to(cls[None, :, None], (d, m, 1))
    np.put_along_axis(by_class, pick, five[:, :, None], axis=2)
    return by_class, keep


class _FreeSplit:
    """A block's atoms split into the priced ones (a sub-block, g per draw) and the
    g_free ones (_free_units), scattered back in block order per draw tile."""

    def __init__(
        self, atoms: Atoms, ov: Overrides, block: _Block, idx: Array, f_at: Array,
        weighted: Array,
    ) -> None:  # fmt: skip
        self.fpos = np.flatnonzero(f_at)
        self.gpos = np.flatnonzero(~f_at)
        self.m = f_at.size
        self.sub = _Block(atoms, idx[self.gpos], ov) if self.gpos.size else None
        self.w_sub = weighted[self.gpos]
        valid = block.valid[self.fpos]
        slot = valid.argmax(axis=1)
        r = np.arange(self.fpos.size)
        self.f_cls = block.cls[self.fpos][r, slot]
        self.f_units = weighted[self.fpos][r, slot]
        self.f_county = block.county[self.fpos]
        self.f_none = ~valid.any(axis=1)
        # smooth_max: the rule itself runs on the free atoms with g = 0 (beta 0 x a
        # certified finite g is +-0, so v = alpha in the same bytes; invalid slots
        # are masked by valid on both paths)
        self.f_valid = valid
        self.f_cls_k = block.cls[self.fpos]
        self.f_w_k = weighted[self.fpos]
        self.zeros = np.zeros((_TILE_DRAWS, self.fpos.size, valid.shape[1]))

    @staticmethod
    def of(
        atoms: Atoms, ov: Overrides, block: _Block | None, at: Any, full: slice,
        pos: Array | None, free: Array | None, weighted: Array | None,
    ) -> "_FreeSplit | None":  # fmt: skip
        """The split of the block's evaluated atoms, or None (no free mask, or too
        few free atoms: below SETTLE_BLOCK_SHARE the scatter costs more than it
        saves, the V18 WP3 timing, so the block is priced whole; same bytes)."""
        if free is None or block is None or weighted is None:
            return None
        idx = np.arange(full.start, full.stop) if pos is None else np.asarray(at)
        f_at = free[idx]
        if not f_at.any() or f_at.sum() < SETTLE_BLOCK_SHARE * f_at.size:
            return None
        return _FreeSplit(atoms, ov, block, idx, f_at, weighted)

    def tile(
        self, u: Draws, t: slice, ov: Overrides, rq: tuple[Array, Array], rule: Any,
        alpha: Array, shock: Array, beta: Array, d: int,
    ) -> tuple[Array, Array]:  # fmt: skip
        n_cls = len(CLASSES)
        by_class = np.empty((d, self.m, n_cls))
        keep = np.empty((d, self.m))
        if self.sub is not None:
            g = self.sub.g(u, t, ov, (rq[0][:, self.gpos], rq[1][:, self.gpos]))
            bc, kp = rule(
                g, alpha[t], shock[t], beta[t], self.sub.county, self.w_sub,
                self.sub.cls, self.sub.valid,
            )  # fmt: skip
            by_class[:, self.gpos] = bc
            keep[:, self.gpos] = kp
        if rule is registry.smooth_max:
            bc, kp = rule(
                self.zeros[:d], alpha[t], shock[t], beta[t], self.f_county,
                self.f_w_k, self.f_cls_k, self.f_valid,
            )  # fmt: skip
        else:
            bc, kp = _free_units(
                alpha[t], shock[t], self.f_county, self.f_cls, self.f_units,
                self.f_none, n_cls,
            )  # fmt: skip
        by_class[:, self.fpos] = bc
        keep[:, self.fpos] = kp
        return by_class, keep


def _block_sum(
    atoms: Atoms, u: Draws, ov: Overrides, rule: Any, b: int, st: Settled | None,
    bounds: Array, free: Array | None = None, sub: Array | None = None,
) -> BlockSum:  # fmt: skip
    """The sums of block b: every atom of the block, settled ones included at their
    exact value (P = 1: units x parcels of the best option; P = 0 and skip: 0),
    summed per row in atom order the same way every time (D-4.1 items 2-3). free
    (A,) marks the atoms whose g is never priced (g_free): their units are the
    option rule's bytes computed without g. sub (V23), each atom's sub row
    (contiguous runs), adds the per-sub-row sums of the same per-atom values; the
    row sums are computed exactly as without it."""
    n, n_cls = u.n, len(CLASSES)
    full = slice(int(bounds[b]), int(bounds[b + 1]))
    m = full.stop - full.start
    row = np.asarray(atoms.row, dtype=np.int64)[full]
    first = np.flatnonzero(np.r_[True, row[1:] != row[:-1]])
    out_rows = row[first]
    s_first = s_rows = s_units = s_adu = None
    if sub is not None:
        srow = np.asarray(sub, dtype=np.int64)[full]
        s_first = np.flatnonzero(np.r_[True, srow[1:] != srow[:-1]])
        s_rows = srow[s_first]
        s_units = np.zeros((s_rows.size, n))
        s_adu = np.zeros((s_rows.size, n))
    alpha = np.asarray(u.alpha, dtype=np.float64)
    shock = np.asarray(u.shock, dtype=np.float64)
    alpha_adu = np.asarray(u.alpha_adu, dtype=np.float64)
    beta = np.asarray(u.beta, dtype=np.float64)
    weight = np.asarray(atoms.parcels, dtype=np.float64)
    slots = np.asarray(atoms.valid).shape[1]
    units = np.zeros((out_rows.size, n_cls, n))
    adu = np.zeros((out_rows.size, n))
    done = None if st is None else (st.p1 | st.p0 | st.skip)[full]
    if done is not None and done.sum() < SETTLE_BLOCK_SHARE * m:
        done = None  # too few settled atoms: the whole block is evaluated
    if done is None or not done.any():
        at: Any = full
        pos = None  # every atom of the block is evaluated
    else:
        pos = np.flatnonzero(~done)
        at = full.start + pos
    p1 = None
    if st is not None and done is not None and done.any():
        one = np.flatnonzero(st.p1[full])
        if one.size:
            pick = st.best[full][one]
            p1 = (
                one,
                np.asarray(atoms.cls, np.int64)[full][one, pick],
                np.asarray(atoms.units, np.float64)[full][one, pick]
                * weight[full][one],
            )
    has = pos is None or pos.size > 0
    block = _Block(atoms, at, ov) if has else None
    w = weight[at] if has else np.zeros(0)
    weighted = block.units * w[:, None] if block is not None else None
    a_valid = (
        None if atoms.adu is None or not has else np.asarray(atoms.adu.valid, bool)[at]
    )
    fast = _FreeSplit.of(atoms, ov, block, at, full, pos, free, weighted)

    def tile(dlo: int) -> None:  # one draw tile: it writes only its own draws
        t = slice(dlo, dlo + _TILE_DRAWS)
        d = beta[t].size
        keep = None
        rq = None
        if block is not None:
            rq = _rent(u, t, block.millage, ov)
        if slots and block is not None and fast is not None and rq is not None:
            by_class, keep = fast.tile(u, t, ov, rq, rule, alpha, shock, beta, d)
        elif slots and block is not None:
            g = block.g(u, t, ov, rq)  # type: ignore[arg-type]
            by_class, keep = rule(
                g, alpha[t], shock[t], beta[t], block.county, weighted,
                block.cls, block.valid,
            )  # fmt: skip
        if pos is not None:  # settled atoms in place, at their exact value
            whole = np.zeros((d, m, n_cls))
            if keep is not None:
                whole[:, pos] = by_class
            if p1 is not None:
                whole[:, p1[0], p1[1]] = p1[2][None, :]
            by_class = whole
        if slots:
            sums = np.add.reduceat(by_class, first, axis=1)
            units[:, :, t] = sums.transpose(1, 2, 0)
            if s_units is not None and s_first is not None:  # V23: per sub row
                s_units[:, t] = np.add.reduceat(by_class.sum(axis=2), s_first, axis=1).T
        if block is not None and keep is None:  # no redevelopment slot: P_r = 0
            keep = np.ones((d, w.size))
        if (
            atoms.adu is not None
            and a_valid is not None
            and a_valid.any()
            and block is not None
            and rq is not None
            and keep is not None
        ):
            ga = _adu_g(atoms.adu, at, a_valid, block.tau, u, t, ov, rq, atoms.rdev)
            z = alpha_adu[t][:, block.county] + beta[t, None] * ga
            p = np.where(a_valid[None, :], expit(z), 0.0)
            lots = five_year(p)[0]
            lots *= keep
            lots *= w[None, :]
            if pos is not None:
                whole_adu = np.zeros((d, m))
                whole_adu[:, pos] = lots
                lots = whole_adu
            adu[:, t] = np.add.reduceat(lots, first, axis=1).T
            if s_adu is not None and s_first is not None:
                s_adu[:, t] = np.add.reduceat(lots, s_first, axis=1).T

    # V21 WP1 FIX2 (performance): the draw tiles are independent (each reads the
    # block and its own draws and writes its own draw columns), so they run on
    # EVAL_THREADS threads; numpy releases the GIL in the array work, and every
    # value is computed by the same operations as on one thread (bit-identical).
    starts = range(0, n, _TILE_DRAWS)
    if EVAL_THREADS > 1 and len(starts) > 1:
        with ThreadPoolExecutor(min(EVAL_THREADS, len(starts))) as pool:
            for _ in pool.map(tile, starts):
                pass
    else:
        for dlo in starts:
            tile(dlo)
    return BlockSum(b, out_rows, units, adu, s_rows, s_units, s_adu)


def block_sums(
    atoms: Atoms,
    u: Draws,
    overrides: Overrides | None = None,
    *,
    methods: Resolved | None = None,
    settled: Settled | None = None,
    settle: bool = True,
    blocks: range | None = None,
    free: Any = True,
    sub: Array | None = None,
) -> list[BlockSum]:
    """Return the sums of the given blocks (default: every block), one BlockSum per
    block in block order: the work of one chunk (D-4.1: a chunk is whole blocks).
    settled is the run's settle, computed once from the global draw frame so that
    no verdict depends on a chunk; None computes it here (settle True) or settles
    nothing (settle False). merge_blocks adds the sums in block order. free is the
    g_free mask (A,): True computes it here, None or False prices every atom (the
    full pass; the same bytes)."""
    ov = _checked(overrides)
    run = registry.resolve(registry.default_methods()) if methods is None else methods
    _counties_ok(atoms, u)
    st = settled
    if st is None and settle:
        st = _settle(atoms, u, ov, run.option_rule)
    bounds = block_bounds(atoms)
    nb = int(bounds.size - 1)
    todo = range(nb) if blocks is None else blocks
    if len(todo) and (todo[0] < 0 or todo[-1] >= nb or todo.step != 1):
        raise ValueError(f"blocks must be a step-1 range within 0..{nb}")
    mask = g_free(atoms, u, ov, run.option_rule) if free is True else free
    mask = None if mask is None or mask is False else np.asarray(mask, dtype=bool)
    rule_ok = settle_allowed(run.option_rule) or run.option_rule is registry.smooth_max
    if mask is not None and not rule_ok:
        raise ValueError(
            "refused: a free mask (g_free) holds only under the settled max_g option "
            "rule or smooth_max; any other rule prices every atom"
        )
    if mask is not None and mask.shape != (atoms.size,):
        raise ValueError(f"free must be one bool per atom ({atoms.size})")
    return [
        _block_sum(atoms, u, ov, run.option_rule, b, st, bounds, mask, sub)
        for b in todo
    ]


def merge_sub(parts: Sequence[BlockSum], n_sub: int, n: int) -> tuple[Array, Array]:
    """Return (sub_units (n_sub, n), sub_adu (n_sub, n)): the blocks' sub-row sums
    added in block order from zeros (V23), as merge_blocks adds the row sums."""
    units = np.zeros((n_sub, n))
    adu = np.zeros((n_sub, n))
    for p in sorted(parts, key=lambda p: p.block):
        if p.sub_rows is None or p.sub_units is None or p.sub_adu is None:
            raise ValueError("refused: a block sum without its sub-row sums")
        units[p.sub_rows] += p.sub_units
        adu[p.sub_rows] += p.sub_adu
    return units, adu


def check_sub(sub: Array, size: int, n_sub: int) -> Array:
    """Return sub as int64 after checking it (V23): one sub row per atom, each in
    0..n_sub-1, every sub row one contiguous run of atoms (so a block sums it in atom
    order with np.add.reduceat). Raise ValueError otherwise."""
    s = np.asarray(sub, dtype=np.int64)
    if s.shape != (size,):
        raise ValueError(f"sub must hold one sub row per atom ({size}), got {s.shape}")
    if s.size:
        if s.min() < 0 or s.max() >= n_sub:
            raise ValueError(f"sub rows must lie in 0..{n_sub - 1}")
        runs = s[np.flatnonzero(np.r_[True, s[1:] != s[:-1]])]
        if np.unique(runs).size != runs.size:
            raise ValueError("every sub row must be one contiguous run of atoms")
    return s


def merge_blocks(parts: Sequence[BlockSum], n_rows: int, n: int) -> tuple[Array, Array]:
    """Return (units (rows, len(CLASSES), n), adu (rows, n)): the block sums added
    in block order from zeros, whatever order the chunks came in (D-4.1 item 3).
    Raise ValueError unless the blocks are exactly 0, 1, ..., B - 1 once each."""
    order = sorted(parts, key=lambda p: p.block)
    if [p.block for p in order] != list(range(len(order))):
        raise ValueError(
            "refused: the block sums must hold every block 0..B-1 exactly once"
        )
    units = np.zeros((n_rows, len(CLASSES), n))
    adu = np.zeros((n_rows, n))
    for p in order:
        units[p.rows] += p.units
        adu[p.rows] += p.adu
    return units, adu


def evaluate(
    atoms: Atoms,
    u: Draws,
    overrides: Overrides | None = None,
    *,
    ceiling: Array | None = None,
    methods: Resolved | None = None,
    settle: bool = True,
    chunk_blocks: int | None = None,
    fast: bool = True,
    sub: Array | None = None,
    n_sub: int = 0,
) -> Evaluated:
    """Return the expected five-year units per row, class and draw (ARCH-11).

    The one hazard path: a job, a slider and the inspector call it with the same
    atoms and draws, so they give the same bytes (D-4.5). methods (b2p.methods.
    resolve of the run's map) holds the option rule and the demand ceiling,
    looked up once here, before any atom is read; None is the pre-registered
    defaults. ceiling (rows,) is each row's five-year demand ceiling (D-1.14), read
    by the ceiling method: the capped sum keeps each class's share. A row with no
    ceiling passes np.inf. Raise ValueError when the default ceiling method runs
    without ceilings.

    V18 (D-4.1, chunk contract): the atoms are read in fixed blocks of ATOM_CHUNK
    by global index, settled atoms in their block; chunk_blocks (None: every block
    at once) is how many whole blocks one chunk holds. The settle is computed once
    for all chunks, and the block sums are added in block order, so the units are
    byte-identical at any chunk size.

    V21 (lead decision 2026-11-19, item (2)): fast (default True) skips the per-draw
    g of the g_free atoms, computed once here for all chunks; fast=False prices
    every atom. Both give the same bytes (test_v21_fastpath.py).

    V23: sub (atoms,) gives each atom a sub row in 0..n_sub-1 (a geo cell inside its
    row, one contiguous run of atoms each); the result then also holds each sub
    row's units summed over classes before the ceiling and its ADUs, from the same
    per-atom values, and the row outputs are byte-identical to a call without sub.
    """
    ov = _checked(overrides)
    if sub is not None:
        sub = check_sub(sub, atoms.size, n_sub)
    run = registry.resolve(registry.default_methods()) if methods is None else methods
    cap_rule = run.demand_ceiling
    n, rows = u.n, atoms.n_rows
    _counties_ok(atoms, u)
    if chunk_blocks is not None and (
        not isinstance(chunk_blocks, int) or chunk_blocks < 1
    ):
        raise ValueError(f"chunk_blocks must be a whole number >= 1: {chunk_blocks}")
    if ceiling is None:
        if cap_rule is not registry.none:
            raise ValueError(
                "the demand ceiling method needs a five-year ceiling per row"
            )
        limit = np.full(rows, np.inf)
    else:
        limit = np.asarray(ceiling, dtype=np.float64)
        if limit.shape != (rows,) or np.isnan(limit).any() or (limit < 0).any():
            raise ValueError(f"ceiling must be one value >= 0 per row ({rows})")
    st = _settle(atoms, u, ov, run.option_rule) if settle else None
    if st is not None and not (st.p1.any() or st.p0.any() or st.skip.any()):
        st = None  # nothing settled: the exact dense path, no per-block work
    free = g_free(atoms, u, ov, run.option_rule) if fast else None
    nb = block_count(atoms)
    size = nb if chunk_blocks is None else chunk_blocks
    parts: list[BlockSum] = []
    for lo in range(0, nb, max(size, 1)):
        parts += block_sums(
            atoms, u, ov, methods=run, settled=st, settle=False,
            blocks=range(lo, min(lo + size, nb)), free=free, sub=sub,
        )  # fmt: skip
    units, adu = merge_blocks(parts, rows, n)
    s_units = s_adu = None
    if sub is not None:
        s_units, s_adu = merge_sub(parts, n_sub, n)
    if not (np.isfinite(units).all() and np.isfinite(adu).all()):
        raise ValueError(
            "refused: the atoms and draws give a non-finite number of units; "
            "check the atoms' USD values and the draws' multipliers"
        )
    uncapped = units.sum(axis=1)
    capped = cap_rule(uncapped, limit)
    if capped is not uncapped:
        share = np.ones_like(uncapped)
        np.divide(capped, uncapped, out=share, where=uncapped > 0.0)
        units *= share[:, None, :]
    return Evaluated(units, uncapped, adu, s_units, s_adu)


def _block_sum_variants(
    atoms: Atoms, u: Draws, ov: Overrides, rule: Any, b: int, bounds: Array,
    variants: Sequence[tuple[Array, Array]],
) -> list[BlockSum]:  # fmt: skip
    """The dense sums of block b for every (alpha, beta) variant: _block_sum with no
    settle, g priced once per draw tile and each variant read through the same
    option rule (the same operations, so each variant has the bytes of its own
    dense pass). ADUs are not summed (zeros)."""
    n, n_cls = u.n, len(CLASSES)
    full = slice(int(bounds[b]), int(bounds[b + 1]))
    row = np.asarray(atoms.row, dtype=np.int64)[full]
    first = np.flatnonzero(np.r_[True, row[1:] != row[:-1]])
    out_rows = row[first]
    shock = np.asarray(u.shock, dtype=np.float64)
    weight = np.asarray(atoms.parcels, dtype=np.float64)
    slots = np.asarray(atoms.valid).shape[1]
    units = [np.zeros((out_rows.size, n_cls, n)) for _ in variants]
    block = _Block(atoms, full, ov)
    weighted = block.units * weight[full][:, None]
    alphas = [np.asarray(a, dtype=np.float64) for a, _ in variants]
    betas = [np.asarray(be, dtype=np.float64) for _, be in variants]

    def tile(dlo: int) -> None:  # one draw tile: it writes only its own draws
        t = slice(dlo, dlo + _TILE_DRAWS)
        if not slots:
            return
        rq = _rent(u, t, block.millage, ov)
        g = block.g(u, t, ov, rq)
        for v in range(len(variants)):
            by_class, _ = rule(
                g, alphas[v][t], shock[t], betas[v][t], block.county, weighted,
                block.cls, block.valid,
            )  # fmt: skip
            sums = np.add.reduceat(by_class, first, axis=1)
            units[v][:, :, t] = sums.transpose(1, 2, 0)

    starts = range(0, n, _TILE_DRAWS)
    if EVAL_THREADS > 1 and len(starts) > 1:
        with ThreadPoolExecutor(min(EVAL_THREADS, len(starts))) as pool:
            for _ in pool.map(tile, starts):
                pass
    else:
        for dlo in starts:
            tile(dlo)
    adu = np.zeros((out_rows.size, n))
    return [BlockSum(b, out_rows, x, adu) for x in units]


def evaluate_variants(
    atoms: Atoms,
    u: Draws,
    variants: Sequence[tuple[Array, Array]],
    overrides: Overrides | None = None,
    *,
    ceiling: Array | None = None,
    methods: Resolved | None = None,
) -> list[Evaluated]:
    """Return evaluate's units for each (alpha (n, counties, classes), beta (n,))
    variant of u, dense (no settle), with g priced once per draw tile for all of
    them (V21 3b, the beta sweep job; lead decision (a)). Each variant's units and
    uncapped are the bytes of evaluate(settle=False) of that variant, so within
    1e-12 of a settled evaluate; adu is not computed (zeros)."""
    ov = _checked(overrides)
    run = registry.resolve(registry.default_methods()) if methods is None else methods
    cap_rule = run.demand_ceiling
    n, rows = u.n, atoms.n_rows
    _counties_ok(atoms, u)
    for a, be in variants:
        if np.asarray(a).shape != np.asarray(u.alpha).shape or np.asarray(be).shape != (
            n,
        ):
            raise ValueError(
                "each variant needs alpha like u.alpha and one beta per draw"
            )
    if ceiling is None:
        if cap_rule is not registry.none:
            raise ValueError(
                "the demand ceiling method needs a five-year ceiling per row"
            )
        limit = np.full(rows, np.inf)
    else:
        limit = np.asarray(ceiling, dtype=np.float64)
        if limit.shape != (rows,) or np.isnan(limit).any() or (limit < 0).any():
            raise ValueError(f"ceiling must be one value >= 0 per row ({rows})")
    bounds = block_bounds(atoms)
    per_block = [
        _block_sum_variants(atoms, u, ov, run.option_rule, b, bounds, variants)
        for b in range(bounds.size - 1)
    ]
    out: list[Evaluated] = []
    for v in range(len(variants)):
        units, adu = merge_blocks([p[v] for p in per_block], rows, n)
        if not np.isfinite(units).all():
            raise ValueError(
                "refused: the atoms and draws give a non-finite number of units; "
                "check the atoms' USD values and the draws' multipliers"
            )
        uncapped = units.sum(axis=1)
        capped = cap_rule(uncapped, limit)
        if capped is not uncapped:
            share = np.ones_like(uncapped)
            np.divide(capped, uncapped, out=share, where=uncapped > 0.0)
            units *= share[:, None, :]
        out.append(Evaluated(units, uncapped, adu))
    return out


def group_atoms(atoms: Atoms) -> Atoms:
    """Return atoms with every set of identical atoms merged into one whose parcels
    is their sum (an atom is every lot with the same row, county, millage, option
    slots and ADU option). The merged atoms keep the order of first appearance, so
    rows stay sorted. evaluate gives the same units for both within rounding."""
    return group_atoms_keep(atoms, None)[0]


def _groups(key: Array) -> tuple[Array, Array]:
    """Return (index, inverse) of the distinct rows of key: index the first row of
    each group in sorted order, inverse each row's group (V21 WP1 FIX2: one stable
    lexsort over the key columns replaces np.unique over the rows' bytes; equal rows
    (no NaN, -0.0 read as 0.0) form one group either way, and each group's first
    row is its first in the sort)."""
    a = key.shape[0]
    if not a:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    by = np.lexsort(key.T[::-1])
    srt = key[by]
    new = np.empty(a, dtype=bool)
    new[0] = True
    np.any(srt[1:] != srt[:-1], axis=1, out=new[1:])
    inverse = np.empty(a, dtype=np.int64)
    inverse[by] = np.cumsum(new) - 1
    return by[new], inverse


def group_atoms_keep(
    atoms: Atoms, extra: Array | Callable[[Array, Array], Array | None] | None
) -> tuple[Atoms, Array]:
    """Return group_atoms(atoms) and keep, the index of each merged atom's first
    atom in atoms. extra (atoms, e), when given, adds e key columns that evaluate
    never reads (V23: the split cost terms of the atom table), so atoms whose
    extra columns differ never merge and keep's rows carry them exactly. extra may
    instead be a function of the evaluate grouping (index, inverse) that returns
    the extra columns only when they differ inside a group, else None (V23 WP2
    performance: the caller checks in its own order, without the wide copy)."""
    a = atoms.size
    ok = np.asarray(atoms.valid, dtype=bool)

    def slot(x: Array) -> Array:
        return np.where(ok, np.asarray(x, dtype=np.float64), 0.0)

    fin = np.where(ok[:, :, None], np.asarray(atoms.fin, dtype=np.float64), 0.0)
    cols = [
        np.asarray(atoms.row, np.float64)[:, None],
        np.asarray(atoms.county, np.float64)[:, None],
        np.asarray(atoms.millage, np.float64)[:, None],
        fin.reshape(a, fin.shape[1] * NFIN), slot(atoms.carry), slot(atoms.cap),
        slot(atoms.units),
        slot(atoms.cls), slot(atoms.group), slot(atoms.for_sale), ok.astype(np.float64),
    ]  # fmt: skip
    if atoms.adu is not None:
        d = atoms.adu
        v = np.asarray(d.valid, dtype=bool)
        cols += [
            np.where(v[:, None], np.asarray(d.fin, np.float64), 0.0),
            np.where(v, np.asarray(d.carry, np.float64), 0.0)[:, None],
            np.where(v, np.asarray(d.cap, np.float64), 0.0)[:, None],
            v.astype(np.float64)[:, None],
        ]
    if atoms.rdev is not None:  # V21 WP2: parking terms of dependent slots
        rd = atoms.rdev
        dep = np.asarray(rd.dep, dtype=bool)
        adep = np.asarray(rd.adu_dep, dtype=bool)
        cols += [
            dep.astype(np.float64),
            *(np.where(dep, np.asarray(x, np.float64), 0.0)
              for x in (rd.base, rd.fees, rd.review)),
            adep.astype(np.float64)[:, None],
            *(np.where(adep, np.asarray(x, np.float64), 0.0)[:, None]
              for x in (rd.adu_base, rd.adu_fees, rd.adu_review)),
        ]  # fmt: skip
        if rd.adu_units is not None:
            cols.append(
                np.where(adep, np.asarray(rd.adu_units, np.float64), 0.0)[:, None]
            )
    key = np.ascontiguousarray(np.concatenate(cols, axis=1) + 0.0)  # -0.0 -> 0.0
    index, inverse = _groups(key)
    if callable(extra):
        wide = extra(index, inverse)
        if wide is not None:
            index, inverse = _groups(
                np.ascontiguousarray(
                    np.concatenate(
                        [key, np.asarray(wide, np.float64).reshape(a, -1) + 0.0],
                        axis=1,
                    )
                )
            )
    elif extra is not None:
        # V23 (performance): group on the evaluate key first; the extra columns
        # split a group only when they differ inside it (checked exactly), so the
        # wider sort runs only then and the result is the same either way
        x = np.ascontiguousarray(
            np.asarray(extra, dtype=np.float64).reshape(a, -1) + 0.0
        )
        if a and not np.array_equal(x, x[index[inverse]]):
            index, inverse = _groups(
                np.ascontiguousarray(np.concatenate([key, x], axis=1))
            )
    order = np.argsort(index, kind="stable")
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    keep = index[order]
    parcels = np.bincount(
        rank[inverse.reshape(-1)],
        weights=np.asarray(atoms.parcels, dtype=np.float64),
        minlength=keep.size,
    )
    adu = atoms.adu
    grouped = Atoms(
        row=np.asarray(atoms.row)[keep],
        n_rows=atoms.n_rows,
        county=np.asarray(atoms.county)[keep],
        parcels=parcels,
        millage=np.asarray(atoms.millage)[keep],
        fin=np.asarray(atoms.fin)[keep],
        carry=np.asarray(atoms.carry)[keep],
        cap=np.asarray(atoms.cap)[keep],
        units=np.asarray(atoms.units)[keep],
        cls=np.asarray(atoms.cls)[keep],
        group=np.asarray(atoms.group)[keep],
        for_sale=np.asarray(atoms.for_sale)[keep],
        valid=ok[keep],
        tau=atoms.tau,
        adu=None
        if adu is None
        else Adu(
            np.asarray(adu.fin)[keep],
            np.asarray(adu.carry)[keep],
            np.asarray(adu.cap)[keep],
            np.asarray(adu.valid)[keep],
        ),
        rdev=None if atoms.rdev is None else atoms.rdev.take(keep),
    )
    return grouped, keep
