"""These tests check b2p.hazard_draws, the builder of the hazard draws (V20 WP3c, lead
GO 2026-11-15; STATUS "V21 prep answers"): R = 16 scrambled Sobol replicates of m =
64 points (D-4.7) in the registered dims layout (validation/protocol.yaml dims, e in
column 15, the state and RPC shocks from column 16, county shocks keyed by FIPS,
D-1.23), mapped through the assumption set's distributions to b2p.hazard.Draws.
Session V20 made them; the e map, shock sd and shares are planted.
"""

import math

import numpy as np
import pytest
from b2p import draws as dr
from b2p import fit
from b2p import hazard_draws as hd
from b2p.assumptions import load_assumptions, stochastic_keys
from b2p.hazard import CLASSES
from b2p.pipeline import ASSUMPTIONS
from scipy.special import ndtri
from test_fit_floor import pair, target_of

E_MAP = [(0.05, 0.0), (0.2, 1.5), (0.4, 3.25)]  # planted e -> beta pairs
REGIONS = {"12001": "north-central-florida", "12003": "northeast-florida",
           "12007": "north-central-florida"}  # fmt: skip
SEED = 20261115


def e_ppf(u: np.ndarray) -> np.ndarray:
    return 0.4 * np.asarray(u)  # a planted uniform e prior on [0, 0.4]


def make(
    counties: tuple[str, ...] = ("12001",), seed: int = SEED, **kw: object
) -> hd.HazardDraws:
    s = load_assumptions(ASSUMPTIONS)
    args: dict[str, object] = {
        "counties": list(counties), "regions": REGIONS, "seed": seed,
        "e_ppf": e_ppf, "e_to_beta": E_MAP, "shock_sd": 0.2,
        "shares": (0.25, 0.25, 0.5),
    }  # fmt: skip
    args.update(kw)
    return hd.build(s, **args)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def one() -> hd.HazardDraws:
    return make()


@pytest.fixture(scope="module")
def three() -> hd.HazardDraws:
    return make(("12001", "12003", "12007"))


# --- layout ----------------------------------------------------------------------


def test_the_layout_is_16_replicates_of_64_points(one: hd.HazardDraws) -> None:
    assert (hd.REPLICATES, hd.POINTS) == (16, 64)
    assert one.u.n == 1024 and one.uniforms.shape == (1024, hd.D_MAX)
    assert np.array_equal(one.replicate, np.repeat(np.arange(16), 64))


def test_each_replicate_is_a_balanced_scrambled_net(one: hd.HazardDraws) -> None:
    for r in range(16):
        block = one.uniforms[one.replicate == r]
        for col in (0, 5, 15, 16):  # one point in each 1/64 interval (0, m, s)-net
            cells = np.floor(block[:, col] * 64).astype(int)
            assert sorted(cells) == list(range(64))
    first = one.uniforms[one.replicate == 0][:, 0]
    second = one.uniforms[one.replicate == 1][:, 0]
    assert not np.allclose(np.sort(first), np.sort(second))  # independent scrambles


def test_the_columns_are_the_registered_dims(one: hd.HazardDraws) -> None:
    cols = hd.registered_columns()
    s = load_assumptions(ASSUMPTIONS)
    assert set(stochastic_keys(s)) <= set(cols)
    assert hd.E_COLUMN == 15 and hd.SHOCK_COLUMN == 16
    assert max(cols.values()) < hd.E_COLUMN
    assert one.columns == cols


def test_drawn_values_read_their_own_column(one: hd.HazardDraws) -> None:
    s = load_assumptions(ASSUMPTIONS)
    keys = stochastic_keys(s)
    u = np.stack([one.uniforms[:, one.columns[k]] for k in keys], axis=1)
    frame = dr.frame_of(s, dr.values(s, u), u.shape[0])
    assert np.array_equal(one.u.cap_rate, frame.cap_rate)
    assert np.array_equal(one.u.cost, frame.cost_mult)
    assert np.array_equal(one.u.premium, frame.premium_mult)
    assert np.array_equal(one.u.k, frame.margin_k)
    assert np.array_equal(one.u.rate, frame.interest_rate)
    assert np.array_equal(one.u.ltc, frame.loan_to_cost)
    assert np.array_equal(one.u.wind, frame.wind_mult)
    assert one.u.cap0 == frame.cap_base


def test_a_moved_column_moves_the_value() -> None:
    cols = dict(hd.registered_columns())
    cols["cap_rate"], cols["interest_rate"] = cols["interest_rate"], cols["cap_rate"]
    a, b = make(), make(columns=cols)
    assert not np.array_equal(a.u.cap_rate, b.u.cap_rate)
    assert not np.array_equal(a.u.rate, b.u.rate)
    assert np.array_equal(a.u.cost, b.u.cost)  # the other keys keep their columns


