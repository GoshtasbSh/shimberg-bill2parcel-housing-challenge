"""Independent scalar equations from the permitted V16 design excerpts.

D-1.1/1.2/1.13/1.14/1.41 and model-five-steps; A2-M7/M10.
MNL: Train (2009), eq. 3.6 p.36; Waddell (2003), section 5.4 p.39.
VERIFIED 2026-10-18 by A1-5a row 3; original sources not opened here.
All scalar inputs are caller supplied; no state data, engine or registry access.
"""

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import product


def _finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


def _nonnegative(value: float, name: str) -> float:
    if _finite(value, name) < 0:
        raise ValueError(f"{name} must be nonnegative")
    return value


def _positive(value: float, name: str) -> float:
    if _finite(value, name) <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _probability(value: float) -> float:
    if not 0 <= _finite(value, "probability") <= 1:
        raise ValueError("probability must be in [0, 1]")
    return value


def sigmoid(z: float) -> float:
    """Overflow-safe annual hazard; extended endpoints support zero/full fits."""
    if math.isnan(z):
        raise ValueError("logit cannot be NaN")
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    exponential = math.exp(z)
    return exponential / (1 + exponential)


def margin_g(
    residual_land_value: float, acquisition: float, total_cost: float
) -> float:
    """D-1.1: surplus divided by total construction/development cost."""
    _finite(residual_land_value, "residual land value")
    _nonnegative(acquisition, "acquisition")
    return (residual_land_value - acquisition) / _positive(total_cost, "total cost")


def for_sale_value(area: float, price_per_sqft: float) -> float:
    """D-1.13 and part A: single-family/townhouse for-sale valuation."""
    return _nonnegative(area, "area") * _nonnegative(price_per_sqft, "price")


def capitalized_value(annual_noi: float, capitalization_factor: float) -> float:
    """Caller supplies net income (insurance deducted) and corrected cap factor.

    Full millage correction lives outside the permitted rows; do not invent it.
    """
    return _finite(annual_noi, "NOI") / _positive(capitalization_factor, "cap factor")


def pro_forma(
    value: float,
    *,
    hard_cost: float,
    soft_share: float,
    cost_multiplier: float,
    fees: float,
    parking: float,
    review: float,
    carry: float,
    loan_closing_taxes: float,
    builder_margin: float,
    acquisition: float,
) -> dict[str, float]:
    """Part A/D-1.2, corrected by supplied D-1.17 instruction: carry outside k.

    k scales hard+soft, fees, parking and review; carry and loan closing taxes
    are added afterward. Taxes are supplied nonnegative amounts (D-1.17 cites
    s.201.08(1)(b), s.199.133(1)); no tax rates computed here. Annual insurance
    is deducted in caller's NOI, never charged again as a capital cost.
    """
    _finite(value, "value")
    components = [fees, parking, review]
    for component in components:
        _nonnegative(component, "cost component")
    hard = (
        _nonnegative(hard_cost, "hard cost")
        * (1 + _nonnegative(soft_share, "soft share"))
        * _positive(cost_multiplier, "cost multiplier")
    )
    margin_bearing_cost = math.fsum([hard, *components]) * (
        1 + _nonnegative(builder_margin, "builder margin")
    )
    total = math.fsum(
        [
            margin_bearing_cost,
            _nonnegative(carry, "carry"),
            _nonnegative(loan_closing_taxes, "loan closing taxes"),
        ]
    )
    residual = value - total
    return {
        "total_cost": total,
        "residual_land_value": residual,
        "margin_g": margin_g(residual, acquisition, total),
    }


def bps_class(units: int) -> str:
    if type(units) is not int or units < 1:
        raise ValueError("redevelopment units must be a positive integer")
    if units < 3:
        return str(units)
    return "3-4" if units < 5 else "5+"


@dataclass(frozen=True)
class Option:
    """One redevelopment option. ADU probabilities enter separately."""

    g: float
    units: int
    alpha: float

    def __post_init__(self) -> None:
        _finite(self.g, "g")
        bps_class(self.units)
        if math.isnan(self.alpha):
            raise ValueError("alpha cannot be NaN")


def five_year_probability(p: float) -> float:
    """D-1.1: constant annual hazard, at most one development in five years."""
    _probability(p)
    return 1.0 if p == 1 else -math.expm1(5 * math.log1p(-p))


