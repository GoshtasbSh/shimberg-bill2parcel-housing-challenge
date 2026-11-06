# These tests check the nal-dor layer, parcel attributes from the DOR NAL roll.
# Session 02 made them; a fake DOR portal on 127.0.0.1 serves synthetic NAL zips.
import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.cli import main
from b2p.download import ManualStepsNeeded
from b2p.manifests import Snapshot, load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers, layer_path, local_server
from synth_nal import (
    EXEMPTIONS,
    FIDUCIARY,
    NAL,
    OWNER,
    USE_CODES,
    Portal,
    listing_entry,
    nal_csv,
    nal_zip,
    portal_routes,
)

FIELDS = load_layer(REAL_LAYERS / "nal-dor" / "manifest.yaml").fields
PORTAL = "https://floridarevenue.com/property/dataportal"
P, F = "2026-07-27T11:05:21Z", "2026-10-02T18:35:20Z"
ALACHUA_P = "2026P/Alachua 11 Preliminary NAL 2026.zip"
STANDARD = {
    "2025F/Alachua 11 Final NAL 2025.zip": (nal_zip(11, "F", ["OLD-YEAR"]), F),
    ALACHUA_P: (nal_zip(11), P),
    "2026P/Baker 12 Preliminary NAL 2026.zip": (nal_zip(12, "P", ["PRELIM"]), P),
    "2026F/Baker 12 Final NAL 2026.zip": (nal_zip(12, "F"), F),
    "2026P/Broward Preliminary NAL 2026.zip": (nal_zip(16), P),
}


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_NAL_BASE_URL", raising=False)
    return folder


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    """Serve the standard fake portal; a test may replace the routes it holds."""
    routes = portal_routes(STANDARD)
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_NAL_BASE_URL", base)
        yield routes


def use(portal: dict[str, bytes], routes: dict[str, bytes]) -> None:
    portal.clear()
    portal.update(routes)


def run(tmp_path: Path, counties: list[int] | None) -> tuple[Path, Snapshot]:
    """Run the real nal-dor fetch.py into a fresh folder; return it and the snapshot."""
    out = tmp_path / "out"
    out.mkdir()
    return out, fetch_function("nal-dor", REAL_LAYERS)(out, counties)


def part(out: Path, co_no: int) -> pa.Table:
    return pq.ParquetFile(out / f"co_no={co_no:02d}" / "part.parquet").read()