@pytest.mark.parametrize("bad", [{"cap_rate": 15}, {"cap_rate": 16}, {"cap_rate": 50}])
def test_a_key_on_the_e_shock_or_reserved_columns_is_refused(
    bad: dict[str, int],
) -> None:
    cols = {**hd.registered_columns(), **bad}
    with pytest.raises(ValueError, match="column"):
        make(columns=cols)


def test_a_stochastic_key_without_a_column_is_refused() -> None:
    cols = dict(hd.registered_columns())
    del cols["cap_rate"]
    with pytest.raises(ValueError, match="cap_rate"):
        make(columns=cols)


# --- e and beta -------------------------------------------------------------------


def test_e_is_the_prior_at_column_15_and_beta_its_map(one: hd.HazardDraws) -> None:
    e = e_ppf(one.uniforms[:, hd.E_COLUMN])
    assert np.array_equal(one.e, e)
    es, bs = zip(*E_MAP, strict=True)
    assert np.allclose(one.u.beta, np.interp(e, es, bs), rtol=0, atol=1e-15)
    low = one.e < 0.05
    assert low.any() and (one.u.beta[low] == 0.0).all()  # below the floor: beta 0
    assert (one.u.beta >= 0).all()


def test_an_e_above_the_map_is_refused() -> None:
    with pytest.raises(ValueError, match="above"):
        make(e_ppf=lambda u: 0.5 * np.asarray(u))


# --- shocks (D-1.23) ----------------------------------------------------------------


def test_the_shock_is_state_plus_rpc_plus_county(three: hd.HazardDraws) -> None:
    sd = 0.2
    w = np.sqrt(np.array([0.25, 0.25, 0.5])) * sd
    parts = three.shock_parts
    assert parts.names[0] == "state"
    z_state = ndtri(three.uniforms[:, hd.SHOCK_COLUMN])
    assert np.allclose(parts.z[:, 0], z_state)
    for j, fips in enumerate(three.counties):
        r = parts.names.index(f"rpc:{REGIONS[fips]}")
        c = parts.names.index(f"county:{fips}")
        want = w[0] * parts.z[:, 0] + w[1] * parts.z[:, r] + w[2] * parts.z[:, c]
        assert np.allclose(three.u.shock[:, j], want, rtol=0, atol=1e-14)
    # 12001 and 12007 share their RPC part; 12003 does not
    a, b, c = three.u.shock.T
    assert not np.allclose(a - b, 0) and not np.allclose(a - c, 0)


def test_rpc_shocks_take_the_columns_after_the_state(three: hd.HazardDraws) -> None:
    rpcs = sorted(set(REGIONS.values()))
    for name in rpcs:
        k = three.shock_parts.names.index(f"rpc:{name}")
        col = hd.SHOCK_COLUMN + 1 + hd.rpc_index(name)
        assert col < 48 and np.allclose(three.shock_parts.z[:, k],
                                        ndtri(three.uniforms[:, col]))  # fmt: skip


def test_county_streams_are_keyed_by_fips_not_by_order(three: hd.HazardDraws) -> None:
    alone = make(("12003",))
    k3 = three.shock_parts.names.index("county:12003")
    k1 = alone.shock_parts.names.index("county:12003")
    assert np.array_equal(three.shock_parts.z[:, k3], alone.shock_parts.z[:, k1])
    flipped = make(("12007", "12003", "12001"))
    assert np.array_equal(flipped.u.shock[:, 2], three.u.shock[:, 0])


def test_shock_shares_and_sd_are_checked() -> None:
    with pytest.raises(ValueError, match="shares"):
        make(shares=(0.5, 0.5, 0.5))
    with pytest.raises(ValueError, match="shock_sd"):
        make(shock_sd=-0.1)
    zero = make(shock_sd=0.0)
    assert (zero.u.shock == 0.0).all()


def test_an_unknown_county_region_is_refused() -> None:
    with pytest.raises(ValueError, match="12099"):
        make(("12099",))


# --- determinism and alpha ------------------------------------------------------------


def test_the_same_seed_gives_the_same_draws(one: hd.HazardDraws) -> None:
    again = make()
    assert np.array_equal(again.uniforms, one.uniforms)
    assert np.array_equal(again.u.shock, one.u.shock)
    other = make(seed=SEED + 1)
    assert not np.array_equal(other.uniforms, one.uniforms)


