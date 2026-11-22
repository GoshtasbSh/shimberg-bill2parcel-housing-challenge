"""Tests of method-variant runs (AMENDMENT-A2 A2-M5, session V25b WP2): the variant
axis is layers | methods, one axis per variant. A method variant changes one slot of
the methods map; its run_hash differs from the parent's only by that map, switching
back reproduces the parent byte for byte, and an unregistered or uncited id is
refused. Session V25b made them (test first); every number is planted, never real."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import methods, runhash, runs
from b2p.runs import reproduce, run_simulation, run_variant
from synth_store import (
    ILLUSTRATIVE_CHANGES,
    build_sample,
    write_illustrative_assumptions,
)
from test_fitted import _protocol
from test_v21_run_v2 import DRAWS, SCENARIOS, V2, planted

NONE = "demand_ceiling=none"
DEFAULT = methods.default_methods()
NONE_MAP = {**DEFAULT, "demand_ceiling": "none@1.0.0"}


# ---- the method change against the parent's map ----------------------------------


def test_a_change_sets_one_slot_to_its_registered_version() -> None:
    assert methods.variant_map(DEFAULT, NONE) == NONE_MAP
    assert methods.variant_map(DEFAULT, "demand_ceiling=none@1.0.0") == NONE_MAP
    assert methods.variant_map(NONE_MAP, "demand_ceiling=bebr_identity") == DEFAULT


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("demand_ceiling", "not <slot>=<id>"),
        ("demand_ceiling=none,option_rule=max_g", "not <slot>=<id>"),
        ("no_slot=none", "no method slot"),
        ("demand_ceiling=nope", "unknown method"),
        ("demand_ceiling=none@9.9.9", "not the registered version"),
        ("option_rule=max_units", "no hazard callable"),
        ("option_rule=mnl", "unknown method"),  # A2-M10: not registered
        ("demand_ceiling=bebr_identity", "already"),
    ],
)
def test_a_bad_or_unchanged_method_is_refused(change: str, why: str) -> None:
    with pytest.raises(ValueError, match="refused") as got:
        methods.variant_map(DEFAULT, change)
    assert why in str(got.value)


def test_an_uncited_method_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = methods.REGISTRY["demand_ceiling"]["none"]
    for cites in ((), ("no-such-row",)):
        bare = dataclasses.replace(spec, id="bare", citation_ids=cites)
        monkeypatch.setitem(methods._CEILINGS, "bare", bare)
        with pytest.raises(ValueError, match="refused: method demand_ceiling=bare"):
            methods.variant_map(DEFAULT, "demand_ceiling=bare")


def test_a_map_off_the_defaults_is_stamped_and_the_defaults_are_not() -> None:
    assert methods.variant_labels(DEFAULT) == []
    assert methods.variant_labels(NONE_MAP) == [
        methods.METHOD_LABEL,
        methods.NOT_BACKTESTED,
        "demand_ceiling=none@1.0.0 in place of the pre-registered bebr_identity@1.0.0",
    ]
    assert methods.METHOD_LABEL == "method sensitivity, not a policy effect"


# ---- a planted 2.x parent and its method variant ---------------------------------


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return Path(build_sample(tmp_path_factory.mktemp("m-sample") / "data"))


@pytest.fixture(scope="module")
def assumptions(data: Path) -> Path:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = data / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def mp() -> Any:
    patch = pytest.MonkeyPatch()
    yield patch
    patch.undo()


@pytest.fixture(scope="module")
def sha(tmp_path_factory: pytest.TempPathFactory, mp: pytest.MonkeyPatch) -> str:
    from b2p import fitted

    tmp = tmp_path_factory.mktemp("m-fitted")
    path, sha_path = _protocol(tmp, 0.12)
    mp.setattr(runs, "FITTED_DIR", tmp / "fitted")
    mp.setattr(runs, "FITTED_PROTOCOL", (path, sha_path))
    return fitted.write(planted("12001"), tmp / "fitted", path, sha_path).stem.split(
        "-"
    )[1]


@pytest.fixture(scope="module")
def seen() -> list[dict[str, Any]]:
    return []


@pytest.fixture(scope="module")
def spy(mp: pytest.MonkeyPatch, seen: list[dict[str, Any]]) -> None:
    real = runhash.run_hash

    def record(fields: Any) -> str:
        seen.append(json.loads(json.dumps(fields)))
        return real(fields)

    mp.setattr(runs, "run_hash", record)


@pytest.fixture(scope="module")
def parent(
    data: Path, assumptions: Path, sha: str, spy: None,
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    return run_simulation(
        [11], SCENARIOS, tmp_path_factory.mktemp("m-runs"), draws=DRAWS, seed=7,
        data=data, assumptions=assumptions, fitted={"12001": sha},
        allow_planted=True,
    )  # fmt: skip


@pytest.fixture(scope="module")
def variant(parent: Path, data: Path) -> Path:
    return run_variant(parent, method=NONE, data=data)


def _manifest(folder: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads((folder / "manifest.json").read_text("utf-8"))
    return body


def test_the_variant_hash_differs_from_its_parent_only_by_the_methods_map(
    parent: Path, variant: Path, seen: list[dict[str, Any]]
) -> None:
    assert variant.name != parent.name and variant.parent == parent.parent
    first, second = seen[0], seen[-1]
    assert first.pop("methods") == DEFAULT
    assert second.pop("methods") == NONE_MAP
    assert second == first


def test_the_variant_records_its_parent_map_and_stamps(
    parent: Path, variant: Path
) -> None:
    m = _manifest(variant)
    assert m["methods"] == NONE_MAP
    assert m["methods_ref"] == runhash.methods_ref(NONE_MAP)
    assert m["method_variant"] == {
        "parent": parent.name,
        "methods": {"demand_ceiling": "none@1.0.0"},
        "labels": methods.variant_labels(NONE_MAP),
    }
    assert "layer_variant" not in m
    log = (variant / "run.log").read_text(encoding="utf-8")
    assert f"label: {methods.METHOD_LABEL}" in log
    assert "method_variant" not in _manifest(parent)


def test_the_method_variant_is_appended_to_the_runs_index(
    parent: Path, variant: Path
) -> None:
    rows = json.loads((parent.parent / "index.json").read_text(encoding="utf-8"))
    row = next(r for r in rows["variants"] if r["run_id"] == variant.name)
    assert row == {
        "run_id": variant.name,
        "parent_run_hash": parent.name,
        "variant_kind": "methods",
        "change": NONE,
        "methods": NONE_MAP,
    }


def test_the_same_2_x_inputs_reuse_the_folder(
    parent: Path, data: Path, assumptions: Path, sha: str
) -> None:
    # Found by V25b WP2: places.parquet and atoms/ are sha-only outputs (D-4.9), so
    # the reuse check refused every existing 2.x folder ("lists other outputs").
    again = run_simulation(
        [11], SCENARIOS, parent.parent, draws=DRAWS, seed=7, data=data,
        assumptions=assumptions, fitted={"12001": sha}, allow_planted=True,
    )  # fmt: skip
    assert again == parent


def test_switching_the_method_back_reproduces_the_parent(
    parent: Path, variant: Path, data: Path
) -> None:
    before = {p.relative_to(parent): p.read_bytes() for p in parent.rglob("*")
              if p.is_file()}  # fmt: skip
    assert run_variant(variant, method="demand_ceiling=bebr_identity", data=data) == (
        parent
    )
    after = {p.relative_to(parent): p.read_bytes() for p in parent.rglob("*")
             if p.is_file()}  # fmt: skip
    assert after == before  # the parent is never edited


def test_a_variant_changes_exactly_one_axis(parent: Path, data: Path) -> None:
    before = sorted(p.name for p in parent.parent.iterdir())
    with pytest.raises(ValueError, match="exactly one axis"):
        run_variant(parent, "-flood-nfhl", data=data, method=NONE)
    with pytest.raises(ValueError, match="exactly one axis"):
        run_variant(parent, data=data)
    with pytest.raises(ValueError, match="refused: unknown method"):
        run_variant(parent, method="demand_ceiling=nope", data=data)
    assert sorted(p.name for p in parent.parent.iterdir()) == before


def test_a_layer_variant_of_a_method_variant_keeps_its_methods(
    variant: Path, data: Path, seen: list[dict[str, Any]]
) -> None:
    both = run_variant(variant, "-flood-nfhl", data=data)
    m = _manifest(both)
    assert m["methods"] == NONE_MAP
    assert m["layer_variant"]["layers_off"] == ["flood-nfhl"]
    assert m["layer_variant"]["parent"] == variant.name
    assert m["method_variant"]["methods"] == {"demand_ceiling": "none@1.0.0"}
    assert seen[-1]["methods"] == NONE_MAP


def test_reproduce_of_a_method_variant_passes(variant: Path, data: Path) -> None:
    assert reproduce(variant, data=data).matches


def test_a_method_map_on_a_1_x_set_is_refused(tmp_path: Path) -> None:
    root = build_sample(tmp_path / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    with pytest.raises(ValueError, match="refused: a method variant needs a 2.x"):
        run_simulation(
            [11], ["fees-benchmark"], tmp_path / "runs", draws=DRAWS, seed=7,
            data=root, assumptions=root / "illustrative.yaml", methods_map=NONE_MAP,
        )  # fmt: skip
    assert not (tmp_path / "runs").exists() or not any((tmp_path / "runs").iterdir())


def test_run_variant_cli_takes_one_method_and_refuses_two_axes(
    parent: Path, variant: Path, data: Path,
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from b2p.cli import main

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    assert main(["run", "variant", "--parent", str(parent), "--method", NONE]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[0] == str(variant)
    assert f"label: {methods.METHOD_LABEL}" in out
    with pytest.raises(SystemExit):
        main(["run", "variant", "--parent", str(parent), "--method", NONE,
              "--layers=-flood-nfhl"])  # fmt: skip


def test_the_method_delta_carries_its_kind_label_and_replicate_se(
    parent: Path, variant: Path
) -> None:
    import numpy as np
    from b2p import rqmc, variant_delta
    from b2p.outcome_draws import read_outcome_draws

    fig = variant_delta.variant_delta(variant)
    assert fig.variant_kind == "methods" and fig.label == methods.METHOD_LABEL
    assert fig.methods_changed == {"demand_ceiling": "none@1.0.0"}
    assert fig.title == (
        "effect of demand_ceiling=none@1.0.0 in place of bebr_identity@1.0.0 on the "
        "bill's change in homes"
    )
    assert methods.NOT_BACKTESTED in fig.labels
    va, pa_ = read_outcome_draws(variant), read_outcome_draws(parent)
    assert va is not None and pa_ is not None
    rep = np.repeat(np.arange(rqmc.REPLICATES), DRAWS // rqmc.REPLICATES)
    for r in fig.rows:
        k = (r.scenario, r.county_fips)
        s = rqmc.summary(va.diff[k] - pa_.diff[k], rep)
        assert (r.se_mean, r.se_median, r.se_p10, r.se_p90) == (
            s.se_mean, s.se_median, s.se_p10, s.se_p90,
        )  # fmt: skip
        assert r.quantile_se_label == rqmc.APPROXIMATE
    assert fig.se_note is None


def test_a_2_x_layer_variant_gives_its_layer_set_to_the_atoms(
    parent: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # checker 2026-11-22 (B1): the hazard path read the stop classes with no layer set
    real = runs.run_atoms
    got: list[Any] = []

    def spy(*args: Any, **kw: Any) -> Any:
        got.append(tuple(kw.get("layers_off", ())))
        return real(*args, **kw)

    monkeypatch.setattr(runs, "run_atoms", spy)
    folder = run_variant(parent, "-transit-ntad", data=data)
    assert got and all(x == ("transit-ntad",) for x in got)
    got.clear()
    runs.run_sweep(folder, data)  # the variant's beta sweep reads its layer set too
    assert got and all(x == ("transit-ntad",) for x in got)


def test_the_variant_stamps_sit_beside_the_2_x_headline(
    parent: Path, variant: Path, data: Path
) -> None:
    # checker 2026-11-22: the stamps reach the headline through the fit notes
    from b2p import layerset

    assert methods.METHOD_LABEL in _manifest(variant)["fit_notes"]
    assert methods.METHOD_LABEL not in _manifest(parent)["fit_notes"]
    off = run_variant(parent, "-flood-nfhl", data=data)
    notes = _manifest(off)["fit_notes"]
    assert layerset.SENSITIVITY_LABEL in notes
    assert layerset.fallbacks()["flood-nfhl"].text in notes


# ---- lead re-check 2026-11-22: reproduce --from-atoms of a variant ------------------


def test_from_atoms_reproduces_a_method_variant(variant: Path, data: Path) -> None:
    # (a) the variant's stamps are in its se.json fit notes; the remake adds them too
    report = runs.reproduce_from_atoms(variant, data)
    assert report.mismatched == [] and report.matches


def test_from_atoms_reproduces_a_layer_variant(parent: Path, data: Path) -> None:
    off = run_variant(parent, "-flood-nfhl", data=data)
    report = runs.reproduce_from_atoms(off, data)
    assert report.mismatched == [] and report.matches


@pytest.fixture(scope="module")
def plat_parent(
    data: Path, assumptions: Path, sha: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    """A planted parent whose new plats (2,000 a year, planted) exceed the sample's
    BEBR ceiling (1,389.2 a year): the ceiling binds under bebr_identity and not
    under none, so the method map changes the outputs. Its fitted file goes next to
    the module's (sha), so every run of the module stays readable."""
    from b2p import fitted

    f = dataclasses.replace(
        planted("12001"), new_plat_units_per_year=[2000.0, 0.0, 0.0, 0.0]
    )
    path, sha_path = runs.FITTED_PROTOCOL
    plat = fitted.write(f, runs.FITTED_DIR, path, sha_path).stem.split("-")[1]
    assert plat != sha
    return run_simulation(
        [11], SCENARIOS, tmp_path_factory.mktemp("plat-runs"), draws=DRAWS, seed=7,
        data=data, assumptions=assumptions, fitted={"12001": plat},
        allow_planted=True,
    )  # fmt: skip