def test_nal_parser_reads_the_twenty_row_sample(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, snap = run(tmp_path, [11])
    table = part(out, 11)
    assert table.column_names == FIELDS
    assert (table.num_rows, snap.rows, snap.date) == (20, 20, dt.date(2026, 7, 27))
    assert table.schema.field("co_no").type == pa.int16()
    assert set(table["co_no"].to_pylist()) == {11}
    first, vacant = table.to_pylist()[:2]
    assert (first["asmnt_yr"], first["roll"], first["jv"]) == (
        2026,
        "preliminary",
        100_000,
    )
    assert (first["lnd_sqfoot"], first["tot_lvg_area"], first["act_yr_blt"]) == (
        6_000,
        1_200,
        1990,
    )
    assert (vacant["tot_lvg_area"], vacant["no_res_unts"]) == (None, None)
    assert first["phy_city"] == "SYNTHETIC CITY A"


def test_nal_homestead_comes_from_the_exemption_field(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    expected = [EXEMPTIONS[i % 4] not in ("", "0") for i in range(20)]
    assert part(out, 11)["homestead"].to_pylist() == expected
    assert part(out, 11).schema.field("homestead").type == pa.bool_()


def test_nal_keeps_parcel_ids_and_use_codes_as_strings(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    table = part(out, 11)
    assert table["parcel_id"].to_pylist()[:3] == ["00042", "0000000001", "12E3"]
    assert table["dor_uc"].to_pylist()[:4] == USE_CODES
    assert set(table["phy_zipcd"].to_pylist()) == {"09999"}
    for name in ("parcel_id", "dor_uc", "phy_zipcd", "tax_auth_cd", "state_par_id"):
        assert table.schema.field(name).type == pa.string()


def test_nal_never_writes_owner_names_or_addresses(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    out, _ = run(tmp_path, [11])
    table = part(out, 11)
    assert not [c for c in table.column_names if c.startswith(("own_", "fidu_"))]
    text = " ".join(str(v) for row in table.to_pylist() for v in row.values())
    assert OWNER not in text and FIDUCIARY not in text
    assert list(data.rglob("*.csv")) == []


def test_nal_prefers_final_roll_and_falls_back_to_preliminary(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, snap = run(tmp_path, [11, 12])
    assert (part(out, 12).num_rows, set(part(out, 12)["roll"].to_pylist())) == (
        20,
        {"final"},
    )
    assert set(part(out, 11)["roll"].to_pylist()) == {"preliminary"}
    assert "OLD-YEAR" not in part(out, 11)["parcel_id"].to_pylist()
    assert snap.date == dt.date(2026, 10, 2)


def test_nal_maps_broward_file_without_number_to_county_16(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [16])
    assert set(part(out, 16)["co_no"].to_pylist()) == {16}


def test_nal_maps_a_known_county_name_with_a_wrong_number_by_its_name(
    portal: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seminole = "2026P/Seminole 58 Preliminary NAL 2026.zip"
    orange = "2026F/Orange 58 Final NAL 2026.zip"
    use(portal, portal_routes({seminole: (nal_zip(69), P), orange: (nal_zip(58), F)}))
    out, _ = run(tmp_path, [58, 69])
    assert set(part(out, 69)["roll"].to_pylist()) == {"preliminary"}
    assert set(part(out, 58)["roll"].to_pylist()) == {"final"}
    assert "Seminole" in capsys.readouterr().err


def test_nal_refuses_a_file_whose_county_numbers_do_not_match(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, portal_routes({ALACHUA_P: (nal_zip(12), P)}))
    with pytest.raises(ValueError, match="CO_NO"):
        run(tmp_path, [11])


def test_nal_refuses_a_listing_entry_outside_the_nal_folder(
    portal: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name = "Alachua 11 Final NAL 2026.zip"
    urls = [f"/property/other/{name}", f"{NAL}/2026F/../../../x/{name}"]
    hostile = [listing_entry(name, url) for url in urls]
    hostile.append(listing_entry(f"../../{name}", f"{NAL}/2026F/../../{name}"))
    use(portal, portal_routes(STANDARD, {"2026F": hostile}))
    for url in urls:
        portal[url] = nal_zip(11, "F", ["HOSTILE"])
    out, _ = run(tmp_path, [11])
    assert set(part(out, 11)["roll"].to_pylist()) == {"preliminary"}
    assert capsys.readouterr().err.count("refusing") == 3
    stray = [p for p in tmp_path.rglob("*") if p.is_file() and "out" not in p.parts]
    assert stray == []


def test_nal_missing_county_prints_manual_steps_and_reads_incoming_folder(
    portal: dict[str, bytes],
    tmp_path: Path,
    data: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    incoming = data / "incoming" / "nal-dor"
    incoming.mkdir(parents=True)
    (incoming / "NAL69F202601.zip").write_bytes(nal_zip(69, "F"))
    (incoming / "NAL13P202601.csv").write_bytes(nal_csv(13))
    out, _ = run(tmp_path, [11, 13, 69, 70])
    assert sorted(p.name for p in out.iterdir()) == ["co_no=11", "co_no=13", "co_no=69"]
    assert set(part(out, 69)["roll"].to_pylist()) == {"final"}
    assert set(part(out, 13)["roll"].to_pylist()) == {"preliminary"}
    err = capsys.readouterr().err
    assert "70 Sumter" in err and PORTAL in err and str(incoming) in err
    assert "69 Seminole" not in err


def test_nal_listing_failure_prints_manual_steps(
    portal: dict[str, bytes],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    use(portal, {})
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    manifest = layers / "nal-dor" / "manifest.yaml"
    before = manifest.read_text(encoding="utf-8")
    assert main(["data", "fetch", "nal-dor", "--counties", "11"]) == 2
    err = capsys.readouterr().err
    assert PORTAL in err and "11 Alachua" in err and "incoming" in err
    assert manifest.read_text(encoding="utf-8") == before


def test_nal_listing_failure_without_incoming_files_raises_manual_steps(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, {})
    with pytest.raises(ManualStepsNeeded, match="incoming"):
        run(tmp_path, [11])


def test_nal_deletes_the_downloaded_zips_and_listings(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    run(tmp_path, [11, 12, 16])
    assert [p for p in data.rglob("*") if p.is_file()] == []


def test_nal_keeps_the_old_partition_of_a_county_gone_from_the_portal(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer("nal-dor", [11, 12], layers)
    use(portal, portal_routes({ALACHUA_P: (nal_zip(11), P)}))
    state = fetch_layer("nal-dor", None, layers)
    assert state.manifest is not None
    assert (state.status, state.manifest.coverage) == (
        "partial",
        "2 of 67 counties (11, 12)",
    )
    assert part(layer_path(data, "nal-dor"), 12).num_rows == 20


def test_nal_manifest_cites_the_user_guide_for_homestead() -> None:
    manifest = load_layer(REAL_LAYERS / "nal-dor" / "manifest.yaml")
    limits = " ".join(manifest.known_limits)
    assert "EXMPT_01" in limits and "2026 NAL, SDF, NAP Users Guide" in limits
    assert "Seminole 58 Preliminary NAL 2026.zip" in limits
