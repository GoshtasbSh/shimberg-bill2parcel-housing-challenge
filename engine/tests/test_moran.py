"""These tests check b2p.moran (Step 2 session D, team lead 2026-11-28; 06-DESIGN
D-1.9): queen and kNN weights of the committed state map (67 of 67 counties), the
row-standardised Moran's I, its permutation distribution against the closed-form
randomisation moments, the pseudo p rule, Holm's adjustment, and that a planted
spatial pattern on a synthetic 67-cell lattice is found while noise is not. Every
value tested is synthetic except the county map.
"""

import numpy as np
import pytest
from b2p import moran

C = moran.read_counties()
QUEEN = moran.queen(C)


def test_every_one_of_the_67_counties_has_queen_neighbours_both_ways() -> None:
    assert len(C.fips) == 67 and len(set(C.fips)) == 67
    assert all(QUEEN[f] for f in C.fips)
    assert all(a in QUEEN[b] for a, nb in QUEEN.items() for b in nb)
    # Alachua's land neighbours on the Census 500k map; Monroe touches Collier and
    # Miami-Dade only
    assert set(QUEEN["12001"]) == {"12007", "12023", "12041", "12075", "12083",
                                   "12107", "12125"}  # fmt: skip
    assert set(QUEEN["12087"]) == {"12021", "12086"}


def test_knn_takes_four_distinct_other_counties() -> None:
    k = moran.knn(C)
    assert all(len(v) == 4 and f not in v for f, v in k.items())
    with pytest.raises(ValueError):
        moran.knn(C, 67)


def test_row_standardised_rows_sum_to_one_and_isolates_drop() -> None:
    nb = {"a": ("b",), "b": ("a", "c"), "c": ("b",), "d": ()}
    w, kept, dropped = moran.row_standardised(nb, ["a", "b", "c", "d"])
    assert kept == ["a", "b", "c"] and dropped == ["d"]
    assert np.allclose(w.sum(axis=1), 1.0)
    assert w[1].tolist() == [0.5, 0.0, 0.5]


def _cliff_ord(w: np.ndarray, z: np.ndarray) -> tuple[float, float]:
    """Mean and variance of I under randomisation (the closed form of the
    permutation moments; a check of the permutation code, not a cited method)."""
    n = len(z)
    s0 = w.sum()
    s1 = 0.5 * ((w + w.T) ** 2).sum()
    s2 = ((w.sum(axis=1) + w.sum(axis=0)) ** 2).sum()
    zc = z - z.mean()
    b2 = n * (zc**4).sum() / (zc**2).sum() ** 2
    e = -1.0 / (n - 1)
    e2 = (n * ((n * n - 3 * n + 3) * s1 - n * s2 + 3 * s0**2)
          - b2 * ((n * n - n) * s1 - 2 * n * s2 + 6 * s0**2)) / (
        (n - 1) * (n - 2) * (n - 3) * s0**2)  # fmt: skip
    return e, e2 - e * e


def test_the_permutation_moments_match_the_closed_form() -> None:
    rng = np.random.default_rng(7)
    z = rng.gamma(2.0, size=67)
    w, kept, _ = moran.row_standardised(QUEEN, list(C.fips))
    zp = rng.permuted(np.broadcast_to(z, (40_000, 67)), axis=1)
    zc = zp - zp.mean(axis=1, keepdims=True)
    sims = 67 / w.sum() * np.einsum("ri,ij,rj->r", zc, w, zc) / (zc**2).sum(axis=1)
    e, v = _cliff_ord(w, z)
    assert sims.mean() == pytest.approx(e, abs=4 * np.sqrt(v / 40_000))
    assert sims.var() == pytest.approx(v, rel=0.03)
    zc0 = z - z.mean()
    assert moran.moran_i(z, w) == pytest.approx(
        67 / w.sum() * (zc0 @ w @ zc0) / (zc0 @ zc0)
    )


def test_the_pseudo_p_counts_the_observed_and_is_seeded() -> None:
    vals = {f: float(C.centroids[i, 1]) for i, f in enumerate(C.fips)}  # north-south
    a = moran.moran_test(vals, QUEEN, permutations=999, seed=3)
    b = moran.moran_test(vals, QUEEN, permutations=999, seed=3)
    assert isinstance(a, moran.MoranTest) and a == b
    assert a.p == pytest.approx(1 / 1000) and a.i > 0.8
    assert a.expected == pytest.approx(-1 / 66)


def test_too_few_counties_or_constant_values_are_not_tested() -> None:
    assert "not tested" in str(moran.moran_test({"12001": 1.0, "12003": 2.0}, QUEEN,
                                                seed=1))  # fmt: skip
    assert "constant" in str(moran.moran_test({f: 1.0 for f in C.fips}, QUEEN, seed=1))
    nan = {f: (np.nan if i % 2 else float(i)) for i, f in enumerate(C.fips)}
    got = moran.moran_test(nan, QUEEN, permutations=99, seed=1)
    assert isinstance(got, moran.MoranTest) and got.n + len(got.dropped) == 34


def test_holm_matches_the_step_down_rule() -> None:
    # sorted 0.005, 0.01, 0.03, 0.04 times 4, 3, 2, 1 -> 0.02, 0.03, 0.06, 0.04;
    # running max 0.02, 0.03, 0.06, 0.06; back in input order
    assert moran.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx(
        [0.03, 0.06, 0.06, 0.02]
    )
    assert moran.holm([0.5, 0.9]) == [1.0, 1.0]
    got = moran.holm([0.01, float("nan"), 0.02])
    assert got[0] == pytest.approx(0.02) and np.isnan(got[1])


def test_a_planted_lattice_pattern_is_found_and_noise_is_not() -> None:
    nb = moran.lattice(8, 9, 67)
    rng = np.random.default_rng(11)
    cells = sorted(nb)
    trend = {c: int(c.split(",")[0]) + int(c.split(",")[1]) + rng.normal(0, 0.5)
             for c in cells}  # fmt: skip
    got = moran.moran_test(trend, nb, seed=1)
    assert isinstance(got, moran.MoranTest) and got.p <= 0.001
    hits = 0
    for s in range(200):
        r = np.random.default_rng(1000 + s)
        t = moran.moran_test({c: r.normal() for c in cells}, nb, permutations=999,
                             seed=s)  # fmt: skip
        assert isinstance(t, moran.MoranTest)
        hits += t.p <= 0.05
    assert 2 <= hits <= 20  # about 5% of 200 (binomial 99.9% range)


def test_the_family_reports_holm_and_keeps_reasons() -> None:
    nb = moran.lattice(8, 9, 67)
    cells = sorted(nb)
    trend = {c: float(int(c.split(",")[0])) for c in cells}
    tests = {"a": moran.moran_test(trend, nb, permutations=999, seed=1),
             "b": "not tested: x"}  # fmt: skip
    fam = moran.family(tests, 0.05)
    assert fam["a"]["clustered"] and fam["a"]["p_holm"] == fam["a"]["p"]
    assert fam["b"] == {"tested": False, "reason": "not tested: x"}
