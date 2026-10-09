# These tests check that b2p.arcgis refuses a layer answer it cannot page safely: a bad
# count, object id field, page size or paging flag, reads an edit date out of range as
# unknown, and leaves no page file on failure. It also checks that an invalid polygon is
# stored repaired, that one whose check or repair passes its time or memory limit is
# refused, and that a geometry of too many rings or points, or pages of too many WKB
# bytes, are refused before they are built.
# Session 03 made them; a synthetic ArcGIS-like layer is served from 127.0.0.1.
import math
import multiprocessing
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest
import shapely
from b2p import arcgis
from b2p.arcgis import count, query_features
from b2p.download import DownloadError
from synth import local_server
from test_arcgis import LAYER, ArcgisLike, syn_features, syn_info


@pytest.fixture
def state() -> dict[str, Any]:
    return {"info": syn_info(), "features": syn_features(10)}


@pytest.fixture
def base(state: dict[str, Any]) -> Iterator[str]:
    with local_server(state, ArcgisLike) as url:  # type: ignore[arg-type]
        yield url + LAYER


def _query(base: str, tmp_path: Path) -> list[dict[str, Any]]:
    return query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


@pytest.mark.parametrize("value", [-1, True, "10", None])
def test_count_refuses_a_count_that_is_not_a_whole_number_of_zero_or_more(
    base: str, state: dict[str, Any], tmp_path: Path, value: Any
) -> None:
    state["count"] = value
    with pytest.raises(ValueError, match="gave no usable count"):
        count(base, "1=1", root=tmp_path, allow_local_http=True)


@pytest.mark.parametrize("oid", ["OBJECTID;DROP", "OBJECTID DESC", 7])
def test_query_refuses_an_object_id_field_that_is_not_a_plain_name(
    base: str, state: dict[str, Any], tmp_path: Path, oid: Any
) -> None:
    state["info"] = syn_info(objectIdField=oid)
    with pytest.raises(ValueError, match="states no usable object id field"):
        _query(base, tmp_path)


@pytest.mark.parametrize("size", [0, -4, True, 2.5, None])
def test_query_refuses_a_page_size_that_is_not_a_positive_whole_number(
    base: str, state: dict[str, Any], tmp_path: Path, size: Any
) -> None:
    state["info"] = syn_info(maxRecordCount=size)
    with pytest.raises(ValueError, match="states no usable page size"):
        _query(base, tmp_path)


