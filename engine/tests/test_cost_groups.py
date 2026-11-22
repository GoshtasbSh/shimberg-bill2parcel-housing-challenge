# These tests check the hard-cost draw groups (D-1.11): the ADU, classes 1 to 4 and the
# 5+ class each scale by their own drawn key, the deterministic draw is 1.0 for every
# group, and the simulation reads each atom at its option's group exactly as the
# per-parcel oracle. Session V13 made them; every point here is synthetic.
from pathlib import Path

import numpy as np
import pytest
from b2p.assumptions import load_assumptions, stochastic_keys
from b2p.draws import DrawFrame, draw_frame, frame_at, sobol_uniforms, values
from b2p.histograms import Stratum
from b2p.options import COST_GROUPS, cost_group_index
from b2p.simulate import brute_force_feasible, feasible_units, p_profit
from test_simulate import ALACHUA, bin_centers, edges, synthetic

DEFAULT = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3.yaml"


def test_default_draw_is_one_for_every_group() -> None:
    s = load_assumptions(DEFAULT)
    keys = [a.key for a in s.assumptions]
    frame = frame_at(
        s, {"hard_cost_scale_5_plus_units": 1.0, "hard_cost_scale_1_to_4_units": 1.0}
    )
    assert frame.cost_mult.shape == (1, len(COST_GROUPS))
    assert frame.cost_mult[0] == pytest.approx([1.0, 1.0, 1.0])
    assert (
        "hard_cost_scale_5_plus_units" in keys
        and "hard_cost_scale_1_to_4_units" in keys
    )


def test_each_group_moves_with_its_own_key_only() -> None:
    s = load_assumptions(DEFAULT)
    base = {"hard_cost_scale_5_plus_units": 1.0, "hard_cost_scale_1_to_4_units": 1.0}
    s5 = frame_at(s, base | {"hard_cost_scale_5_plus_units": 1.3}).cost_mult[0]
    assert s5 == pytest.approx([1.0, 1.0, 1.3])
    s14 = frame_at(s, base | {"hard_cost_scale_1_to_4_units": 0.9}).cost_mult[0]
    assert s14 == pytest.approx([1.0, 0.9, 1.0])
    adu = frame_at(s, base | {"hard_cost_per_sqft": 220.0}).cost_mult[0]
    assert adu == pytest.approx([1.1, 1.0, 1.0])
    frame = draw_frame(s, 64, 3)
    assert frame.cost_mult.shape == (64, 3)
    keys = stochastic_keys(s)
    drawn = values(s, sobol_uniforms(64, len(keys), 3))["hard_cost_scale_5_plus_units"]
    assert (drawn >= 1.0).all()  # s starts at 1.0 (uniform 1.0 to 1.4)
    # The 5+ column over the 1-4 column is the drawn s over the drawn 1-4 scale.
    ratio = (
        drawn
        / values(s, sobol_uniforms(64, len(keys), 3))["hard_cost_scale_1_to_4_units"]
    )
    assert frame.cost_mult[:, 2] / frame.cost_mult[:, 1] == pytest.approx(ratio)


def frame_of(cost: np.ndarray, rent: np.ndarray) -> DrawFrame:
    n = rent.size
    return DrawFrame(
        cost_mult=cost,
        rent_mult=rent,
        cap_rate=np.full(n, 0.06),
        interest_rate=np.full(n, 0.07),
        take_up=np.full((n, 3), 0.01),
        veto=np.zeros(n),
        keys=[],
    )


def test_atoms_are_read_at_their_option_groups_multiplier() -> None:
    rng = np.random.default_rng(7)
    options = ("adu", "duplex", "small_apartments", "townhouse")
    strata = [Stratum(ALACHUA, "s1", "bill", o, "vacant") for o in options]
    c = bin_centers(edges())
    per = 60
    stratum = np.repeat(np.arange(len(options)), per)
    bc = rng.choice(c[(c > 0.5) & (c < 2.0)], stratum.size)
    br = rng.choice(c[(c > 0.5) & (c < 2.0)], stratum.size)
    units = rng.integers(1, 5, stratum.size).astype(float)
    h = synthetic(strata, stratum, bc, br, units)
    n = 40
    cost = rng.uniform(0.8, 1.3, (n, len(COST_GROUPS)))
    rent = rng.uniform(0.8, 1.3, n)
    got, _ = feasible_units(h, cost, rent)
    atom_bc = np.asarray(h.atom_cost)
    atom_br = np.asarray(h.atom_rent)
    atom_st = np.asarray(h.atom_stratum)
    for k, option in enumerate(options):
        g = cost_group_index(option)
        mine = atom_st == k
        want = [
            float(
                (
                    np.asarray(h.atom_units)[mine]
                    * brute_force_feasible(
                        atom_bc[mine], atom_br[mine], cost[d, g], rent[d]
                    )
                ).sum()
            )
            for d in range(n)
        ]
        assert got[k] == pytest.approx(want, abs=0)
    same = np.repeat(cost[:, :1], len(COST_GROUPS), axis=1)
    one, _ = feasible_units(h, same, rent)
    flat, _ = feasible_units(h, cost[:, 0], rent)
    assert np.array_equal(one, flat)


def test_p_profit_reads_each_rows_group() -> None:
    cost = np.array([[1.0, 1.0, 2.0], [1.0, 1.0, 2.0]])
    frame = frame_of(cost, np.ones(2))
    bc, br = np.array([1.5, 1.5]), np.array([0.9, 0.9])
    share = p_profit(bc, br, frame, ["duplex", "small_apartments"])
    assert share[0] == 1.0 and share[1] == 0.0
    with pytest.raises(ValueError, match="option"):
        p_profit(bc, br, frame)
