# These tests check the `b2p sensitivity` job (V26 WP3, B14, D-1.25): the model
# wrapper that evaluates a 2.x run's state five-year bill minus today total on any
# uniform matrix, at the registered beta 0 with the run's own fitted alpha. Session
# V26-sobol made them; every number is planted on the synthetic sample, never real.
# ruff: noqa: F811 (pytest fixtures imported from test_v21_run_v2 are parameters)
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
    paths0: None, reg0: dict[str, Path], data: Path, assumptions: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    f = fitted.write(planted("12001"), reg0["dir"], reg0["protocol"], reg0["sha"])
    out = go(tmp_path_factory.mktemp("runs0"), data, assumptions, f.stem.split("-")[1])
    return Path(out)


@pytest.fixture(scope="module")
def model(run: Path, data: Path) -> sensitivity.Model:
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


# ---- the job (WP-B, WP-D) ----------------------------------------------------------


def _small(tmp: Path, **over: Any) -> Path:
    """The registered addendum with a small design (16 points), for test speed."""
    import yaml

    raw = yaml.safe_load(sensitivity.ADDENDUM.read_text(encoding="utf-8"))
    raw.update(points=16, **over)
    raw["convergence"]["prefixes"] = [4, 8, 16]
    p = tmp / "addendum.yaml"
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return p


def test_the_job_writes_its_record_next_to_the_runs(
    run: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.manifests import load_run_manifest

    add = _small(tmp_path)
    out = sensitivity.run_sensitivity(run, data, addendum=add)
    m = load_run_manifest(run / "manifest.json")
    assert out == run.parent / "analyses" / str(m.run_hash) / (
        "sobol_saltelli_jansen@1.0.0.json"
    )
    rec = sensitivity.SensitivityRecord.model_validate_json(out.read_text("utf-8"))
    assert rec.schema_version == "sensitivity.v1"
    assert (rec.run_id, rec.run_hash) == (m.run_id, m.run_hash)
    assert rec.addendum_sha256 == hashlib.sha256(add.read_bytes()).hexdigest()
    assert (rec.points, rec.replicates, rec.seed, rec.beta) == (16, 8, 20261122, 0.0)
    assert rec.model_runs == 16 * 8 * (2 + 7)
    assert sensitivity.BETA0_LABEL in rec.labels
    assert sensitivity.SHARES_LABEL in rec.labels
    assert sensitivity.PLANTED_LABEL in rec.labels
    assert BETA0 == sensitivity.BETA0_LABEL
    assert BY_CONSTRUCTION in rec.labels  # the lead's words, 2026-11-22
    assert {x.input for x in rec.left_out} >= {"local_veto_probability"}
    assert [g.id for g in rec.groups] == [f"G{i}" for i in range(1, 8)]
    assert {(o.scenario, o.output) for o in rec.outputs} == {
        ("fees-benchmark", "effect"),
        ("fees-benchmark", "meaningful"),
    }
    # the sample has no valid option: every output is 0, so none has shares
    want = {"effect": sensitivity.ROUNDING, "meaningful": sensitivity.ZERO_VARIANCE}
    assert all(o.not_computed == want[o.output] for o in rec.outputs)
    # a second call reads the record, never the model again
    monkeypatch.setattr(sensitivity, "model_of", _never)
    assert sensitivity.run_sensitivity(run, data, addendum=add) == out


BETA0 = (
    "at the registered beta 0, cost and finance inputs do not enter the start rate; "
    "sensitivity at beta > 0 needs a refit per point and is not computed"
)
BY_CONSTRUCTION = (
    "at beta 0 the option's cost and finance inputs do not enter the outcome, so "
    "their indices are 0 by construction"
)


def _never(*a: Any, **k: Any) -> Any:
    raise AssertionError("the cached record was not used")


def test_another_addendum_under_the_same_version_is_refused(
    run: Path, data: Path, tmp_path: Path
) -> None:
    sensitivity.run_sensitivity(run, data, addendum=_small(tmp_path))
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError, match="addendum"):
        sensitivity.run_sensitivity(run, data, addendum=_small(other, seed=7))


def test_the_synthetic_model_gives_shares_and_zero_for_inputs_it_never_reads(
    syn: Any,
) -> None:
    model = syn[0]
    a, _ = sensitivity.load_addendum(sensitivity.ADDENDUM)
    a = a.model_copy(update={"points": 64})
    got = sensitivity.outputs_of(model, a, share=0.01)
    eff = got[("x", "effect")]
    assert eff["not_computed"] is None
    by = {a.groups[r["group"]].id: r for r in eff["indices"]}
    # the shock group carries the variance; ADU and parking inputs never reach it
    assert by["G5"]["total"] > 0.5
    for gid in ("G6", "G7"):
        assert by[gid]["first"] == 0.0 and by[gid]["total"] == 0.0
    mean = model.outcome(*model.run_inputs())["x"][0].mean()
    assert eff["mean"] == pytest.approx(mean, rel=0.5)
    meaningful = got[("x", "meaningful")]
    assert 0.0 <= meaningful["mean"] <= 1.0


def test_b2p_sensitivity_writes_the_record_and_prints_its_path(
    run: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from b2p import cli

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    add = _small(tmp_path)
    assert cli.main(["sensitivity", "--run", str(run), "--addendum", str(add)]) == 0
    out = capsys.readouterr().out
    assert str(sensitivity.record_path(run)) in out
    assert "fees-benchmark effect: not computed" in out
    rec = sensitivity.read_record(run)
    assert rec is not None and rec.run_id == run.name


def test_b2p_sensitivity_refuses_a_missing_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p import cli

    assert cli.main(["sensitivity", "--run", str(tmp_path / "nope")]) == 1
    assert "b2p sensitivity:" in capsys.readouterr().err