def adu_units(adu_probability: float, redevelopment_probability: float) -> float:
    """D-1.41: ADU succeeds only on a lot retaining its house all five years."""
    _probability(redevelopment_probability)
    return five_year_probability(adu_probability) * (1 - redevelopment_probability) ** 5


def mnl_probabilities(utilities: Sequence[float]) -> tuple[tuple[float, ...], float]:
    """Train eq.3.6 / Waddell section 5.4; outside utility normalized to zero.

    Returns building-option probabilities and separate no-development mass.
    Finite logits required; log-sum-exp shift prevents exponential overflow.
    """
    for utility in utilities:
        _finite(utility, "MNL utility")
    shift = max([0.0, *utilities])
    weights = [math.exp(utility - shift) for utility in utilities]
    outside = math.exp(-shift)
    denominator = math.fsum([outside, *weights])
    return tuple(weight / denominator for weight in weights), outside / denominator


def evaluate(
    options: Sequence[Option],
    beta: float,
    *,
    shock: float = 0,
    adu_probability: float = 0,
    method: str = "max_g",
) -> dict:
    """One lot/draw; alpha must correspond to method and selected BPS class.

    Shocks persist five years. No uncertainty sampling, shrinkage, or refit reuse.
    MNL expected units = sum(u_i*p_i) * sum(q**year for year in 0..4),
    where q is outside mass. This avoids conditioning on tiny redevelopment mass.
    """
    _nonnegative(beta, "beta")
    _finite(shock, "shock")
    _probability(adu_probability)
    if method == "mnl":
        probabilities, outside = mnl_probabilities(
            [option.alpha + shock + beta * option.g for option in options]
        )
        annual_units = math.fsum(
            option.units * probability
            for option, probability in zip(options, probabilities, strict=True)
        )
        return {
            "mnl_option_probabilities": list(probabilities),
            "mnl_no_development_probability": outside,
            "mnl_redevelopment_probability": min(1.0, math.fsum(probabilities)),
            "mnl_five_year_redevelopment_units": annual_units
            * math.fsum(outside**year for year in range(5)),
            "mnl_five_year_house_retention_probability": outside**5,
            "mnl_five_year_adu_units": five_year_probability(adu_probability)
            * outside**5,
        }
    if method != "max_g":
        raise ValueError("unknown option rule")
    index = max(range(len(options)), key=lambda i: options[i].g) if options else -1
    picked = options[index] if index >= 0 else None
    p = sigmoid(picked.alpha + shock + beta * picked.g) if picked else 0.0
    return {
        "annual_hazard": p,
        "max_g_option_index": index,
        "max_g_option_class": bps_class(picked.units) if picked else "none",
        "max_g_option_units": picked.units if picked else 0,
        "max_g_option_probability": [
            p if i == index else 0 for i in range(len(options))
        ],
        "five_year_redevelopment_units": picked.units * five_year_probability(p)
        if picked
        else 0,
        "five_year_adu_units": adu_units(adu_probability, p),
    }


def vacancy_rate(
    occupied: float,
    vacant: Mapping[str, float],
    *,
    categories: Sequence[str] = ("002", "003", "004", "005"),
) -> float:
    """D-1.14; keys are B25004 suffixes; B25002_002 supplies occupied."""
    _nonnegative(occupied, "occupied")
    if len(set(categories)) != len(categories):
        raise ValueError("duplicate vacancy categories")
    vacancy = math.fsum(_nonnegative(vacant[key], key) for key in categories)
    return vacancy / _positive(occupied + vacancy, "housing denominator")


def annual_ceiling(
    delta_persons: float,
    step_length: float,
    gq_share: float,
    pph: float,
    vacancy: float,
) -> float:
    """D-1.14 population/household identity; L supplied, never assumed five."""
    _finite(delta_persons, "population change")
    _positive(step_length, "projection step")
    _probability(gq_share)
    _positive(pph, "persons per household")
    _probability(vacancy)
    if vacancy == 1:
        raise ValueError("vacancy must be below one")
    return delta_persons / step_length * (1 - gq_share) / pph / (1 - vacancy)


