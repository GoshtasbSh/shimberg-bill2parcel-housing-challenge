# These tests check that b2p.arcgis refuses a layer answer it cannot page safely: a bad
# count, object id field, page size or paging flag, reads an edit date out of range as
# unknown, and leaves no page file on failure.
# Session 03 made them; a synthetic ArcGIS-like layer is served from 127.0.0.1.
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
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
