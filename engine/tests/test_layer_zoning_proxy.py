# These tests check the zoning-proxy layer: the DOR use code and FLU lookup, the proxy
# class rule and the fetch of 2020 future land use polygons. Session 03 made them; a
# synthetic ArcGIS-like FLU layer is served from 127.0.0.1.
import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from b2p.manifests import load_layer
from b2p.registry import fetch_layer
from synth import REAL_LAYERS, copy_real_layers, layer_path, local_server
from synth_script import load_script
from test_arcgis import LAYER, ArcgisLike, syn_info

FOLDER = REAL_LAYERS / "zoning-proxy"
CLASSES = {
    "single_family",
    "two_family",
    "multifamily",
    "mixed",
    "commercial",
    "industrial",
    "agricultural",
    "other",
}
FLU_CODES = ["AG", "COM", "CONS", "FED", "IND", "INS", "MUD", "MUG", "MUN", "MUR"]
FLU_CODES += ["MUS", "NL", "OFP", "PD", "REC", "RH", "RL", "RM", "RR", "RVL", "TR"]
FLU_CODES += ["UNK", "WAT"]
SYN_CODES = ["RL", "RM", "AG", "COM", "MUD", "UNK", "IND", "CONS", "RH", "INS", "PD"]


def load_module() -> ModuleType:
    return load_script(FOLDER.name)


zp = load_module()
LOOKUP = zp.load_lookup()


def flu_features(codes: list[str], county: str = "ALACHUA") -> list[dict[str, Any]]:
    """Return one synthetic FLU polygon per code, shaped like FLU_L2_2020 features."""
    return [
        {
            "type": "Feature",
            "properties": {
                "OBJECTID": i + 1,
                "FLU_ID": "00100000",
                "JURISDICT": "SYNTHETIC TOWN",
                "COUNTY": county,
                "FLU_L2": code,
                "FLU_L2_DESC": f"Synthetic {code}",
                "RES": "YES" if code.startswith("R") else None,
                "FLUHORIZON": "2030",
            },
            "geometry": shapely.geometry.mapping(
                shapely.box(-82.5 + i / 100, 29.6, -82.495 + i / 100, 29.605)
            ),
        }
        for i, code in enumerate(codes)
    ]


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def state() -> dict[str, Any]:
    fields = ["OBJECTID", "FLU_ID", "JURISDICT", "COUNTY", "FLU_L2", "FLU_L2_DESC"]
    info = syn_info(fields=[{"name": n, "type": "esriFieldTypeString"} for n in fields])
    return {"info": info, "features": flu_features(SYN_CODES)}


@pytest.fixture
def server(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(state, ArcgisLike) as url:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_ZONING_PROXY_BASE_URL", url + LAYER)
        yield url + LAYER


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def test_lookup_lists_all_one_hundred_dor_use_codes() -> None:
    assert sorted(LOOKUP["use_codes"]) == [f"{n:03d}" for n in range(100)]


def test_lookup_keeps_the_users_guide_wording_and_heading_of_use_codes() -> None:
    codes = LOOKUP["use_codes"]
    assert codes["003"]["description"] == "Multi-family - 10 units or more"
    assert codes["003"]["heading"] == "Commercial"
    assert codes["008"]["description"] == "Multi-family - fewer than 10 units"
    assert codes["099"]["description"] == (
        "Acreage not zoned agricultural - with/without extra features"
    )
    assert {row["page"] for row in codes.values()} == {5, 6, 7}


def test_lookup_lists_the_twenty_three_flu_level_two_codes() -> None:
    assert sorted(LOOKUP["flu_l2"]) == sorted(FLU_CODES)
    assert LOOKUP["flu_l2"]["RL"]["definition"].startswith("Low density residential")


def test_every_lookup_row_has_a_known_class_a_confidence_and_a_reason() -> None:
    rows = [*LOOKUP["use_codes"].values(), *LOOKUP["flu_l2"].values()]
    for row in rows:
        assert row["class"] in CLASSES | {None}
        assert row["class"] is None or 0 <= row["confidence"] <= 1
        assert row["reason"].strip()
    assert {r["decides"] for r in LOOKUP["use_codes"].values()} == {"use_code", "flu"}


def test_load_lookup_refuses_a_class_outside_the_eight_classes(tmp_path: Path) -> None:
    data = yaml.safe_load((FOLDER / "lookup.yaml").read_text(encoding="utf-8"))
    data["use_codes"]["001"]["class"] = "duplex"
    bad = tmp_path / "lookup.yaml"
    bad.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="001"):
        zp.load_lookup(bad)


