# These tests check that the layer index and status list carry the seventeen layers
# honestly: names and steps match each manifest, and never fetched layers say stale.
# Session 03 made them; they read the committed layers folder and touch no network.
from pathlib import Path

import pytest
from b2p.cli import main
from b2p.manifests import load_layer
from b2p.registry import read_index, scan
from synth import REAL_LAYERS, copy_real_layers

NEW = [
    "rents-hud",
    "income-limits-fhfc",
    "construction-cost-bps",
    "permits-bps",
    "flood-nfhl",
    "transit-gtfs",
    "millage-dor",
    "impact-fees",
    "zoning-verified",
    "zoning-proxy",
    "bebr-projections",
    "acsc-boundaries",
]
FIRST = ["counties-census", "places-census", "parcels-fgio", "nal-dor"]


@pytest.fixture(autouse=True)
def real_layers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))


def test_status_lists_seventeen_layers(capsys: pytest.CaptureFixture[str]) -> None:
    states = scan()
    assert [s.id for s in states] == [*FIRST, "property-insurance", *NEW]
    assert all(s.problem is None for s in states)
    assert main(["data", "status"]) == 0
    rows = [ln.split() for ln in capsys.readouterr().out.splitlines()[1:]]
    assert [r[0] for r in rows] == [s.id for s in states]


def test_index_names_and_steps_match_each_manifest() -> None:
    for entry in read_index(REAL_LAYERS):
        manifest = load_layer(Path(REAL_LAYERS) / entry.id / "manifest.yaml")
        assert entry.name == manifest.name, entry.id
        assert entry.consumer_steps == manifest.consumer_steps, entry.id


def test_insurance_stays_proposed() -> None:
    assert {s.id: s.status for s in scan()}["property-insurance"] == "proposed"


def test_new_layers_are_stale_in_a_layers_folder_never_fetched(tmp_path: Path) -> None:
    states = {s.id: s for s in scan(copy_real_layers(tmp_path / "layers"))}
    for layer_id in NEW:
        manifest = states[layer_id].manifest
        assert manifest is not None
        assert (manifest.status, manifest.coverage, manifest.snapshot) == (
            "stale",
            "none",
            None,
        ), layer_id


def test_every_new_manifest_names_its_license_and_a_dated_check() -> None:
    for layer_id in NEW:
        text = load_layer(Path(REAL_LAYERS) / layer_id / "manifest.yaml").license
        assert "2026-10-04" in text, layer_id
        assert "https://" in text, layer_id
