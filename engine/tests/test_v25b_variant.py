"""Tests of layer-variant runs (AMENDMENT-A1 A1-4, session V25b WP1). A variant run
turns layers off with their declared fallbacks and never edits its parent. Its run_hash
differs from the parent's only by the layer set, turning the layer back on reproduces
the parent byte for byte, and a layer with no fallback is refused. Session V25b made
them (test first, lead decisions Q1 to Q4 of 2026-11-22)."""

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p import layerset, runhash, runs
from b2p.pipeline import RunSettings, _settings_json
from synth_store import build_sample, write_illustrative_assumptions
from test_runhash import DRAWS, SCENARIOS

ZONING = "zoning-verified"


# ---- the declared fallbacks -------------------------------------------------------


def test_every_approved_fallback_layer_is_declared_and_the_core_layers_refuse() -> None:
    fall = layerset.fallbacks()
    on = ["zoning-verified", "flood-nfhl", "transit-gtfs", "transit-ntad"]
    on += ["impact-fees", "acsc-boundaries", "nfip-policies", "oir-premiums"]
    for lid in on:
        assert fall[lid].kind == "fallback" and fall[lid].text, lid
    for lid in ("parcels-fgio", "nal-dor", "counties-census", "places-census",
                "permits-bps", "construction-cost-bps", "bebr-projections",
                "rents-acs", "millage-dor"):  # fmt: skip
        assert fall[lid].kind == "none" and fall[lid].text, lid


@pytest.mark.parametrize("lid", ["parcels-fgio", "bebr-projections", "rents-acs"])
def test_a_no_fallback_layer_is_refused_with_its_reason(lid: str) -> None:
    reason = layerset.fallbacks()[lid].text
    with pytest.raises(ValueError, match="refused") as got:
        layerset.check([lid])
    assert reason in str(got.value)


def test_an_unknown_or_undeclared_layer_is_refused() -> None:
    with pytest.raises(ValueError, match="refused: no layer"):
        layerset.check(["no-such-layer"])
    undeclared = sorted(set(layerset.layer_ids()) - set(layerset.fallbacks()))
    if undeclared:
        with pytest.raises(ValueError, match="declares no fallback"):
            layerset.check([undeclared[0]])


def test_the_layer_set_is_sorted_and_unique() -> None:
    assert layerset.check(["flood-nfhl", ZONING, "flood-nfhl"]) == (
        "flood-nfhl",
        ZONING,
    )
    assert layerset.check([]) == ()


def test_a_change_is_read_against_the_parent_set() -> None:
    assert layerset.changed((), "-zoning-verified,-flood-nfhl") == (
        "flood-nfhl",
        ZONING,
    )
    assert layerset.changed((ZONING,), "+zoning-verified") == ()
    with pytest.raises(ValueError, match="refused"):
        layerset.changed((), "zoning-verified")  # no sign
    with pytest.raises(ValueError, match="refused"):
        layerset.changed((), "+zoning-verified")  # already on


# ---- the column fallbacks on the parcels table ------------------------------------


def _table() -> pa.Table:
    return pa.table(
        {
            "co_no": pa.array([11, 11, 11], pa.int16()),
            "parcel_id": ["a", "b", "c"],
            "zoning_class": ["multifamily", "single_family", None],
            "zoning_source": ["verified", "proxy", None],
            "zoning_code": ["0103RMF8", None, None],
            "flood_zone": ["AE", "X", None],
            "sfha": [True, False, None],
            "in_acsc": [False, True, None],
            "acsc_name": [None, "Green Swamp", None],
            "transit_dist_m": [120.0, None, 900.0],
            "transit_within_1mi": [True, None, True],
            "just_value": [1.0, 2.0, 3.0],
        }
    )


def test_no_layer_off_returns_the_table_unchanged() -> None:
    t = _table()
    assert layerset.apply(t, ()) is t


