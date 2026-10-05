# These tests check that the parcels view keeps one row per polygon row: a polygon row
# without a parcel id gets reasons, and duplicate keys in a joined table add no rows.
# Session 03 made them; every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.store import build_store, connect
from synth_parcels import NO_POINT, write_new_layers, write_statewide
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_point,
    parcels,
    write_attributes,
    write_places,
    write_polygon_part,
    write_polygons,
)

NO_ID = "no parcel id, so no parcel joins"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def write_sample(data: Path) -> None:
    """The store sample with every new layer and one county 11 row without an id.

    The row without an id sits on the point of the fifth county 11 parcel, inside the
    X flood zone and the single family zoning polygon.
    """
    write_polygons(data)
    rows = [(p, *parcel_point(co, i)) for co, i, p in parcels() if co == 11]
    write_polygon_part(data, 11, [*rows, (None, *parcel_point(11, 4))])  # type: ignore[list-item]
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)


def rows(data: Path, sql: str) -> list[tuple[Any, ...]]:
    con = connect(data)
    try:
        return con.sql(sql).fetchall()
    finally:
        con.close()


def test_polygon_row_without_a_parcel_id_keeps_its_row(data: Path) -> None:
    write_sample(data)
    build_store(data)
    assert rows(data, "SELECT count(*) FROM parcels") == [(52,)]


def test_polygon_row_without_a_parcel_id_says_why_flood_and_zoning_are_null(
    data: Path,
) -> None:
    write_sample(data)
    build_store(data)
    sql = (
        "SELECT lon IS NOT NULL, flood_zone, flood_reason, zoning_class, "
        "zoning_source, zoning_reason FROM parcels WHERE parcel_id IS NULL"
    )
    assert rows(data, sql) == [(True, None, NO_ID, None, None, NO_ID)]
