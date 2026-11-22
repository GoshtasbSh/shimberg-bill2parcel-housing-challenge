# These tests check the `b2p sensitivity` job (V26 WP3, B14, D-1.25): the model
# wrapper that evaluates a 2.x run's state five-year bill minus today total on any
# uniform matrix, at the registered beta 0 with the run's own fitted alpha. Session
# V26-sobol made them; every number is planted on the synthetic sample, never real.
import dataclasses
import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import fitted, protocol, runs, sensitivity
from b2p.outcome_draws import STATE, read_outcome_draws
from test_fitted import _protocol
from test_v21_run_v2 import (  # noqa: F401 (module fixtures of the synthetic sample)
    _class_baseline,
    assumptions,
    data,
    go,
    planted,
)

# planted, never real: the registered beta point 0 and a meaningful-effect rule
EXTRA = (
    f'beta_rule:\n  point: 0.0\n  sweep_points: 5\n  note: "{protocol.BETA_NOTE}"\n'
    "thresholds:\n  meaningful_effect:\n    value:\n"
    "      share_of_today_5yr_total_per_draw: 0.01\n"
    "      min_homes_county_or_district: 5\n"
)


@pytest.fixture(scope="module")
def reg0(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    tmp = tmp_path_factory.mktemp("fitted0")
    path, sha_path = _protocol(tmp, 0.12)
    text = path.read_text(encoding="utf-8") + EXTRA
    path.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(protocol.canonical(text).encode("utf-8")).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return {"dir": tmp / "fitted", "protocol": path, "sha": sha_path}


@pytest.fixture(scope="module")
def paths0(reg0: dict[str, Path]) -> Iterator[None]:
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg0["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg0["protocol"], reg0["sha"]))
    yield
    mp.undo()


@pytest.fixture(scope="module")
def run(
    paths0: None, reg0: dict[str, Path], data: Path, assumptions: Path,  # noqa: F811
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    f = fitted.write(planted("12001"), reg0["dir"], reg0["protocol"], reg0["sha"])
    return go(tmp_path_factory.mktemp("runs0"), data, assumptions,
              f.stem.split("-")[1])  # fmt: skip


@pytest.fixture(scope="module")
def model(run: Path, data: Path) -> sensitivity.Model:  # noqa: F811
    return sensitivity.model_of(run, data)


SYN_SEED, SYN_POINTS = 11, 4  # 64 draws; planted, never real


def _synthetic() -> tuple[sensitivity.Model, dict[str, tuple[np.ndarray, np.ndarray]]]:
    """A model on synthetic atoms (two counties, scenario x) with a nonzero outcome
    (the store sample has no valid option, so its permits are 0), and the outcome of
    its own seeded draws computed the run's way."""
    from types import SimpleNamespace

    from b2p import aggregate, hazard_draws, hazard_run
    from b2p.aggregate import CountyFlags
    from b2p.assumptions import load_assumptions
    from test_hazard import NO_CAP
    from test_v21_adu import _two_sides
    from test_v21_newplat import _set

    atoms, groups = _two_sides(SYN_SEED)
    found = _set(atoms, groups)
    fips = sorted({g.county_fips for g in groups})
    s = load_assumptions(Path(__file__).resolve().parents[2] / "assumptions"
                         / "fl-2026q3-v2.yaml")  # fmt: skip
    prior = {"kind": "uniform", "low": 0.0, "high": 1.0}
    params = SimpleNamespace(shock_sd=0.4, shares=(0.5, 0.2, 0.3), e_to_beta=None)
    hd = hazard_draws.build(
        s, counties=fips, seed=SYN_SEED, e_ppf=hazard_run.e_ppf_of(prior), beta=0.0,
        shock_sd=0.4, shares=(0.5, 0.2, 0.3), points=SYN_POINTS,
    )  # fmt: skip
    n = hd.uniforms.shape[0]
    alpha = np.full((len(fips), hd.u.alpha.shape[2]), -1.5)
    u = hazard_draws.with_alpha(hd.u, np.broadcast_to(alpha, (n, *alpha.shape)))
    ceilings = {c: 1e9 for c in fips}
    regrouped = hazard_run.regroup(found)
    sim = hazard_run.simulate(found, u, ceilings, NO_CAP, regrouped=regrouped)
    flags = {(c, "x"): CountyFlags(None, False, 10) for c in fips}
    per = aggregate.outcome_draws(sim, flags, "permits_authorized", "")
    want = {"x": (per.diff[("x", "")], per.today[("x", "")])}
    hz = SimpleNamespace(
        params=dict.fromkeys(fips, params), prior=prior, beta=0.0, r_ranges=None,
        found=found, regrouped=regrouped, hd=hd,
    )  # fmt: skip
    manifest = SimpleNamespace(seed=SYN_SEED, scenarios=["x"],
                               outcome_metric="permits_authorized")  # fmt: skip
    h = SimpleNamespace(manifest=manifest, s=s, fips=fips, hz=hz, ceilings=ceilings,
                        methods=NO_CAP, plat=None, flags=flags)  # fmt: skip
    return sensitivity.Model(h, alpha), want  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def syn() -> tuple[sensitivity.Model, dict[str, tuple[np.ndarray, np.ndarray]]]:
    return _synthetic()


def test_the_given_uniform_path_equals_the_seeded_path(syn: Any) -> None:
    model, want = syn
    got = model.outcome(*model.run_inputs())
    assert np.abs(want["x"][0]).max() > 0 and want["x"][0].std() > 0
    for s in want:
        np.testing.assert_array_equal(got[s][0], want[s][0])
        np.testing.assert_array_equal(got[s][1], want[s][1])


def test_the_wrapper_reproduces_the_runs_outcome_draws(
    model: sensitivity.Model, run: Path
) -> None:
    got = model.outcome(*model.run_inputs())
    want = read_outcome_draws(run)
    assert want is not None
    assert sorted(got) == sorted(s for s, c in want.diff if c == STATE)
    for s, (diff, today) in got.items():
        np.testing.assert_array_equal(diff, want.diff[(s, STATE)])
        np.testing.assert_array_equal(today, want.today[(s, STATE)])


def test_rows_are_evaluated_alike_in_any_block_size(syn: Any) -> None:
    model = syn[0]
    u, z = model.run_inputs()
    whole = model.outcome(u, z)
    small = dataclasses.replace(model, block=7).outcome(u, z)
    for s in whole:
        np.testing.assert_allclose(small[s][0], whole[s][0], rtol=0, atol=1e-9)


def test_left_out_columns_do_not_reach_the_headline(syn: Any) -> None:
    model = syn[0]
    u, z = model.run_inputs()
    base = model.outcome(u, z)
    moved = u.copy()
    rng = np.random.default_rng(3)
    for col in sensitivity.LEFT_OUT:
        moved[:, col] = rng.random(len(moved))
    again = model.outcome(moved, z)
    for s in base:
        np.testing.assert_array_equal(again[s][0], base[s][0])


def test_the_shock_columns_do_reach_the_headline(syn: Any) -> None:
    model = syn[0]
    u, z = model.run_inputs()
    base = model.outcome(u, z)
    again = model.outcome(u, z + 1.0)
    assert any(not np.array_equal(again[s][0], base[s][0]) for s in base)


def test_alpha_that_varies_by_draw_is_refused() -> None:
    a = np.full((8, 1, 3), -2.0)
    assert sensitivity.draw_free_alpha(a).shape == (1, 3)
    a[3, 0, 1] = -2.5
    with pytest.raises(ValueError, match="refit per point"):
        sensitivity.draw_free_alpha(a)


def test_unfit_cells_stay_unfit() -> None:
    a = np.full((4, 1, 2), np.nan)
    a[:, 0, 0] = -3.0
    got = sensitivity.draw_free_alpha(a)
    assert got[0, 0] == -3.0 and np.isnan(got[0, 1])


def test_a_bad_uniform_matrix_is_refused(model: sensitivity.Model) -> None:
    u, z = model.run_inputs()
    with pytest.raises(ValueError, match="64 columns"):
        model.outcome(u[:, :10], z)
    with pytest.raises(ValueError, match="county z"):
        model.outcome(u, z[:5])
