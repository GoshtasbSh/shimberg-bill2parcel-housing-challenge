# These tests check the layer registry: scan, dependents, add, remove and data commands.
# Session 02 made them; every fixture is synthetic and written into tmp_path.
import shutil
from pathlib import Path

import pytest
import yaml
from b2p.cli import main
from b2p.manifests import load_layer
from b2p.registry import (
    active_layers,
    add_layer,
    data_dir,
    dependents,
    remove_layer,
    scan,
    status_table,
    write_manifest,
)
from synth import (
    REPO,
    add_layer_folder,
    copy_real_layers,
    layer_form,
    layer_manifest,
    write_assumptions_citing,
    write_yaml,
)

FREE_PATH = "Anyone can request the same table for free from Synthetic City A."


@pytest.fixture(autouse=True)
def tmp_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return data


@pytest.fixture
def layers(tmp_path: Path) -> Path:
    return copy_real_layers(tmp_path / "layers")


def by_id(folder: Path) -> dict[str, str]:
    return {s.id: s.status for s in scan(folder)}


def test_data_dir_follows_b2p_data_dir_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "shared"))
    assert data_dir() == tmp_path / "shared"


def test_data_dir_defaults_to_repo_data_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("B2P_DATA_DIR")
    assert data_dir() == REPO / "data"


def test_scan_lists_every_layer_folder_with_its_status(layers: Path) -> None:
    found = by_id(layers)  # Session 03 layers join the first five, all stale
    first = ["counties-census", "places-census", "parcels-fgio", "nal-dor"]
    assert list(found)[:5] == [*first, "property-insurance"]
    assert found.pop("property-insurance") == "proposed"
    assert set(found.values()) == {"stale"}


def test_proposed_insurance_layer_is_not_active(layers: Path) -> None:
    active = active_layers(layers)
    assert "property-insurance" not in active
    assert "counties-census" in active


def test_deleted_layer_folder_shows_missing_with_its_steps(layers: Path) -> None:
    shutil.rmtree(layers / "counties-census")
    state = {s.id: s for s in scan(layers)}["counties-census"]
    assert state.status == "missing"
    assert state.manifest is None
    assert state.steps == ("map", "scope", "eligibility")
    assert dependents("counties-census", layers).steps == [
        "map",
        "scope",
        "eligibility",
    ]


def test_folder_with_broken_manifest_shows_invalid_with_reason(layers: Path) -> None:
    path = layers / "places-census" / "manifest.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["status"] = "connected"
    write_yaml(path, data)
    state = {s.id: s for s in scan(layers)}["places-census"]
    assert state.status == "invalid"
    assert state.problem is not None
    assert "connected layer needs a snapshot" in state.problem


def test_manifest_whose_id_differs_from_its_folder_is_invalid(layers: Path) -> None:
    shutil.move(layers / "nal-dor", layers / "nal-copy")
    state = {s.id: s for s in scan(layers)}["nal-copy"]
    assert state.status == "invalid"
    assert state.problem is not None
    assert "nal-dor" in state.problem


def test_removing_rents_layer_reports_assumption_keys_that_cite_it(
    layers: Path, tmp_path: Path
) -> None:
    add_layer_folder(layers, layer_manifest("rents"))
    sets = tmp_path / "assumptions"
    write_assumptions_citing(sets, "rents", ["market_rent_sqft", "rent_growth"])
    write_assumptions_citing(sets, "nal-dor", ["unrelated_key"], set_id="other-set")
    deps = remove_layer("rents", layers, assumptions_dir=sets)
    assert deps.assumption_keys == ["market_rent_sqft", "rent_growth"]
    assert not (layers / "rents").exists()
    assert "rents" not in by_id(layers)


def test_removing_counties_layer_names_map_and_eligibility_steps(
    layers: Path,
) -> None:
    deps = remove_layer("counties-census", layers)
    assert "map" in deps.steps
    assert "eligibility" in deps.steps
    assert "counties-census" not in by_id(layers)


# "/tmp/x" is a hostile layer id under test, not a temporary file.
@pytest.mark.parametrize("hostile", ["../x", "/tmp/x", "..", "a/../../x"])  # noqa: S108
def test_remove_refuses_an_id_that_escapes_the_layers_folder(
    tmp_path: Path, layers: Path, hostile: str
) -> None:
    (tmp_path / "x").mkdir()
    with pytest.raises(ValueError, match="not a layer id"):
        remove_layer(hostile, layers)
    assert (tmp_path / "x").is_dir()