def demand(
    delta_persons: float,
    step_length: float,
    gq_share: float,
    pph: float,
    vacancy: float,
    observed_five_year_totals: Mapping[int, float],
    *,
    origin_year: int,
    proposed_units: float,
) -> dict[str, float]:
    """Floor input values are five-year totals ending in their key year.

    Design gives no annual-to-five-year floor estimator; caller must supply
    vintage-correct, horizon-matched totals. Never read year-t outcome as input.
    """
    annual = annual_ceiling(delta_persons, step_length, gq_share, pph, vacancy)
    _nonnegative(proposed_units, "proposed units")
    floor = max(
        [
            0.0,
            *[
                _nonnegative(value, "observed total")
                for year, value in observed_five_year_totals.items()
                if year < origin_year
            ],
        ]
    )
    ceiling = max(5 * annual, floor)
    return {
        "annual_demand_ceiling": annual,
        "five_year_demand_ceiling": 5 * annual,
        "demand_ceiling_with_observed_floor": ceiling,
        "demand_capped_units": min(proposed_units, ceiling),
    }


def _bounds(bounds: Sequence[float], name: str) -> tuple[float, float]:
    if len(bounds) != 2:
        raise ValueError(f"{name} requires two endpoints")
    lo, hi = (_finite(value, name) for value in bounds)
    if lo > hi:
        raise ValueError(f"{name} endpoints reversed")
    return lo, hi


def box_corners(axes: Mapping[str, Sequence[float]]) -> Iterator[dict[str, float]]:
    """Enumerate every supplied registry axis; no hard-coded drawn-input list.

    Caller owns registry completeness and proof of coordinatewise monotonicity.
    """
    names = list(axes)
    endpoints = [_bounds(axes[name], name) for name in names]
    for values in product(*endpoints):
        yield dict(zip(names, values, strict=True))


def settle_threshold(county_units: float) -> float:
    _nonnegative(county_units, "county units")
    if county_units == 0:
        return 37.0
    return max(37.0, math.log(5) + math.log(county_units) - math.log(1e-13))


def settle_bounds(
    g_corners: Sequence[float],
    alpha_bounds: Sequence[float],
    shock_bounds: Sequence[float],
    beta_bounds: Sequence[float],
    corner_picks: Sequence,
    county_units: float,
) -> dict:
    """D-1.2 box reduction. All corners required; picks identify index/class/units.

    alpha bounds must cover every reachable class. Output mask: -1 -> P=0,
    0 -> dense evaluation, +1 -> P=1. MNL always dense; this is max-g only.
    """
    if not g_corners or len(g_corners) != len(corner_picks):
        raise ValueError("one pick required per corner")
    for g in g_corners:
        _finite(g, "corner g")
    amin, amax = _bounds(alpha_bounds, "alpha")
    smin, smax = _bounds(shock_bounds, "shock")
    blo, bhi = _bounds(beta_bounds, "beta")
    _nonnegative(blo, "beta")
    gmin, gmax = min(g_corners), max(g_corners)
    products = [beta * g for beta in (blo, bhi) for g in (gmin, gmax)]
    zmin, zmax = amin + smin + min(products), amax + smax + max(products)
    threshold = settle_threshold(county_units)
    same_option = all(pick == corner_picks[0] for pick in corner_picks)
    mask = 0
    if same_option:
        if zmin > threshold:
            mask = 1
        elif zmax < -threshold:
            mask = -1
    return {
        "settle_g_min": gmin,
        "settle_g_max": gmax,
        "settle_z_min": zmin,
        "settle_z_max": zmax,
        "settle_z_threshold": threshold,
        "settle_same_option": same_option,
        "settle_mask": mask,
    }


def settled_units(p: float, units: int, mask: int) -> float:
    """Evaluate one redevelopment lot with a previously proven settle mask."""
    _probability(p)
    bps_class(units)
    if mask not in (-1, 0, 1):
        raise ValueError("invalid settlement mask")
    return units * five_year_probability(0 if mask == -1 else 1 if mask == 1 else p)


@dataclass(frozen=True)
class FitAtom:
    """One county/class calibration atom; ADUs/new plats explicitly excluded."""

    g: float
    units: int
    parcels: int
    existing: bool = True
    is_adu: bool = False

    def __post_init__(self) -> None:
        _finite(self.g, "g")
        bps_class(self.units)
        if type(self.parcels) is not int or self.parcels < 0:
            raise ValueError("parcel count must be a nonnegative integer")


