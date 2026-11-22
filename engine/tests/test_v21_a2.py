# These tests are the Amendment A2 gates of V21 WP2 (A2-M1, A2-M3, RUNBOOK-v2 V21):
# a scenario variant identical to its parent gives delta 0 in every draw, and the
# Sobol columns are read by key through the dims map, generated once at d_max, so
# adding a stochastic key on a free column leaves every existing column and value
# byte-equal. Session V21 made them; every number is random or planted.
from typing import Any

import numpy as np
import pytest
from b2p import hazard_run, methods
from b2p.atoms import AtomSet, RowKey
from b2p.histograms import NO_CELL
from test_hazard import NO_CAP, _draws, _parcels

CAP = methods.resolve(methods.default_methods())


def _twins(lots: int, seed: int) -> AtomSet:
    a = _parcels(seed, lots, 3, 1, 1)
    n = a.size
    both = hazard_run._take(
        a, np.r_[np.arange(n), np.arange(n)],
        row=np.r_[np.zeros(n, np.int64), np.ones(n, np.int64)], n_rows=2,
    )  # fmt: skip
    rows = [
        RowKey("today", "today", "12001", NO_CELL, "", ""),
        RowKey("variant", "bill", "12001", NO_CELL, "", ""),
    ]
    return AtomSet(both, rows, np.zeros(0), [])


@pytest.mark.parametrize("lots", [3000, 12000, 30000])
@pytest.mark.parametrize("cap", [False, True])
def test_a_variant_identical_to_its_parent_gives_delta_zero_every_draw(
    lots: int, cap: bool
) -> None:
    """The variant's atoms are byte copies of the parent's (block boundaries fall
    anywhere): its permits and ADUs are the same bytes in every draw."""
    found = _twins(lots, 7)
    u = _draws(7, 64, 1)
    sim = hazard_run.simulate(found, u, {"12001": 1e3}, CAP if cap else NO_CAP)
    i = {(g.scenario, g.side): k for k, g in enumerate(sim.groups)}
    t, b = i[("today", "today")], i[("variant", "bill")]
    assert sim.permits[b].tobytes() == sim.permits[t].tobytes()
    assert sim.adu is not None and sim.adu[b].tobytes() == sim.adu[t].tobytes()
    assert not (sim.permits[b] - sim.permits[t]).any()


# --- columns by key through the dims map (A2-M3) ---------------------------------

from pathlib import Path  # noqa: E402

from b2p import hazard_draws  # noqa: E402
from b2p.assumptions import load_assumptions  # noqa: E402
from test_v21_forsale import V2, _item, with_keys  # noqa: E402

EXTRA = "planted_extra_key"


def _build(s: Any, columns: dict[str, int]) -> Any:
    return hazard_draws.build(
        s, counties=["12001"], seed=42, e_ppf=lambda x: np.asarray(x),
        e_to_beta=[(0.0, 0.0), (1.0, 1.0)], shock_sd=0.2, shares=(1.0, 0.0, 0.0),
        columns=columns, points=4,
    )  # fmt: skip


def test_adding_a_stochastic_key_leaves_every_column_byte_equal(tmp_path: Path) -> None:
    base = load_assumptions(V2)
    cols = hazard_draws.registered_columns()
    plus = with_keys(
        V2, tmp_path,
        [_item(EXTRA, 0.5, distribution={"kind": "uniform", "low": 0.0, "high": 1.0})],
    )  # fmt: skip
    a = _build(base, cols)
    b = _build(plus, {**cols, EXTRA: hazard_draws.FIRST_FREE_COLUMN})
    assert a.uniforms.tobytes() == b.uniforms.tobytes()
    for name in ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind", "beta",
                 "shock"):  # fmt: skip
        assert np.asarray(getattr(a.u, name)).tobytes() == (
            np.asarray(getattr(b.u, name)).tobytes()
        ), name
    assert b.columns[EXTRA] == hazard_draws.FIRST_FREE_COLUMN


def test_a_key_on_a_taken_column_is_still_refused(tmp_path: Path) -> None:
    plus = with_keys(
        V2, tmp_path,
        [_item(EXTRA, 0.5, distribution={"kind": "uniform", "low": 0.0, "high": 1.0})],
    )  # fmt: skip
    cols = hazard_draws.registered_columns()
    for taken in (hazard_draws.E_COLUMN, hazard_draws.SHOCK_COLUMN, 20,
                  hazard_draws.ADU_RATE_COLUMN, 48):  # fmt: skip
        with pytest.raises(ValueError, match="column"):
            _build(plus, {**cols, EXTRA: taken})


def test_the_free_block_follows_the_adu_rate_column() -> None:
    assert hazard_draws.FIRST_FREE_COLUMN == hazard_draws.ADU_RATE_COLUMN + 1 == 28
