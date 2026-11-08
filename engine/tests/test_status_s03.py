# These tests check that the layer index and status list carry the seventeen layers
# honestly: names and steps match each manifest, and status says partial or connected.
# Session 03 made them; they read the committed layers folder and touch no network.
from pathlib import Path

import pytest
from b2p.cli import main
from b2p.manifests import load_layer
from b2p.registry import read_index, scan
from synth import REAL_LAYERS

NEW = [
    "rents-acs",
    "income-limits-fhfc",
    "construction-cost-bps",
    "permits-bps",
    "flood-nfhl",
    "transit-gtfs",
    "millage-dor",
    "impact-fees",
    "zoning-verified",
    "zoning-proxy",
    "zoning-rules",
    "bebr-projections",
    "acsc-boundaries",
]
FIRST = ["counties-census", "places-census", "parcels-fgio", "nal-dor"]


@pytest.fixture(autouse=True)
def real_layers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))


def test_status_lists_eighteen_layers(capsys: pytest.CaptureFixture[str]) -> None:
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


PARTIAL = {"flood-nfhl", "transit-gtfs", "impact-fees", "zoning-verified"}
PARTIAL |= {
    "zoning-proxy",
    "zoning-rules",
    "rents-acs",  # V12: Alachua only on this machine (A3)
}  # map layers and hand tables of some counties only


def test_partial_layers_name_their_counties_and_the_rest_are_statewide() -> None:
    for layer_id in NEW:
        manifest = load_layer(Path(REAL_LAYERS) / layer_id / "manifest.yaml")
        assert manifest.snapshot is not None, layer_id
        if layer_id in PARTIAL:
            assert manifest.status == "partial", layer_id
            assert manifest.coverage.endswith(" of 67 counties (11)"), layer_id
        else:
            assert (manifest.status, manifest.coverage) == (
                "connected",
                "statewide",
            ), layer_id


def test_every_new_manifest_names_its_license_and_a_dated_check() -> None:
    for layer_id in NEW:
        text = load_layer(Path(REAL_LAYERS) / layer_id / "manifest.yaml").license
        assert "2026-10-04" in text, layer_id
        assert "https://" in text, layer_id