def test_zoning_verified_off_takes_the_proxy_class() -> None:
    proxy = pa.array(["commercial", "single_family", None])
    got = layerset.apply(_table(), (ZONING,), proxy_class=proxy)
    assert got["zoning_class"].to_pylist() == ["commercial", "single_family", None]
    assert got["zoning_source"].to_pylist() == ["proxy", "proxy", None]
    assert got["zoning_code"].to_pylist() == [None, None, None]
    assert got["just_value"].equals(_table()["just_value"])


def test_zoning_verified_off_drops_the_compatibility_distance() -> None:
    # checker 2026-11-22 (B3): compat_dist_m comes from the verified zoning codes, so
    # a build without verified zoning has none and no compatibility rule applies
    t = _table().append_column("compat_dist_m", pa.array([10.0, 50.0, None]))
    got = layerset.apply(t, (ZONING,), proxy_class=pa.array(["a", "b", None]))
    assert got["compat_dist_m"].to_pylist() == [None, None, None]
    assert got.schema.field("compat_dist_m").type == pa.float64()
    kept = layerset.apply(t, ("flood-nfhl",))
    assert kept["compat_dist_m"].to_pylist() == [10.0, 50.0, None]


def test_zoning_verified_off_without_the_proxy_column_is_refused() -> None:
    with pytest.raises(ValueError, match="refused"):
        layerset.apply(_table(), (ZONING,))


def test_flood_acsc_and_transit_off_read_as_no_data() -> None:
    off = ("acsc-boundaries", "flood-nfhl", "transit-gtfs")
    got = layerset.apply(_table(), off)
    for c in ("flood_zone", "sfha", "in_acsc", "acsc_name", "transit_dist_m",
              "transit_within_1mi"):  # fmt: skip
        assert got[c].null_count == got.num_rows, c
        assert got[c].type == _table()[c].type, c
    for c in ("zoning_class", "zoning_source", "zoning_code", "just_value"):
        assert got[c].equals(_table()[c]), c


def test_a_view_layer_off_hides_its_view_only() -> None:
    assert layerset.hidden_views(("impact-fees",)) == {"impact_fees"}
    assert layerset.hidden_views(("nfip-policies", "oir-premiums")) == {
        "nfip_policies",
        "oir_premiums",
    }
    assert layerset.hidden_views((ZONING,)) == set()


def test_every_layer_off_is_stamped() -> None:
    off = layerset.check([ZONING, "flood-nfhl"])
    stamps = layerset.labels(off)
    assert len(stamps) == 3
    assert stamps[0] == layerset.SENSITIVITY_LABEL
    assert all(s for s in stamps)


# ---- the run identity (Q4) ----------------------------------------------------------


def test_the_settings_json_holds_the_layer_set_only_when_not_empty() -> None:
    from b2p.assumptions import load_assumptions
    from b2p.pipeline import ASSUMPTIONS

    a = load_assumptions(ASSUMPTIONS)
    parent = _settings_json(RunSettings().filled(a))
    child = _settings_json(RunSettings(layers_off=(ZONING,)).filled(a))
    assert "layers_off" not in parent
    assert child.pop("layers_off") == [ZONING]
    assert child == parent


def test_run_settings_refuse_a_no_fallback_layer() -> None:
    with pytest.raises(ValueError, match="refused"):
        RunSettings(layers_off=("parcels-fgio",))


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("v25b") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


@pytest.fixture(scope="module")
def seen() -> list[dict[str, Any]]:
    return []


@pytest.fixture(scope="module")
def parent(
    data: Path,
    tmp_path_factory: pytest.TempPathFactory,
    seen: list[dict[str, Any]],
) -> Path:
    mp = pytest.MonkeyPatch()
    real = runhash.run_hash

    def spy(fields: Any) -> str:
        seen.append(json.loads(json.dumps(fields)))
        return real(fields)

    mp.setattr(runs, "run_hash", spy)
    try:
        return Path(runs.run_simulation(
            [11], list(SCENARIOS), tmp_path_factory.mktemp("runs"), draws=DRAWS,
            seed=7, data=data, assumptions=data / "illustrative.yaml",
        ))  # fmt: skip
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def variant(parent: Path, data: Path, seen: list[dict[str, Any]]) -> Path:
    mp = pytest.MonkeyPatch()
    real = runhash.run_hash

    def spy(fields: Any) -> str:
        seen.append(json.loads(json.dumps(fields)))
        return real(fields)

    mp.setattr(runs, "run_hash", spy)
    try:
        return runs.run_variant(parent, "-zoning-verified", data=data)
    finally:
        mp.undo()