def test_load_lookup_refuses_a_missing_use_code(tmp_path: Path) -> None:
    data = yaml.safe_load((FOLDER / "lookup.yaml").read_text(encoding="utf-8"))
    del data["use_codes"]["050"]
    bad = tmp_path / "lookup.yaml"
    bad.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="050"):
        zp.load_lookup(bad)


def test_use_code_decides_for_a_developed_single_family_parcel() -> None:
    got = zp.proxy_class("001", [(1, "COM")], LOOKUP)
    assert (got["zclass"], got["basis"]) == ("single_family", "use_code")


def test_flu_decides_for_a_vacant_residential_parcel() -> None:
    got = zp.proxy_class("000", [(1, "RH")], LOOKUP)
    assert (got["zclass"], got["basis"]) == ("multifamily", "flu")
    assert got["confidence"] == LOOKUP["flu_l2"]["RH"]["confidence"]


def test_vacant_parcel_outside_every_flu_polygon_gets_the_use_code_fallback() -> None:
    got = zp.proxy_class("010", [], LOOKUP)
    assert (got["zclass"], got["basis"]) == ("commercial", "use_code_fallback")
    assert got["confidence"] == LOOKUP["use_codes"]["010"]["confidence"]


def test_parcel_in_two_overlapping_flu_polygons_takes_the_lowest_object_id() -> None:
    assert zp.proxy_class("000", [(9, "IND"), (4, "RL")], LOOKUP)["zclass"] == (
        "single_family"
    )
    assert zp.proxy_class("000", [(4, "IND"), (9, "RL")], LOOKUP)["zclass"] == (
        "industrial"
    )


def test_an_unknown_flu_polygon_is_skipped_for_the_next_one() -> None:
    got = zp.proxy_class("000", [(1, "UNK"), (2, "RL")], LOOKUP)
    assert (got["zclass"], got["basis"]) == ("single_family", "flu")


def test_acreage_not_zoned_agricultural_never_gets_the_agricultural_class() -> None:
    got = zp.proxy_class("099", [(1, "AG")], LOOKUP)
    assert got["zclass"] != "agricultural"
    assert got["basis"] == "use_code_fallback"


def test_parcel_without_use_code_or_classed_flu_polygon_gets_no_class() -> None:
    for flu in ([], [(1, "UNK")]):
        got = zp.proxy_class(None, flu, LOOKUP)
        assert (got["zclass"], got["confidence"], got["basis"]) == (None, None, "none")


def test_proxy_class_refuses_a_flu_code_missing_from_the_lookup() -> None:
    with pytest.raises(ValueError, match="XYZ"):
        zp.proxy_class("000", [(1, "XYZ")], LOOKUP)


def test_county_names_cover_the_sixty_seven_counties_and_none_is_part_of_another() -> (
    None
):
    names = zp.COUNTY_NAMES
    assert sorted(names) == list(range(11, 78)) and names[11] == "ALACHUA"
    assert not [
        (a, b) for a in names.values() for b in names.values() if a != b and a in b
    ]


