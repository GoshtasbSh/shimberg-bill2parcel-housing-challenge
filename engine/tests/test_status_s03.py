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
V22 = ["roads-tiger", "transit-ntad"]  # Session V22 walk network layers
V11B = ["parcels-fgio-rest"]  # Session V11b REST pbf parcel fetch (D-2.2)
# Session V11b backtest vintage inputs (D-1.38), Alachua only
V11B += ["parcels-mapdata-dor", "databook-dor"]
V15 = ["census-vintages"]  # Session V15 ACS and BPS backtest vintages (D-1.38)
V15 += ["nal-prior-dor"]  # Session V15 round 2: prior-year NAL 2023F, Alachua rows
V20 = ["fit-vintages"]  # Session V20 W1-12: H.15 prime and NFIP at t-1 (D-1.38)
V20 += ["census-seq-vintages"]  # Session V20: ACS 2018-2020 sequence files (A2)
V20 += ["housing-units-pep"]  # Session V20 WP3: PEP county housing units (H0)


@pytest.fixture(autouse=True)
def real_layers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))


def test_status_lists_eighteen_layers(capsys: pytest.CaptureFixture[str]) -> None:
    states = scan()
    want = [*FIRST, "property-insurance", *NEW, *V22, *V11B, *V15, *V20]
    want.insert(want.index("millage-dor"), "sdf-dor")  # Session V14a, index order
    for v14b in ("nfip-policies", "oir-premiums"):  # Session V14b, index order
        want.insert(want.index("millage-dor"), v14b)
    assert [s.id for s in states] == want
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
    *V22,
    *V11B,  # Alachua only on this machine (A3)
}  # map layers and hand tables of some counties only


def test_partial_layers_name_their_counties_and_the_rest_are_statewide() -> None:
    for layer_id in [*NEW, *V22, *V11B]:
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