def test_alpha_starts_at_zero_and_the_adu_off(one: hd.HazardDraws) -> None:
    assert one.u.alpha.shape == (1024, 1, len(CLASSES))
    assert (one.u.alpha == 0.0).all()
    assert np.isneginf(one.u.alpha_adu).all()


def test_alpha_fitted_per_draw_reproduces_the_target_in_every_draw() -> None:
    """D-1.3: the today hazard reproduces the target per draw (1e-9 relative)."""
    base, _ = pair(seed=3, lots=60)
    h = make(shock_sd=0.0)
    u = h.u
    p = fit.picked(base, u)
    t = target_of(base, 0.05)
    res = fit.fit_alpha(p, u.beta, t, 0.0)
    v = hd.with_alpha(u, res.alpha)
    got = fit.annual_units(fit.picked(base, v), v.alpha, v.beta, 0.0)
    ok = t > 0
    assert np.all(np.abs(got[:, ok] - t[ok]) <= 1e-9 * t[ok])
    assert np.isneginf(v.alpha[:, ~ok]).all()


def test_with_alpha_maps_an_unfit_cell_to_no_units(one: hd.HazardDraws) -> None:
    a = np.zeros(one.u.alpha.shape)
    a[:, 0, 2] = math.nan
    v = hd.with_alpha(one.u, a)
    assert np.isneginf(v.alpha[:, 0, 2]).all()
    with pytest.raises(ValueError, match="shape"):
        hd.with_alpha(one.u, np.zeros((3, 1, len(CLASSES))))


def test_an_e_below_the_first_pair_has_beta_zero_even_off_a_zero_floor() -> None:
    """D-1.4 (c): below the floor beta is 0, also when the first beta is not 0."""
    h = make(e_to_beta=[(0.1, 0.4), (0.4, 3.0)])
    low = h.e < 0.1
    assert low.any() and (h.u.beta[low] == 0.0).all()
    assert (h.u.beta[~low] >= 0.4).all()


# --- WP3c FIX (lead after the WP3c checker) ------------------------------------------


@pytest.mark.parametrize("points", [4, 8, 128])
def test_the_points_per_replicate_are_a_parameter(points: int) -> None:
    """V21 draws 16 x 2^k (k >= 2): every replicate stays a balanced net."""
    h = make(points=points)
    assert h.u.n == 16 * points and h.uniforms.shape == (16 * points, hd.D_MAX)
    assert np.array_equal(h.replicate, np.repeat(np.arange(16), points))
    for r in range(16):
        cells = np.floor(h.uniforms[h.replicate == r][:, 0] * points).astype(int)
        assert sorted(cells) == list(range(points))


def test_the_first_points_of_a_replicate_do_not_depend_on_m() -> None:
    small, big = make(points=64), make(points=128)
    assert np.array_equal(small.uniforms[:64], big.uniforms[:64])


@pytest.mark.parametrize("points", [0, 2, 3, 6, 100, 4.0])
def test_points_that_are_not_2_to_the_k_with_k_at_least_2_are_refused(
    points: object,
) -> None:
    with pytest.raises(ValueError, match="points"):
        make(points=points)


def test_an_unknown_region_has_a_clear_error() -> None:
    with pytest.raises(ValueError, match="unknown RPC region 'atlantis'"):
        hd.rpc_index("atlantis")


def test_drawn_values_are_the_exact_inverse_cdf_of_their_column(
    one: hd.HazardDraws,
) -> None:
    """Each drawn key is its distribution's quantile at its own column's uniform,
    computed here from the assumption file with scipy.stats (not b2p.draws)."""
    from scipy.stats import norm

    s = load_assumptions(ASSUMPTIONS)
    by = {a.key: a for a in s.assumptions}
    col = one.columns
    u = one.uniforms

    def normal_abs(key: str) -> np.ndarray:
        a = by[key]
        assert a.distribution.kind == "normal_abs"
        return float(a.value) + a.distribution.spread * norm.ppf(u[:, col[key]])  # type: ignore[union-attr]

    assert np.allclose(one.u.cap_rate, normal_abs("cap_rate"), rtol=1e-12, atol=0)
    assert np.allclose(one.u.rate, normal_abs("interest_rate"), rtol=1e-12, atol=0)
    soft = by["soft_cost_share"].distribution
    assert soft.kind == "uniform"
    share = soft.low + u[:, col["soft_cost_share"]] * (soft.high - soft.low)  # type: ignore[union-attr]
    base = float(by["hard_cost_per_sqft"].value) * (
        1 + float(by["soft_cost_share"].value)
    )
    want = normal_abs("hard_cost_per_sqft") * (1 + share) / base
    assert np.allclose(one.u.cost[:, 0], want, rtol=1e-12, atol=0)