def test_query_refuses_a_layer_that_does_not_support_paging(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["info"] = syn_info(advancedQueryCapabilities={"supportsPagination": False})
    with pytest.raises(ValueError, match="does not support paging with resultOffset"):
        _query(base, tmp_path)


@pytest.mark.parametrize("edit", [1e300, -1e300, 10**30])
def test_layer_info_reads_an_edit_date_out_of_range_as_unknown(
    base: str, state: dict[str, Any], tmp_path: Path, edit: Any
) -> None:
    state["info"] = syn_info(editingInfo={"lastEditDate": edit})
    info = arcgis.layer_info(base, root=tmp_path, allow_local_http=True)
    assert info["lastEditDate"] is None


def test_a_failed_page_download_leaves_no_page_file_in_the_tmp_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(url: str, dest: Path, **_: Any) -> None:
        dest.write_text("{}")  # a download that wrote its file, then failed
        dest.with_suffix(dest.suffix + ".part").write_text("{")
        raise DownloadError("synthetic failure after writing")

    monkeypatch.setattr(arcgis, "download", broken)
    (tmp_path / "tmp").mkdir()
    with pytest.raises(DownloadError, match="synthetic failure"):
        count(
            "https://example.org/arcgis/rest/services/S/FeatureServer/0",
            "1=1",
            root=tmp_path,
        )
    assert list((tmp_path / "tmp").iterdir()) == []


def star(n: int) -> dict[str, Any]:
    """Return an n-vertex star polygon {n/(n//2)}: every edge crosses most others."""
    k = n // 2
    turns = [2 * math.pi * (i * k % n) / n for i in range(n)]
    ring = [[-82.3 + 0.01 * math.cos(t), 29.6 + 0.01 * math.sin(t)] for t in turns]
    return {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}


def test_query_stores_a_self_intersecting_polygon_repaired_and_valid(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    bowtie = [[-82.4, 29.5], [-82.3, 29.6], [-82.3, 29.5], [-82.4, 29.6], [-82.4, 29.5]]
    state["features"][4]["geometry"] = {"type": "Polygon", "coordinates": [bowtie]}
    shape = shapely.from_wkb(_query(base, tmp_path)[4]["geometry"])
    assert shape.is_valid
    assert shape.area == pytest.approx(0.005)


def test_query_refuses_a_1001_vertex_star_polygon_whose_repair_passes_its_limit(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "REPAIR_SECONDS", 2.0)
    state["features"][4]["geometry"] = star(1001)
    started = time.monotonic()
    with pytest.raises(ValueError, match="geometries took over 2 s"):
        _query(base, tmp_path)
    assert time.monotonic() - started < 20


def test_query_refuses_a_star_polygon_whose_repair_passes_its_memory_cap(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "MAX_REPAIR_BYTES", 400_000_000)
    state["features"][4]["geometry"] = star(1001)
    started = time.monotonic()
    with pytest.raises(ValueError, match="over the 400,000,000 byte memory cap"):
        _query(base, tmp_path)
    assert time.monotonic() - started < arcgis.REPAIR_SECONDS
    children = [" ".join(p.cmdline()) for p in psutil.Process().children()]
    assert [c for c in children if "resource_tracker" not in c] == []


def test_the_repair_child_sends_back_a_geos_failure_as_its_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing(wkbs: list[bytes | None], method: str) -> None:
        raise shapely.errors.GEOSException("synthetic GEOS failure")

    monkeypatch.setattr(arcgis, "_repair_all", failing)
    recv, send = multiprocessing.Pipe(duplex=False)
    arcgis._repair_child(send, [None], "linework")
    assert recv.recv() == ("error", "synthetic GEOS failure")


def triangles(n: int) -> dict[str, Any]:
    """Return a MultiPolygon of n coincident triangles (GEOS is_valid is quadratic)."""
    tri = [[[-82.3, 29.6], [-82.2, 29.6], [-82.3, 29.7], [-82.3, 29.6]]]
    return {"type": "MultiPolygon", "coordinates": [tri] * n}


def test_query_refuses_a_100000_triangle_multipolygon_before_testing_it(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "REPAIR_SECONDS", 2.0)
    state["features"][4]["geometry"] = triangles(100_000)
    started = time.monotonic()
    with pytest.raises(ValueError, match="100,000 rings or lines, over the 10,000"):
        _query(base, tmp_path)
    assert time.monotonic() - started < 10


@pytest.mark.parametrize("seconds", [0.0, -5.0])
def test_query_refuses_valid_shapes_whose_validity_test_passes_the_time_left(
    base: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seconds: float,
) -> None:
    monkeypatch.setattr(arcgis, "REPAIR_SECONDS", seconds)
    with pytest.raises(ValueError, match="10 geometries took over 0 s"):
        _query(base, tmp_path)


def test_query_refuses_a_geometry_of_more_points_than_its_cap(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "MAX_POINTS", 100)
    line = [[-82.3 + i / 1000, 29.6] for i in range(101)]
    state["features"][4]["geometry"] = {"type": "LineString", "coordinates": line}
    with pytest.raises(ValueError, match="objectid 5: 101 points, over the 100"):
        _query(base, tmp_path)


def test_query_refuses_pages_whose_kept_wkb_passes_its_byte_cap(
    base: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "MAX_WKB_BYTES", 100)  # 10 points of 21 bytes each
    with pytest.raises(ValueError, match="shapes pass the 100 byte WKB budget"):
        _query(base, tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        {"fields": 5},
        {"editingInfo": []},
        {"extent": "x"},
        {"sourceSpatialReference": 7},
        {"advancedQueryCapabilities": ["supportsPagination"]},
    ],
)
def test_layer_info_refuses_a_description_part_of_the_wrong_json_type(
    base: str, state: dict[str, Any], tmp_path: Path, change: dict[str, Any]
) -> None:
    state["info"] = syn_info(**change)
    with pytest.raises(ValueError, match="the old data is kept"):
        arcgis.layer_info(base, root=tmp_path, allow_local_http=True)


def test_query_refuses_plain_http_to_a_remote_host(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="https"):
        query_features(
            "http://example.org/arcgis/rest/services/Syn/MapServer/7",
            "1=1",
            ["ZONE"],
            root=tmp_path,
        )


def test_query_refuses_a_layer_url_that_carries_its_own_query(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="query"):
        query_features(
            "https://example.org/arcgis/rest/services/Syn/MapServer/7?f=json",
            "1=1",
            ["ZONE"],
            root=tmp_path,
        )
