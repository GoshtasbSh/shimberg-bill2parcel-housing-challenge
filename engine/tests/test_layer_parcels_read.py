# These tests check the two-pass read of the FGIO parcels fetch: one CO_NO pass finds
# each county's rows, then each county is read by feature id. Session 03 made them in
# the performance pass; the geodatabase is synthetic and written into tmp_path.
import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio
import pyproj
import pytest
import shapely
from synth import REAL_LAYERS, SYN_PARCELS, parcels_gdb

# Counties 11 and 12 interleaved in file order, a row without a parcel id, a parcel
# whose pieces sit far apart in the file, and a row of a county nobody asked for.
SPLIT = shapely.box(570_000, 640_000, 570_040, 640_030)
ROWS = [
    row for pair in zip(SYN_PARCELS[:20], SYN_PARCELS[30:], strict=True) for row in pair
]
ROWS += [
    (11, None, shapely.box(571_000, 640_000, 571_010, 640_010)),
    (11, "SYN-FAR", SPLIT),
]
ROWS += [(13, "SYN-OTHER", SPLIT), *SYN_PARCELS[20:30], (12, "SYN-NONE", None)]
ROWS += [(11, "SYN-FAR", shapely.box(570_030, 640_000, 570_060, 640_030))]


def _script() -> ModuleType:
    path = REAL_LAYERS / "parcels-fgio" / "fetch.py"
    spec = importlib.util.spec_from_file_location("b2p_test_fgio_read", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def gdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("B2P_FGIO_LAYER", raising=False)
    path = parcels_gdb(tmp_path / "Mixed.gdb", ROWS)
    monkeypatch.setenv("B2P_FGIO_GDB", str(path))
    return path


def test_the_two_pass_read_writes_what_one_filtered_read_per_county_writes(
    gdb: Path, tmp_path: Path
) -> None:
    script = _script()
    out = tmp_path / "out"
    out.mkdir()
    script.fetch(out, [11, 12])
    crs = script._projection(gdb, "CADASTRAL_DOR")
    for co_no in (11, 12):
        meta, raw = pyogrio.read_arrow(
            gdb, layer="CADASTRAL_DOR", columns=script.SOURCE_COLUMNS,
            where=f"CO_NO = {co_no}",
        )  # fmt: skip
        want = script._parcels(co_no, raw, meta["geometry_name"], crs)
        got = pq.read_table(out / f"co_no={co_no}" / "part.parquet")
        assert got.equals(want)
        assert got.schema.metadata == want.schema.metadata
    assert sorted(p.name for p in out.iterdir()) == ["co_no=11", "co_no=12"]


def test_county_rows_lists_each_county_in_file_order_and_an_absent_one_empty(
    gdb: Path,
) -> None:
    rows = _script()._county_rows(gdb, "CADASTRAL_DOR", [11, 12, 14])
    _, fids, _, fields = pyogrio.raw.read(
        gdb, layer="CADASTRAL_DOR", columns=["CO_NO"], read_geometry=False,
        return_fids=True,
    )  # fmt: skip
    for co_no in (11, 12):
        assert rows[co_no].tolist() == fids[fields[0] == co_no].tolist()
    assert rows[14].tolist() == []
    assert len(rows[11]) == sum(r[0] == 11 for r in ROWS)


def test_threaded_shape_work_writes_what_one_thread_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many rows, stacked pieces of one id, a bow tie that needs repair and a row
    without a shape: slicing the shape work over threads changes no byte."""
    script = _script()
    boxes = [
        shapely.box(560_000 + 50 * i, 640_000, 560_030 + 50 * i, 640_030)
        for i in range(400)
    ]
    bow = shapely.Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])
    shapes = [*boxes, bow, None, boxes[3], boxes[4]]
    ids = [f"SYN-{i // 3:04d}" for i in range(400)] + [
        "SYN-BOW",
        "SYN-NONE",
        "SYN-0001",
        "SYN-0001",
    ]
    raw = pa.table(
        {
            "PARCEL_ID": pa.array(ids, pa.string()),
            "geometry": pa.array(
                shapely.to_wkb(np.array(shapes, dtype=object)), pa.binary()
            ),
        }
    )
    crs = pyproj.CRS("EPSG:6439")
    monkeypatch.setattr(script, "THREADS", 1)
    one = script._parcels(11, raw, "geometry", crs)
    monkeypatch.setattr(script, "THREADS", 8)
    eight = script._parcels(11, raw, "geometry", crs)
    assert eight.equals(one) and eight.schema.metadata == one.schema.metadata
    assert len(set(ids)) == one.num_rows
