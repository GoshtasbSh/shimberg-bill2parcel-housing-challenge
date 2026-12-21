"""The parcels-fgio layer reads every statewide parcel shape (2026-12-21)."""

from pathlib import Path

import pytest


def test_a_ring_that_is_not_closed_is_read_closed_not_refused() -> None:
    # 2026-12-21: Holmes' parcel map held a ring GEOS refuses to read, which stopped
    # the county's fit-year build; it is read with GEOS's structural fix
    import importlib.util
    import struct

    import numpy as np
    import shapely

    spec = importlib.util.spec_from_file_location(
        "fgio_fetch",
        Path(__file__).resolve().parents[2] / "layers/parcels-fgio/fetch.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    good = shapely.to_wkb(shapely.Polygon([(0, 0), (1, 0), (1, 1), (0, 0)]))
    bad = struct.pack("<BII", 1, 3, 1) + struct.pack("<I", 4)
    bad += struct.pack("<8d", 0, 0, 1, 0, 1, 1, 0, 1)  # four points, not closed
    with pytest.raises(shapely.errors.GEOSException, match="closed linestring"):
        shapely.from_wkb([bad])
    got = mod._read_wkb(np.array([good, bad, None], dtype=object))
    assert got[0].equals(shapely.from_wkb(good)) and got[2] is None
    assert got[1].equals(shapely.box(0, 0, 1, 1)) and shapely.is_valid(got[1])