def test_remove_refuses_a_symlinked_layer_folder(tmp_path: Path, layers: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (layers / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic link"):
        remove_layer("linked", layers)
    assert outside.is_dir()


def test_add_refuses_proprietary_license_without_free_path(
    tmp_path: Path, layers: Path
) -> None:
    form = write_yaml(tmp_path / "form.yaml", layer_form(license="proprietary"))
    with pytest.raises(ValueError, match="proprietary.*free_path"):
        add_layer(form, layers)
    assert not (layers / "syn-rents").exists()


def test_add_refuses_noncommercial_license_without_free_path(
    tmp_path: Path, layers: Path
) -> None:
    form = write_yaml(tmp_path / "form.yaml", layer_form(license="CC-BY-NC 4.0"))
    with pytest.raises(ValueError, match="free_path"):
        add_layer(form, layers)


def test_add_accepts_unknown_license_with_free_path_sentence(
    tmp_path: Path, layers: Path
) -> None:
    # Session V03: a refused class (proprietary, NC, ND) stays refused with a free
    # path (D-2.4), so this test now uses an unclassified licence text.
    unknown = "no license stated by publisher"
    data = layer_form(license=unknown, free_path=FREE_PATH)
    state = add_layer(write_yaml(tmp_path / "form.yaml", data), layers)
    assert state.status == "proposed"
    manifest = load_layer(layers / "syn-rents" / "manifest.yaml")
    assert manifest.license == unknown
    assert any(FREE_PATH in line for line in manifest.known_limits)


def test_add_refuses_proprietary_license_even_with_free_path_sentence(
    tmp_path: Path, layers: Path
) -> None:
    data = layer_form(license="proprietary", free_path=FREE_PATH)
    with pytest.raises(ValueError, match="does not lift"):
        add_layer(write_yaml(tmp_path / "form.yaml", data), layers)
    assert not (layers / "syn-rents").exists()


def test_add_refuses_an_existing_layer_id(tmp_path: Path, layers: Path) -> None:
    form = write_yaml(tmp_path / "form.yaml", layer_form("counties-census"))
    with pytest.raises(ValueError, match="already exists"):
        add_layer(form, layers)


def test_add_refuses_a_form_id_that_escapes_the_layers_folder(
    tmp_path: Path, layers: Path
) -> None:
    form = write_yaml(tmp_path / "form.yaml", layer_form("../escaped"))
    with pytest.raises(ValueError, match="id"):
        add_layer(form, layers)
    assert not (tmp_path / "escaped").exists()


def test_added_layer_appears_in_status(tmp_path: Path, layers: Path) -> None:
    data = layer_form(fetch_command="b2p data fetch syn-rents")
    add_layer(write_yaml(tmp_path / "form.yaml", data), layers)
    assert by_id(layers)["syn-rents"] == "stale"
    assert "syn-rents" in status_table(scan(layers))


def test_write_manifest_keeps_the_comment_header(layers: Path) -> None:
    path = layers / "counties-census" / "manifest.yaml"
    header = [
        ln for ln in path.read_text(encoding="utf-8").splitlines() if ln[:1] == "#"
    ]
    changed = load_layer(path).model_copy(update={"coverage": "statewide"})
    write_manifest(path, changed)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[: len(header)] == header
    assert load_layer(path) == changed


def test_write_manifest_keeps_a_header_without_a_final_newline(
    tmp_path: Path, layers: Path
) -> None:
    path = tmp_path / "only-header.yaml"
    path.write_text("# A header with no final newline", encoding="utf-8")
    manifest = load_layer(layers / "nal-dor" / "manifest.yaml")
    write_manifest(path, manifest)
    assert load_layer(path) == manifest


def test_missing_layer_still_reports_its_kept_data(
    layers: Path, tmp_data_dir: Path
) -> None:
    part = tmp_data_dir / "counties-census" / "counties-census.parquet"
    part.parent.mkdir(parents=True)
    part.touch()
    shutil.rmtree(layers / "counties-census")
    state = {s.id: s for s in scan(layers)}["counties-census"]
    assert (state.status, state.has_data) == ("missing", True)


def test_cli_data_status_prints_four_layers_and_proposed_insurance(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["data", "status"]) == 0
    lines = capsys.readouterr().out.splitlines()
    fetchable = ("stale", "partial", "connected")  # the real manifests may be fetched
    rows = {ln.split()[0]: ln.split()[1] for ln in lines if len(ln.split()) > 1}
    for layer_id in ("counties-census", "places-census", "parcels-fgio", "nal-dor"):
        assert rows.get(layer_id) in fetchable, layer_id
    assert any(ln.split()[:2] == ["property-insurance", "proposed"] for ln in lines)


def test_cli_data_validate_exits_one_on_a_broken_manifest(
    layers: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (layers / "nal-dor" / "manifest.yaml").write_text("id: [", encoding="utf-8")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert main(["data", "validate"]) == 1
    assert "INVALID nal-dor" in capsys.readouterr().err


def test_cli_data_unregister_says_the_data_folder_is_kept(
    layers: Path,
    tmp_data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # V25b (lead Q7 option b): the Session 02 registry delete is b2p data unregister
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert main(["data", "unregister", "counties-census"]) == 0
    out = capsys.readouterr().out
    assert "map, scope, eligibility" in out
    assert str(tmp_data_dir / "counties-census") in out
    assert "kept" in out