def test_the_variant_hash_differs_from_its_parent_only_by_the_layer_set(
    parent: Path, variant: Path, seen: list[dict[str, Any]]
) -> None:
    assert variant.name != parent.name and variant.parent == parent.parent
    first, second = seen[0], seen[-1]
    assert second["inputs"]["settings"].pop("layers_off") == [ZONING]
    assert "layers_off" not in first["inputs"]["settings"]
    assert second == first


def test_the_variant_changes_the_outputs_the_fallback_reaches(
    parent: Path, variant: Path
) -> None:
    pm = json.loads((parent / "manifest.json").read_text(encoding="utf-8"))
    vm = json.loads((variant / "manifest.json").read_text(encoding="utf-8"))
    assert pm["outputs"] != vm["outputs"]  # the synthetic store has verified zoning


def test_the_variant_records_its_parent_and_stamps(parent: Path, variant: Path) -> None:
    m = json.loads((variant / "manifest.json").read_text(encoding="utf-8"))
    assert m["layer_variant"]["parent"] == parent.name
    assert m["layer_variant"]["layers_off"] == [ZONING]
    assert layerset.SENSITIVITY_LABEL in m["layer_variant"]["labels"]
    log = (variant / "run.log").read_text(encoding="utf-8")
    assert f"label: {layerset.SENSITIVITY_LABEL}" in log
    pm = json.loads((parent / "manifest.json").read_text(encoding="utf-8"))
    assert pm.get("layer_variant") is None


def test_the_variant_is_appended_to_the_runs_index(parent: Path, variant: Path) -> None:
    rows = json.loads((parent.parent / "index.json").read_text(encoding="utf-8"))
    row = next(r for r in rows["variants"] if r["run_id"] == variant.name)
    assert row == {
        "run_id": variant.name,
        "parent_run_hash": parent.name,
        "variant_kind": "layers",
        "change": "-zoning-verified",
        "layers_off": [ZONING],
    }


def test_turning_the_layer_back_on_reproduces_the_parent(
    parent: Path, variant: Path, data: Path
) -> None:
    before = {p.relative_to(parent): p.read_bytes() for p in parent.rglob("*")
              if p.is_file()}  # fmt: skip
    back = runs.run_variant(variant, "+zoning-verified", data=data)
    assert back == parent
    after = {p.relative_to(parent): p.read_bytes() for p in parent.rglob("*")
             if p.is_file()}  # fmt: skip
    assert after == before  # the parent is never edited


def test_a_fresh_run_with_the_same_layer_set_is_byte_identical(
    variant: Path, data: Path, tmp_path: Path
) -> None:
    again = runs.run_simulation(
        [11], list(SCENARIOS), tmp_path, draws=DRAWS, seed=7, data=data,
        assumptions=data / "illustrative.yaml", layers_off=(ZONING,),
    )  # fmt: skip
    assert again.name == variant.name
    for p in variant.rglob("*"):
        if p.is_file() and p.name not in {
            "manifest.json",
            "run.log",
            "run.json",
        }:  # timings
            assert (again / p.relative_to(variant)).read_bytes() == p.read_bytes(), p


def test_a_variant_of_a_no_fallback_layer_is_refused_and_writes_nothing(
    parent: Path, data: Path
) -> None:
    before = sorted(p.name for p in parent.parent.iterdir())
    with pytest.raises(ValueError, match="refused"):
        runs.run_variant(parent, "-parcels-fgio", data=data)
    assert sorted(p.name for p in parent.parent.iterdir()) == before


