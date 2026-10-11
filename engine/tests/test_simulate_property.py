# These property tests check that feasibility read from the break-even histograms
# equals the same rule applied to each parcel, exactly, wherever the parcels sit (the
# final fix reads feasibility from the stored break-even atoms). Session 05 made them;
# every parcel and draw here is synthetic.
from pathlib import Path

import numpy as np
from b2p.assumptions import load_assumptions
from b2p.histograms import (
    Histograms,
    HistogramSettings,
    Stratum,
    bin_edges,
    from_points,
)
from b2p.simulate import bin_centers, brute_force_feasible, feasible_units
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
PARCELS = 500
STRATA = 3


def edges() -> np.ndarray:
    hs = HistogramSettings.from_assumptions(load_assumptions(DEFAULT))
    return bin_edges(hs.multiplier_min, hs.multiplier_max, hs.bins)


def histograms(
    bc: np.ndarray,
    br: np.ndarray,
    units: np.ndarray,
    stratum: np.ndarray,
    e: np.ndarray,
) -> Histograms:
    """Return synthetic histograms holding these parcels (one stratum index each)."""
    strata = [
        Stratum("12001", f"s{k}", "bill", "duplex", "vacant") for k in range(STRATA)
    ]
    return from_points(strata, stratum, bc, br, units, e)


def per_stratum(values: np.ndarray, stratum: np.ndarray) -> np.ndarray:
    return np.bincount(stratum, weights=values, minlength=STRATA)


multiplier = st.floats(min_value=0.05, max_value=20.0, allow_nan=False)


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**32 - 1), c=multiplier, r=multiplier)
def test_histogram_feasibility_equals_brute_force_on_500_random_parcels(
    seed: int, c: float, r: float
) -> None:
    e = edges()
    centers = bin_centers(e)
    rng = np.random.default_rng(seed)
    b = len(centers)
    bc = centers[rng.integers(0, b, PARCELS)]
    br = centers[rng.integers(0, b, PARCELS)]
    units = rng.integers(1, 9, PARCELS).astype(np.float64)
    stratum = rng.integers(0, STRATA, PARCELS)
    h = histograms(bc, br, units, stratum, e)
    got_units, got_parcels = feasible_units(h, np.array([c]), np.array([r]))
    ok = brute_force_feasible(bc, br, c, r)
    assert np.array_equal(got_parcels[:, 0], per_stratum(ok * 1.0, stratum))
    assert np.array_equal(got_units[:, 0], per_stratum(units * ok, stratum))


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**32 - 1))
def test_histogram_feasibility_equals_brute_force_on_500_random_parcels_without_snapping(  # noqa: E501
    seed: int,
) -> None:
    # Break-even points anywhere in the clipped range, not on bin centers, and 64
    # draws at once: exact feasibility comes from the stored break-even atoms.
    e = edges()
    rng = np.random.default_rng(seed)
    logs = np.log(e[[0, -1]])
    bc = np.exp(rng.uniform(logs[0], logs[1], PARCELS))
    br = np.exp(rng.uniform(logs[0], logs[1], PARCELS))
    bc[:20], br[:20] = e[0], e[-1]  # clipped values, as Session 04 writes them
    units = rng.integers(1, 9, PARCELS).astype(np.float64)
    stratum = rng.integers(0, STRATA, PARCELS)
    h = histograms(bc, br, units, stratum, e)
    c = np.exp(rng.normal(0.0, 0.8, 64))
    r = np.exp(rng.normal(0.0, 0.8, 64))
    got_units, got_parcels = feasible_units(h, c, r)
    for d in range(c.size):
        ok = brute_force_feasible(bc, br, float(c[d]), float(r[d]))
        assert np.array_equal(got_parcels[:, d], per_stratum(ok * 1.0, stratum))
        assert np.array_equal(got_units[:, d], per_stratum(units * ok, stratum))


@settings(max_examples=200, deadline=None)
@given(seed=st.integers(0, 2**32 - 1), c=multiplier)
def test_parcels_exactly_on_the_break_even_line_agree_with_brute_force(
    seed: int, c: float
) -> None:
    e = edges()
    centers = bin_centers(e)
    rng = np.random.default_rng(seed)
    b = len(centers)
    i, j = rng.integers(0, b, 2)
    if centers[i] == c:
        return
    # The draw whose break-even line passes through this cell's center, so rounding
    # alone decides; the histogram must round the way the rule does.
    r = ((centers[i] - c) * centers[j] + (c - 1.0)) / (centers[i] - 1.0)
    if not 0.0 < r < 1e6:
        return
    bc = centers[rng.integers(0, b, PARCELS)]
    br = centers[rng.integers(0, b, PARCELS)]
    bc[:50], br[:50] = centers[i], centers[j]
    units = np.ones(PARCELS)
    stratum = rng.integers(0, STRATA, PARCELS)
    h = histograms(bc, br, units, stratum, e)
    _, got = feasible_units(h, np.array([c]), np.array([r]))
    ok = brute_force_feasible(bc, br, c, r)
    assert np.array_equal(got[:, 0], per_stratum(ok * 1.0, stratum))
