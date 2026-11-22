# These tests check the lot width and depth the parcel joins store for the setback
# bound (V11e): the sides of each parcel polygon's minimum rotated rectangle, in
# metres, NULL without a shape, and NULL columns on a store built before V11e.
# Session V11e made them; the shapes are synthetic.
import math

import numpy as np
import shapely
from b2p.parcels import lot_dimensions
from b2p.parcels_view import JOINS_LOT, parcels_sql


def test_a_rectangle_gives_its_short_and_long_side() -> None:
    box = shapely.to_wkb(shapely.box(0, 0, 20, 30))
    width, depth = lot_dimensions(np.array([box], dtype=object), 1.0)
    assert width.tolist() == [20.0]
    assert depth.tolist() == [30.0]


def test_a_rotated_lot_keeps_its_sides_and_feet_units_convert() -> None:
    rotated = shapely.affinity.rotate(shapely.box(0, 0, 20, 30), 37, origin=(0, 0))
    width, depth = lot_dimensions(
        np.array([shapely.to_wkb(rotated)], dtype=object), 0.3048
    )
    assert math.isclose(width[0], 20 * 0.3048, rel_tol=1e-9)
    assert math.isclose(depth[0], 30 * 0.3048, rel_tol=1e-9)


def test_no_shape_gives_nan() -> None:
    width, depth = lot_dimensions(np.array([None], dtype=object), 1.0)
    assert np.isnan(width[0]) and np.isnan(depth[0])


def test_a_store_without_the_lot_columns_reads_them_as_null() -> None:
    old = parcels_sql({"parcel_polygons", "parcel_joins"})
    assert "NULL::DOUBLE AS lot_width_ft" in old
    assert "NULL::DOUBLE AS lot_depth_ft" in old
    new = parcels_sql({"parcel_polygons", "parcel_joins", JOINS_LOT})
    assert "j.lot_width_m * " in new and "AS lot_depth_ft" in new