# ---- the CLI (lead Q1: stateless, writes nothing in data/) -----------------------


def test_data_disable_prints_the_variant_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from b2p.cli import main

    assert main(["data", "disable", "flood-nfhl"]) == 0
    out = capsys.readouterr().out
    assert "b2p run variant --parent <run folder> --layers=-flood-nfhl" in out
    assert layerset.fallbacks()["flood-nfhl"].text in out


def test_data_disable_refuses_a_no_fallback_layer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from b2p.cli import main

    assert main(["data", "disable", "parcels-fgio"]) == 1
    assert layerset.fallbacks()["parcels-fgio"].text in capsys.readouterr().err


def test_run_variant_cli_writes_the_variant_and_prints_its_folder(
    parent: Path,
    variant: Path,
    data: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p.cli import main

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    assert main(["run", "variant", "--parent", str(parent),
                 "--layers=-zoning-verified"]) == 0  # fmt: skip
    assert capsys.readouterr().out.strip().splitlines()[0] == str(variant)


_USER = {
    "name": "A user flood layer",
    "id": "user-flood",
    "source_url": "https://example.org/flood.zip",
    "license": "public domain",
    "join_key": "parcel point in polygon",
    "fields": ["zone"],
    "consumer_steps": ["eligibility"],
    "refresh_cadence": "yearly",
    "access_date": "2026-11-22",
    "feeds_key": "wind_insurance_multiplier",
}


def _form(tmp_path: Path, **changes: Any) -> Path:
    import yaml

    p = tmp_path / "form.yaml"
    p.write_text(yaml.safe_dump({**_USER, **changes}), encoding="utf-8")
    return p


def test_a_user_layer_is_validated_and_copied_to_layers_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.cli import main

    layers = tmp_path / "layers"
    layers.mkdir()
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert main(["data", "add", "--user", "--from", str(_form(tmp_path))]) == 0
    assert (layers / "user" / "user-flood" / "manifest.yaml").is_file()


def test_a_user_layer_is_not_listed_as_an_invalid_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # checker 2026-11-22 (B2): the scan read layers/user/ as a layer named "user"
    from b2p import registry
    from b2p.cli import main

    layers = tmp_path / "layers"
    layers.mkdir()
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    before = main(["data", "validate"])
    capsys.readouterr()
    assert main(["data", "add", "--user", "--from", str(_form(tmp_path))]) == 0
    capsys.readouterr()
    assert [s.id for s in registry.scan(layers)] == []
    assert main(["data", "validate"]) == before
    assert main(["data", "status"]) == 0
    assert "user" not in capsys.readouterr().out.split()


@pytest.mark.parametrize(
    "changes",
    [
        {"source_url": None},
        {"access_date": None},
        {"feeds_key": "no_such_key"},
        {"license": "CC BY-NC 4.0"},
        {"access_date": "2999-01-01"},  # checker low: a date in the future
    ],
)
def test_a_user_layer_without_its_source_date_key_or_free_licence_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changes: dict[str, Any]
) -> None:
    from b2p.cli import main

    layers = tmp_path / "layers"
    layers.mkdir()
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert (
        main(["data", "add", "--user", "--from", str(_form(tmp_path, **changes))]) == 1
    )
    assert not (layers / "user").exists()


