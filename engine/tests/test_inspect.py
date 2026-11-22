"""Tests of the parcel inspector on the hazard path, b2p.hazard.inspect_lot (ARCH-11).

They check that the inspector reads each option's margin g through the same blocks
evaluate reads, that its share of draws with g >= 0 equals the retired p_profit on
financed rows, and that bad rows give NaN alone. Session V17 made them (WP3).
"""

from pathlib import Path

import numpy as np
import pytest
from b2p import hazard
from b2p.assumptions import load_assumptions
from b2p.draws import draw_frame
from b2p.hazard import Overrides, inspect_lot
from b2p.histograms import FinanceTerms
from b2p.pipeline import RUN_OPTIONS, financing_report
from b2p.scenario import pro_forma_params
from b2p.simulate import p_profit

SET = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3.yaml"
REDEV = [o for o in RUN_OPTIONS if o != "adu"]


@pytest.fixture(scope="module")
def frame_terms() -> tuple[object, FinanceTerms]:
    s = load_assumptions(SET)
    return draw_frame(s, 256, 11), FinanceTerms.from_report(
        financing_report(pro_forma_params(s))
    )


def rows(seed: int, options: list[str]) -> tuple[np.ndarray, ...]:
    """Random financed rows near break-even: value, hard, other, floor, flood, wind."""
    rng = np.random.default_rng(seed)
    n = len(options)
    hard = rng.uniform(1e5, 6e5, n)
    other = rng.uniform(1e4, 1e5, n)
    floor = rng.uniform(5e4, 3e5, n)
    value = (hard + other + floor) * rng.uniform(0.8, 1.6, n)
    flood = rng.uniform(0, 2e4, n)
    wind = rng.uniform(0, 3e4, n)
    fin = np.stack([value, hard, other, floor, flood, wind], axis=1)
    millage = rng.uniform(10.0, 25.0, n)
    sale = rng.random(n) < 0.3
    return fin, millage, sale


def test_the_share_equals_the_retired_p_profit_on_financed_rows(
    frame_terms: tuple[object, FinanceTerms],
) -> None:
    frame, terms = frame_terms
    options = REDEV * 6
    fin, millage, sale = rows(3, options)
    got = inspect_lot(frame, terms, options, fin, millage, sale)
    nan = np.full(len(options), 1.0)
    want = p_profit(nan, nan, frame, options, millage, sale, fin, terms)
    assert got.shape == (len(options),)
    assert 0.0 < got.mean() < 1.0  # near break-even: some draws each way
    np.testing.assert_array_equal(got, want)


def test_the_share_is_the_sign_of_the_margins_evaluate_reads(
    frame_terms: tuple[object, FinanceTerms],
) -> None:
    """One atom per row through hazard.margins: the same g, block by block."""
    frame, terms = frame_terms
    options = REDEV
    fin, millage, sale = rows(5, options)
    ov = Overrides(cost_scale=1.1, rent_scale=0.95, fee_per_unit=2_000.0)
    got = inspect_lot(frame, terms, options, fin, millage, sale, ov)
    units = np.ones(len(options))
    atoms = hazard.lot_atoms(terms, options, fin, millage, sale, units)
    u = hazard.Draws.from_frame(frame, terms, np.zeros((1, len(hazard.CLASSES))), 0.0)
    g = hazard.margins(atoms, u, ov)[:, :, 0]
    np.testing.assert_array_equal(got, (g >= 0.0).mean(axis=0))


def test_the_adu_reads_its_own_margin(
    frame_terms: tuple[object, FinanceTerms],
) -> None:
    """D-1.41 (team lead 2026-11-11): g_ADU = RLV / total ADU cost; its share of
    draws with g_ADU >= 0 is the share whose financed residual is at least 0, the
    retired p_profit with no acquisition."""
    frame, terms = frame_terms
    fin, millage, sale = rows(7, ["adu"] * 5)
    fin[:, 3] = 0.0  # an ADU buys no land
    sale[:] = False
    got = inspect_lot(frame, terms, ["adu"] * 5, fin, millage, sale)
    one = np.ones(5)
    want = p_profit(one, one, frame, ["adu"] * 5, millage, sale, fin, terms)
    np.testing.assert_array_equal(got, want)
    assert np.isfinite(got).all()


def test_a_row_the_model_cannot_read_is_nan_and_leaves_the_others(
    frame_terms: tuple[object, FinanceTerms],
) -> None:
    frame, terms = frame_terms
    options = [*REDEV[:3], "adu"]
    fin, millage, sale = rows(9, options)
    fin[-1, 3] = 0.0
    alone = inspect_lot(frame, terms, options, fin, millage, sale)
    bad = fin.copy()
    bad[0, 3] = 0.0  # no acquisition: g = RLV / acquisition - 1 has no value
    bad[1, 0] = np.nan
    bad[-1, 1:3] = 0.0  # an ADU with no cost
    m = millage.copy()
    m[2] = -1.0  # millage below 0
    got = inspect_lot(frame, terms, options, bad, m, sale)
    assert np.isnan(got).all()
    keep = [*REDEV[:3], "adu"]
    got = inspect_lot(frame, terms, keep, np.vstack([bad[:1], fin[1:]]), millage, sale)
    assert np.isnan(got[0]) and (got[1:] == alone[1:]).all()


def test_no_rows_give_no_shares(frame_terms: tuple[object, FinanceTerms]) -> None:
    frame, terms = frame_terms
    empty = np.zeros((0, 6))
    got = inspect_lot(frame, terms, [], empty, np.zeros(0), np.zeros(0, bool))
    assert got.shape == (0,)


def test_rows_and_options_must_agree(frame_terms: tuple[object, FinanceTerms]) -> None:
    frame, terms = frame_terms
    fin, millage, sale = rows(1, REDEV[:2])
    with pytest.raises(ValueError, match="one fin row"):
        inspect_lot(frame, terms, REDEV[:3], fin, millage, sale)