def fit_units(
    atoms: Sequence[FitAtom], alpha: float, beta: float, shock: float = 0
) -> float:
    """Unshrunk annual BPS units, for one county/class/parameter draw."""
    _nonnegative(beta, "beta")
    _finite(shock, "shock")
    return math.fsum(
        atom.units * atom.parcels * sigmoid(alpha + shock + beta * atom.g)
        for atom in atoms
        if atom.existing and not atom.is_adu
    )


def fit_alpha(
    atoms: Sequence[FitAtom], target: float, beta: float, shock: float = 0
) -> float:
    """Independent binary-logit monotone bisection; no engine fit reuse.

    MNL intercept refitting is a separate V20 responsibility, not this binary fit.
    """
    _nonnegative(target, "fit target")
    _nonnegative(beta, "beta")
    _finite(shock, "shock")
    capacity = sum(a.units * a.parcels for a in atoms if a.existing and not a.is_adu)
    if target > capacity:
        raise ValueError("fit target exceeds existing-parcel capacity")
    if target == 0:
        return -math.inf
    if target == capacity:
        return math.inf
    lo, hi = -1.0, 1.0
    while fit_units(atoms, lo, beta, shock) > target:
        lo *= 2
    while fit_units(atoms, hi, beta, shock) < target:
        hi *= 2
    # Stop at adjacent floating endpoints, not at an observed-error budget.
    for _ in range(2048):
        middle = (lo + hi) / 2
        if middle in (lo, hi):
            return middle
        current = fit_units(atoms, middle, beta, shock)
        if current == target:
            return middle
        if current < target:
            lo = middle
        else:
            hi = middle
    raise ArithmeticError("binary calibration did not converge")


def state_sum(counties: Mapping[str, Sequence[float]]) -> list[float]:
    """A2-M7: exact sum convention is sorted county id, Python sum, per draw."""
    if not counties:
        return []
    rows = [counties[key] for key in sorted(counties)]
    if len({len(row) for row in rows}) != 1:
        raise ValueError("county draw counts differ")
    for row in rows:
        for value in row:
            _nonnegative(value, "county units")
    return [sum(draw) for draw in zip(*rows, strict=True)]


def bill_minus_today(bill: Sequence[float], today: Sequence[float]) -> list[float]:
    """Part A: paired common-draw difference; caller preserves draw identities."""
    if len(bill) != len(today):
        raise ValueError("bill/today draw counts differ")
    return [
        _finite(b, "bill") - _finite(t, "today")
        for b, t in zip(bill, today, strict=True)
    ]


def synthetic_outputs(inputs: Mapping) -> dict:
    """Evaluate portable synthetic fixture schema; no file I/O or engine calls."""
    options = [Option(**option) for option in inputs["options"]]
    result = evaluate(
        options,
        inputs["beta"],
        adu_probability=inputs["adu_probability"],
        method=inputs["method"],
        shock=inputs.get("shock", 0),
    )
    if inputs["method"] == "mnl":
        return result
    result["margin_g"] = margin_g(**inputs["margin"])
    result["vacancy_rate"] = vacancy_rate(**inputs["vacancy"])
    ceiling_inputs = dict(inputs["demand"])
    ceiling_inputs["observed_five_year_totals"] = {
        int(year): value
        for year, value in ceiling_inputs["observed_five_year_totals"].items()
    }
    result.update(demand(**ceiling_inputs))
    result.update(settle_bounds(**inputs["settle"]))
    result["settled_five_year_units"] = settled_units(
        result["annual_hazard"], result["max_g_option_units"], result["settle_mask"]
    )
    today = evaluate(
        [Option(**option) for option in inputs["today_options"]], inputs["beta"]
    )
    result["bill_minus_today_units"] = bill_minus_today(
        [result["five_year_redevelopment_units"]],
        [today["five_year_redevelopment_units"]],
    )[0]
    result["fit_county_class_units"] = fit_units(
        [FitAtom(**atom) for atom in inputs["fit_atoms"]],
        inputs["fit_alpha"],
        inputs["beta"],
    )
    result["state_county_sum_units"] = state_sum(inputs["county_draws"])
    return result
