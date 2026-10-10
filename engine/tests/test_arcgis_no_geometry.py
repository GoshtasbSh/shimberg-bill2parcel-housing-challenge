# These tests check ArcGIS queries that ask for no geometry (returnGeometry=false), as
# the flood-nfhl panel and LOMR date queries do: every page asks for none, a geometry
# sent anyway is still checked, and no repair process starts without shapes. Session 03
# made them in the performance pass; the service is synthetic, on 127.0.0.1.
from pathlib import Path
from typing import Any

import pytest
import shapely
from b2p import arcgis
from b2p.arcgis import query_features
from test_arcgis import base, state

__all__ = ["base", "state"]  # pytest fixtures used by name below


def _pages(state: dict[str, Any]) -> list[dict[str, str]]:
    return [r for r in state["requests"] if "resultOffset" in r]


def test_a_query_without_geometry_asks_for_none_on_every_page(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    for f in state["features"]:
        f["geometry"] = None
    got = query_features(
        base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True, geometry=False
    )
    assert [f["geometry"] for f in got] == [None] * 10
    assert {p["returnGeometry"] for p in _pages(state)} == {"false"}
    assert len(_pages(state)) == 3


def test_a_query_asks_for_geometry_by_default(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    assert {p["returnGeometry"] for p in _pages(state)} == {"true"}


def test_a_geometry_sent_anyway_is_still_checked_and_returned_as_wkb(
    base: str, tmp_path: Path
) -> None:
    got = query_features(
        base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True, geometry=False
    )
    assert shapely.from_wkb(got[2]["geometry"]).equals(shapely.Point(-82.298, 29.6))


def test_no_repair_process_starts_when_no_feature_has_a_shape(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for f in state["features"]:
        f["geometry"] = None

    def no_process(*_args: Any) -> Any:
        raise AssertionError("a repair process started")

    monkeypatch.setattr(arcgis.multiprocessing, "get_context", no_process)
    query_features(
        base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True, geometry=False
    )
