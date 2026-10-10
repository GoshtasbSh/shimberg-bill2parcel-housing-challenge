# These tests check that the ArcGIS reader's ring arrays (rings of plain numbers built
# as float arrays) give the WKB, or the refusal, that building every point in Python
# gave. Session 03 made them in the performance pass; the geometries are synthetic.
from typing import Any

import numpy
import pytest
import shapely
import shapely.geometry
from b2p import arcgis

SQUARE = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]
HOLE = [[1.5, 1.5], [2.5, 1.5], [2.5, 2.5], [1.5, 2.5], [1.5, 1.5]]
GEOMETRIES: list[Any] = [
    {"type": "Polygon", "coordinates": [SQUARE]},
    {"type": "Polygon", "coordinates": [SQUARE, HOLE]},
    {"type": "Polygon", "coordinates": [[[0.1, 0.2], [3, 0], [2.5, 7.25], [0.1, 0.2]]]},
    {"type": "Polygon", "coordinates": [[[0, 0, 5], [4, 0, 5], [4, 4, 6], [0, 0, 5]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [4, 0], [4, 4]]]},  # left open
    {"type": "Polygon", "coordinates": [[[True, 0], [4, False], [4, 4], [1, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [4, 0, 1], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [4, "0"], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [4, None], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [2**70, 0], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [2**53 + 1, 3], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [float("nan"), 0], [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[[0, 0]], [[4, 0]], [[4, 4]], [[0, 0]]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], {"x": 1}, [4, 4], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0, 1, 2], [4, 0, 1, 2], [4, 4, 1, 2]]]},
    {"type": "Polygon", "coordinates": [[]]},
    {"type": "Polygon", "coordinates": [[], SQUARE]},
    {"type": "Polygon", "coordinates": []},
    {"type": "Polygon", "coordinates": [[[0, 0], [1, 1]]]},  # too few points
    {"type": "Polygon", "coordinates": [[0, 0, 4, 0, 4, 4, 0, 0]]},
    {"type": "MultiPolygon", "coordinates": [[SQUARE], [HOLE]]},
    {
        "type": "MultiPolygon",
        "coordinates": [[SQUARE, HOLE], [[[9, 9], [9, 10], [10, 9]]]],
    },
    {"type": "MultiPolygon", "coordinates": [[SQUARE], "not a polygon"]},
    {"type": "MultiPolygon", "coordinates": [[], [SQUARE]]},
    {"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, "x"], [1, 1]]]]},
    {"type": "polygon", "coordinates": [SQUARE]},  # lower case: built as before
    {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
    {"type": "Point", "coordinates": [1, 2]},
    {"type": "Polygon", "coordinates": "nonsense"},
]


def _point_by_point(geometry: Any, oid: Any) -> bytes | None:
    """The reader before ring arrays: shapely builds every point from the lists."""
    arcgis._check_size(geometry, oid)
    try:
        shape = shapely.geometry.shape(geometry)
        bad = shape.is_empty or not bool(
            numpy.isfinite(shapely.get_coordinates(shape)).all()
        )
        if not bad:
            return bytes(shapely.to_wkb(shape))
    except arcgis._UNBUILT as exc:
        raise ValueError(f"objectid {oid}: unusable geometry ({exc})") from exc
    raise ValueError(f"objectid {oid}: empty or non-finite geometry")


def _outcome(read: Any, geometry: Any) -> tuple[str, Any]:
    try:
        return "wkb", read(geometry, 7)
    except Exception as exc:  # the refusal kind and message are compared
        return type(exc).__name__, str(exc).removesuffix(arcgis.KEPT)


@pytest.mark.parametrize("geometry", GEOMETRIES)
def test_ring_arrays_give_the_wkb_or_refusal_of_point_by_point_building(
    geometry: Any,
) -> None:
    assert _outcome(arcgis._wkb, geometry) == _outcome(_point_by_point, geometry)


def test_a_ring_of_plain_numbers_becomes_a_float_array_and_others_stay_lists() -> None:
    assert arcgis._ring_array(SQUARE).dtype == numpy.float64
    mixed = [[0, 0.5], [1, 2]]
    assert arcgis._ring_array(mixed).tolist() == [[0.0, 0.5], [1.0, 2.0]]
    for ring in ([[0, "1"]], [[0, None]], [[True, False]], [[0, 0], [1]], [], "x"):
        assert arcgis._ring_array(ring) is ring