def test_fetch_writes_the_alachua_partition_with_classes_from_the_lookup(
    server: str, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = zp.fetch(out, [11])
    table = pq.read_table(out / "co_no=11" / "part.parquet")
    assert table.num_rows == snap.rows == len(SYN_CODES)
    assert table.column("flu_l2").to_pylist() == SYN_CODES
    classes = table.column("zclass").to_pylist()
    assert classes == [LOOKUP["flu_l2"][c]["class"] for c in SYN_CODES]
    assert classes[SYN_CODES.index("UNK")] is None
    shapes = shapely.from_wkb(table.column("geometry").to_pylist())
    assert all(s.geom_type == "Polygon" for s in shapes)
    assert snap.date == dt.date(2026, 8, 26)


def test_fetch_asks_only_for_the_requested_county(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    zp.fetch(tmp_path, [11])
    wheres = {r["where"] for r in state["requests"] if "where" in r}
    assert wheres == {"COUNTY LIKE '%ALACHUA%'"}
    assert [p.parent.name for p in tmp_path.glob("co_no=*/part.parquet")] == [
        "co_no=11"
    ]


def test_fetch_refuses_a_flu_code_missing_from_the_lookup(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = flu_features(["RL", "XYZ"])
    with pytest.raises(ValueError, match="XYZ"):
        zp.fetch(tmp_path, [11])
    assert not list(tmp_path.glob("co_no=*"))


def test_fetch_writes_each_county_part_before_it_fetches_the_next_county(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = zp._county_table
    seen: list[bool] = []

    def second_fails(layer: str, n: int, lookup: Any, local: bool) -> Any:
        if n == 12:
            seen.append((tmp_path / "co_no=11" / "part.parquet").is_file())
            raise ValueError("synthetic second county failure")
        return built(layer, n, lookup, local)

    monkeypatch.setattr(zp, "_county_table", second_fails)
    with pytest.raises(ValueError, match="second county"):
        zp.fetch(tmp_path, [11, 12])
    assert seen == [True]


def test_fetch_raises_when_the_county_has_no_features(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = []
    with pytest.raises(ValueError, match="ALACHUA"):
        zp.fetch(tmp_path, [11])


def test_fetch_refuses_a_county_number_outside_eleven_to_seventy_seven(
    server: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="78"):
        zp.fetch(tmp_path, [78])


def test_fetch_through_the_registry_records_a_partial_snapshot(
    server: str, layers: Path, data: Path
) -> None:
    state = fetch_layer("zoning-proxy", [11], layers)
    assert (state.status, state.manifest and state.manifest.coverage) == (
        "partial",
        "1 of 67 counties (11)",
    )
    assert (layer_path(data, "zoning-proxy") / "co_no=11" / "part.parquet").is_file()


def test_an_arcgis_error_body_keeps_the_old_data(
    server: str, state: dict[str, Any], layers: Path, data: Path
) -> None:
    fetch_layer("zoning-proxy", [11], layers)
    part = layer_path(data, "zoning-proxy") / "co_no=11" / "part.parquet"
    before = part.read_bytes()
    state["raw"] = {"error": {"code": 500, "message": "Synthetic failure"}}
    with pytest.raises(ValueError, match="Synthetic failure"):
        fetch_layer("zoning-proxy", [11], layers)
    assert part.read_bytes() == before


def test_manifest_states_the_join_rule_terms_and_the_lookup_sources() -> None:
    m = load_layer(FOLDER / "manifest.yaml")
    assert m.id == "zoning-proxy" and m.fetch_command == "b2p data fetch zoning-proxy"
    assert "lowest objectid" in m.join_key and "use code" in m.join_key
    assert "Use constraints" in m.license
    assert m.source_url == (
        "https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/"
        "Future_Land_Use/MapServer/0"
    )
    assert m.source_url == zp.DEFAULT_LAYER
    text = " ".join(m.known_limits)
    assert "12D-8.008" in text and "two_family" in text


# V11a (A1-4): the FLU_L2_2020 FeatureServer answers 499 Token Required, so the fetch
# reads the keyless UF GeoPlan MapServer, which states no last edit date.
TOKEN_REQUIRED = {
    "error": {
        "code": 499,
        "message": "Token Required",
        "messageCode": "GWM_0003",
        "details": ["Token Required"],
    }
}


def test_a_token_required_body_is_refused_and_not_stored(
    server: str, state: dict[str, Any], layers: Path, data: Path
) -> None:
    fetch_layer("zoning-proxy", [11], layers)
    part = layer_path(data, "zoning-proxy") / "co_no=11" / "part.parquet"
    before = part.read_bytes()
    state["raw"] = TOKEN_REQUIRED
    with pytest.raises(ValueError, match="Token Required"):
        fetch_layer("zoning-proxy", [11], layers)
    assert part.read_bytes() == before


def test_a_token_required_body_on_a_first_fetch_writes_nothing(
    server: str, state: dict[str, Any], layers: Path, data: Path
) -> None:
    state["raw"] = TOKEN_REQUIRED
    with pytest.raises(ValueError, match="Token Required"):
        fetch_layer("zoning-proxy", [11], layers)
    assert not (layer_path(data, "zoning-proxy") / "co_no=11").exists()


def _statewide(
    monkeypatch: pytest.MonkeyPatch, state: dict[str, Any], total: int
) -> list[str]:
    """Drop the edit date and make the statewide 1=1 count answer total (the
    synthetic server answers one count for every where clause)."""
    state["info"] = {k: v for k, v in state["info"].items() if k != "editingInfo"}
    asked: list[str] = []
    real = zp.count

    def fake(layer: str, where: str, **kw: Any) -> int:
        asked.append(where)
        return total if where == "1=1" else real(layer, where, **kw)

    monkeypatch.setattr(zp, "count", fake)
    return asked


def test_a_layer_without_edit_date_is_dated_by_the_fgdl_release(
    server: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = _statewide(monkeypatch, state, zp.RELEASE_COUNT)
    snap = zp.fetch(tmp_path / "out", [11])
    assert snap.date == dt.date(2022, 4, 27) == zp.RELEASE_DATE
    assert asked == ["1=1"]


def test_a_layer_without_edit_date_and_another_count_is_refused(
    server: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _statewide(monkeypatch, state, zp.RELEASE_COUNT + 1)
    with pytest.raises(ValueError, match="FGDL April 2022 release"):
        zp.fetch(tmp_path / "out", [11])


# ---- on the statewide server a county is read in small pages (2026-12-19)


def test_off_the_server_a_county_is_read_with_the_arcgis_caps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert zp._server_caps() == {}


def test_on_the_server_a_county_is_read_in_small_pages_with_larger_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p import arcgis

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    caps = zp._server_caps()
    assert caps["page_size"] == zp.SERVER_PAGE == 250
    # Orange County measured about 475 MB of pages and Clay 27 MB of shapes per 70 MB
    assert caps["max_total_bytes"] >= 4 * 475_000_000
    assert caps["max_wkb_bytes"] >= 4 * 190_000_000
    assert caps["max_seconds"] > arcgis.MAX_SECONDS
    assert caps["repair_seconds"] > arcgis.REPAIR_SECONDS
    assert caps["max_repair_bytes"] > arcgis.MAX_REPAIR_BYTES


@pytest.mark.parametrize("on_server", [False, True])
def test_the_county_query_gets_the_limits_of_its_machine(
    on_server: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if on_server:
        monkeypatch.setenv("B2P_STATEWIDE", "1")
    else:
        monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    seen: dict[str, Any] = {}

    def fake(layer: str, where: str, fields: Any, **options: Any) -> list[Any]:
        seen.update(options)
        return []

    monkeypatch.setattr(zp, "query_features", fake)
    with pytest.raises(ValueError, match="ALACHUA"):
        zp._county_table("https://example.org/MapServer/0", 11, zp.load_lookup(), False)
    assert ("page_size" in seen) is on_server
    assert {k for k in seen if k not in zp._server_caps()} == {
        "root",
        "allow_local_http",
    }


def test_the_server_limits_store_the_same_polygons(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    zp.fetch(tmp_path / "here", [11])
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    zp.fetch(tmp_path / "there", [11])
    here = pq.read_table(tmp_path / "here" / "co_no=11" / "part.parquet")
    there = pq.read_table(tmp_path / "there" / "co_no=11" / "part.parquet")
    assert here.num_rows > 0
    assert here.equals(there)


@pytest.mark.parametrize(("on_server", "reads"), [(False, 1), (True, 3)])
def test_a_county_whose_download_failed_is_read_again_only_on_the_server(
    on_server: bool, reads: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.download import DownloadError

    if on_server:
        monkeypatch.setenv("B2P_STATEWIDE", "1")
    else:
        monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    calls: list[int] = []

    def fails(layer: str, n: int, lookup: Any, local: bool) -> Any:
        calls.append(n)
        raise DownloadError("synthetic: gave up")

    monkeypatch.setattr(zp, "_county_table", fails)
    with pytest.raises(DownloadError, match="gave up"):
        zp._county_read("layer", 58, {}, False)
    assert calls == [58] * reads


def test_a_county_read_that_works_the_second_time_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p.download import DownloadError

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    calls: list[int] = []

    def once(layer: str, n: int, lookup: Any, local: bool) -> Any:
        calls.append(n)
        if len(calls) == 1:
            raise DownloadError("synthetic: gave up")
        return "table"

    monkeypatch.setattr(zp, "_county_table", once)
    assert zp._county_read("layer", 58, {}, False) == "table"
    assert calls == [58, 58]


def test_a_county_that_is_too_large_is_not_read_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p.transport import TooLarge

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    calls: list[int] = []

    def too_large(layer: str, n: int, lookup: Any, local: bool) -> Any:
        calls.append(n)
        raise TooLarge("synthetic: over the cap")

    monkeypatch.setattr(zp, "_county_table", too_large)
    with pytest.raises(TooLarge):
        zp._county_read("layer", 58, {}, False)
    assert calls == [58]