def test_from_atoms_rebuilds_a_method_variant_with_its_own_map(
    plat_parent: Path, data: Path
) -> None:
    # (b) the remake read the defaults (resolve_methods(s)), not the run's map
    v = run_variant(plat_parent, method=NONE, data=data)
    assert (v / "state.json").read_bytes() != (plat_parent / "state.json").read_bytes()
    report = runs.reproduce_from_atoms(v, data)
    assert report.mismatched == [] and report.matches
    assert runs.reproduce_from_atoms(plat_parent, data).matches


# ---- lead re-check lows -----------------------------------------------------------


def test_the_delta_se_path_on_a_non_zero_2_x_delta_pins_its_sign(
    parent: Path, variant: Path, tmp_path: Path
) -> None:
    """The sample's 2.x outcomes are 0, so the variant's per-draw outcomes are
    replaced by planted positive ones (copies of both folders; never real)."""
    import shutil

    import numpy as np
    from b2p import rqmc, variant_delta
    from b2p.outcome_draws import read_outcome_draws, write_outcome_draws

    p, v = tmp_path / parent.name, tmp_path / variant.name
    shutil.copytree(parent, p)
    shutil.copytree(variant, v)
    d = read_outcome_draws(v)
    assert d is not None
    bump = 5.0 + np.arange(DRAWS) % 7  # planted, every draw positive
    for k in d.diff:
        d.diff[k] = d.diff[k] + bump
    write_outcome_draws(v, d)
    fig = variant_delta.variant_delta(v)
    rep = np.repeat(np.arange(rqmc.REPLICATES), DRAWS // rqmc.REPLICATES)
    want = rqmc.summary(bump, rep)
    assert fig.rows
    for r in fig.rows:
        assert r.median > 0 and r.p10 > 0 and r.p90 >= r.median
        assert r.mean == pytest.approx(float(bump.mean()))
        assert (r.se_mean, r.se_median) == (want.se_mean, want.se_median)
        assert r.se_mean is not None and r.se_mean > 0


def test_an_unknown_data_action_is_an_error_never_an_unregister(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import argparse

    from b2p import cli

    def boom(*a: Any, **k: Any) -> int:
        raise AssertionError("an unknown action fell through to unregister")

    monkeypatch.setattr(cli, "_data_unregister", boom)
    assert cli._data("no-such-action", argparse.Namespace(id="x")) == 1
    assert "unknown action" in capsys.readouterr().err


def test_a_delta_that_restores_a_layer_says_so_in_its_labels(
    parent: Path, data: Path
) -> None:
    from b2p import variant_delta

    # zoning-verified: no other test of this module removes it alone, so the
    # restored run is not a reused folder with another recorded parent

    both = run_variant(run_variant(parent, "-flood-nfhl", data=data),
                       "-zoning-verified", data=data)  # fmt: skip
    back = run_variant(both, "+flood-nfhl", data=data)
    fig = variant_delta.variant_delta(back, both)
    assert fig.layers_on == ["flood-nfhl"]
    assert variant_delta.restored_label("flood-nfhl") in fig.labels