def test_data_remove_acts_as_disable_and_writes_nothing(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Lead Q7 option b (A1-4 "b2p data add|remove|disable <id>"): remove is the
    stateless run-variant command; the layer folder and manifest stay. It runs on a
    copy of layers/, so a remove that deletes cannot touch the repo."""
    import shutil

    from b2p.cli import main
    from b2p.registry import layers_dir

    repo = layers_dir()
    copy = tmp_path / "layers"
    shutil.copytree(repo, copy)
    monkeypatch.setenv("B2P_LAYERS_DIR", str(copy))
    layerset._manifests.cache_clear()
    manifest = copy / "flood-nfhl" / "manifest.yaml"
    before = manifest.read_bytes()
    assert main(["data", "remove", "flood-nfhl"]) == 0
    out = capsys.readouterr().out
    assert "b2p run variant --parent <run folder> --layers=-flood-nfhl" in out
    assert manifest.read_bytes() == before
    assert main(["data", "remove", "parcels-fgio"]) == 1
    assert layerset.fallbacks()["parcels-fgio"].text in capsys.readouterr().err
    assert sorted(p.name for p in copy.iterdir()) == sorted(
        p.name for p in repo.iterdir()
    )
    layerset._manifests.cache_clear()


def test_an_empty_layer_set_reads_no_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    """The normal path (no layer off) must not load the 31 manifests (lead perf check,
    cProfile 2026-11-22: 31 extra load_layer calls per run before the fix)."""

    def boom() -> None:
        raise AssertionError("manifests read for an empty layer set")

    monkeypatch.setattr(layerset, "_manifests", boom)
    assert layerset.check(()) == ()
    assert layerset.labels(()) == []
    assert layerset.hidden_views(()) == set()


# ---- the delta Figure (WP2): the paired difference on common draws ---------------


def test_the_layer_delta_is_the_per_draw_paired_difference(
    parent: Path, variant: Path
) -> None:
    import numpy as np
    from b2p import variant_delta
    from b2p.outcome_draws import paired_band, read_outcome_draws

    fig = variant_delta.variant_delta(variant)
    assert fig.variant_kind == "layers" and fig.parent == parent.name
    assert fig.run_id == variant.name and fig.label == layerset.SENSITIVITY_LABEL
    assert fig.title == (
        "effect of removing layer zoning-verified on the bill's change in homes"
    )
    assert fig.layers_off == [ZONING] and fig.methods_changed == {}
    va, pa_ = read_outcome_draws(variant), read_outcome_draws(parent)
    assert va is not None and pa_ is not None
    keys = sorted(k for k in pa_.diff if k[0] != "today")
    assert [(r.scenario, r.county_fips) for r in fig.rows] == keys
    for r in fig.rows:
        k = (r.scenario, r.county_fips)
        today = np.concatenate([va.today[k], pa_.today[k]])
        assert (r.median, r.p10, r.p90) == paired_band(va.diff[k], pa_.diff[k], today)
        assert r.mean == pytest.approx(float(np.mean(va.diff[k] - pa_.diff[k])))
    # a 1.x run has no RQMC replicates, so no SE (D-4.7 needs 16 blocks)
    assert all(r.se_mean is None for r in fig.rows) and fig.se_note


def test_a_delta_against_a_run_that_is_not_its_parent_is_refused(
    parent: Path, variant: Path
) -> None:
    from b2p import variant_delta

    with pytest.raises(ValueError, match="refused: run .* is not a variant"):
        variant_delta.variant_delta(parent)
    with pytest.raises(ValueError, match="refused: .* is not the parent"):
        variant_delta.variant_delta(variant, parent=variant)


def test_a_delta_on_other_draws_is_refused(
    parent: Path, variant: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import outcome_draws, variant_delta

    real = outcome_draws.read_outcome_draws

    def other(folder: Path) -> Any:
        got = real(folder)
        if folder == parent and got is not None:
            return outcome_draws.OutcomeDraws("0" * 64, got.diff, got.today)
        return got

    monkeypatch.setattr(variant_delta, "read_outcome_draws", other)
    with pytest.raises(ValueError, match="refused: .* common draws"):
        variant_delta.variant_delta(variant)


# ---- checker 2026-11-22 on 9a8ce68 (B1): transit-ntad off reaches the atoms --------


def _walk_table(data: Path) -> pa.Table:
    from b2p.pipeline import read_parcels

    t = read_parcels(data, [11])
    n = t.num_rows
    walk = [[100.0, 1000.0, None][i % 3] for i in range(n)]  # planted, never real
    t = t.append_column("walk_dist_basis", pa.array(["network"] * n))
    t = t.append_column("walk_dist_m", pa.array(walk, pa.float64()))
    for name in ("hub_dist_m", "hub_listed_dist_m", "tod_major_dist_m"):
        t = t.append_column(name, pa.array([None] * n, pa.float64()))
    return t


def test_transit_ntad_off_gives_the_atoms_no_stop_class(
    parent: Path, data: Path
) -> None:
    from b2p import atoms as am

    det = next((parent / runs.DETERMINISTIC).iterdir())
    t = _walk_table(data)
    on = am.run_atoms(det, data, place_key=True, table=t)
    off = am.run_atoms(det, data, place_key=True, table=t, layers_off=("transit-ntad",))
    assert len({r.transit for r in on.rows}) == 3  # the planted stop classes
    assert {r.transit for r in off.rows} == {am.TRANSIT_NO_DATA}
    other = am.run_atoms(det, data, place_key=True, table=t, layers_off=(ZONING,))
    assert {r.transit for r in other.rows} == {r.transit for r in on.rows}


# ---- checker 2026-11-22 on 9a8ce68: tests the mutations survived -----------------


def test_transit_ntad_off_reads_its_columns_as_no_stops() -> None:
    from b2p.parcels_view import CLASS_COLUMNS

    cols: dict[str, Any] = {"co_no": pa.array([11, 11], pa.int16())}
    for name, sql in CLASS_COLUMNS:
        if sql == "DOUBLE":
            cols[name] = pa.array([100.0, 900.0])
        else:
            cols[name] = pa.array(["network", "network"])
    got = layerset.apply(pa.table(cols), ("transit-ntad",))
    for name, _sql in CLASS_COLUMNS:
        want = (
            ["no transit-ntad data"] * 2
            if name in ("walk_dist_basis", "tod_major_basis")
            else [None, None]
        )
        assert got[name].to_pylist() == want, name


def _det_run(folder: Path) -> dict[str, Any]:
    det = next((folder / runs.DETERMINISTIC).iterdir())
    body: dict[str, Any] = json.loads((det / "run.json").read_text("utf-8"))
    return body


def test_impact_fees_off_hides_the_fee_rows_from_the_run(
    parent: Path, data: Path
) -> None:
    assert _det_run(parent)["fees"]["rows"] > 0  # the synthetic store has fee rows
    off = runs.run_variant(parent, "-impact-fees", data=data)
    assert _det_run(off)["fees"]["rows"] == 0


def test_reproduce_of_a_layer_variant_reruns_its_layer_set(
    variant: Path, data: Path
) -> None:
    got = runs.reproduce(variant, data=data)
    assert got.matches and got.rerun_id == variant.name


def test_concurrent_appends_to_the_runs_index_lose_no_row(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    rows = [{"run_id": f"{i:064x}", "variant_kind": "layers"} for i in range(40)]
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda r: runs._append_variant(tmp_path, r), rows))
    body = json.loads((tmp_path / runs.VARIANT_INDEX).read_text(encoding="utf-8"))
    assert sorted(r["run_id"] for r in body["variants"]) == [r["run_id"] for r in rows]


def test_a_damaged_runs_index_is_refused_with_its_path(tmp_path: Path) -> None:
    (tmp_path / runs.VARIANT_INDEX).write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="refused: .*index.json is not a runs index"):
        runs._append_variant(tmp_path, {"run_id": "a"})
    (tmp_path / runs.VARIANT_INDEX).write_text('{"rows": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="is not a runs index"):
        runs._append_variant(tmp_path, {"run_id": "a"})


def test_a_manifest_outside_its_run_folder_is_refused(
    parent: Path, data: Path, tmp_path: Path
) -> None:
    moved = tmp_path / "elsewhere" / "manifest.json"
    moved.parent.mkdir()
    moved.write_bytes((parent / "manifest.json").read_bytes())
    with pytest.raises(ValueError, match="refused: .* is not in its run folder"):
        runs.run_variant(moved, "-flood-nfhl", data=data)
    assert not (tmp_path / runs.VARIANT_INDEX).exists()
