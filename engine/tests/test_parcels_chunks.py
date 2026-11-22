# These tests check the Session V06 parcel chunks (D-2.1, D-2.5, ARCH-7): the parcels
# fetch groups rows with one DuckDB GROUP BY PARCEL_ID before chunking and writes the
# same bytes at every chunk size; the joins' Hilbert point chunks and the box index give
# the pairs one tree gives. Geodatabases and shapes are synthetic; the last test reads
# the real Alachua geodatabase only when B2P_REAL_ALACHUA_GDB names it.
import importlib.util
import json
import os
import shutil
from pathlib import Path
from types import ModuleType

import numpy as np
import pyarrow.parquet as pq
import pyproj
import pytest
import shapely
from b2p import parcels, store
from b2p.assumptions import SIMULATION_KEYS, assumptions_hash, load_assumptions
from b2p.neighbours import BoxIndex, hilbert_keys
from synth import REAL_LAYERS, SYN_PARCELS, parcels_gdb

ROOT = Path(__file__).resolve().parents[2]
BOX = shapely.box
# Three parts of SYN-SPLIT3, far apart in the file and apart on the ground: the
# union's centroid falls between the parts, outside every one of them.
PART_A = BOX(580_000, 640_000, 580_020, 640_020)
PART_B = BOX(580_100, 640_000, 580_120, 640_020)
PART_C = BOX(580_050, 640_200, 580_070, 640_220)
DUP = BOX(581_000, 640_000, 581_030, 640_030)
SOLID = BOX(582_000, 640_000, 582_025, 640_020)
PLANTED = [
    (11, "SYN-SPLIT3", PART_A),
    *SYN_PARCELS[:12],
    (0, "", BOX(590_000, 640_000, 590_010, 640_010)),  # CO_NO 0: no county
    (11, "SYN-DUP", DUP),
    (11, "SYN-EMPTYPART", shapely.Polygon()),  # a part with an empty shape
    (11, "SYN-SPLIT3", PART_B),
    *SYN_PARCELS[12:30],
    (0, "", BOX(590_100, 640_000, 590_110, 640_010)),
    (11, "SYN-DUP", DUP),  # a duplicate identical part
    (11, "SYN-NOSHAPE", None),  # a parcel with no shape at all
    (11, "SYN-EMPTYPART", SOLID),
    (0, "", BOX(590_200, 640_000, 590_210, 640_010)),
    (11, "SYN-SPLIT3", PART_C),
]
DISTINCT_11 = 30 + 4  # SYN_PARCELS of county 11 and the four planted ids
CHUNKS = [1, 2, 3, 5, 16, None]  # None: one chunk of the whole county


def _script() -> ModuleType:
    path = REAL_LAYERS / "parcels-fgio" / "fetch.py"
    spec = importlib.util.spec_from_file_location("b2p_test_fgio_chunks", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def planted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("B2P_FGIO_LAYER", raising=False)
    path = parcels_gdb(tmp_path / "Planted.gdb", PLANTED)
    monkeypatch.setenv("B2P_FGIO_GDB", str(path))
    return path


def fetch_at(script: ModuleType, out: Path, chunk: int | None) -> bytes:
    out.mkdir()
    script.fetch(out, [11], chunk=chunk if chunk is not None else 10**9)
    return (out / "co_no=11" / "part.parquet").read_bytes()


def rows_of(path: Path) -> dict[str, dict[str, object]]:
    return {r["parcel_id"]: r for r in pq.read_table(path).to_pylist()}


def test_fetch_writes_the_same_bytes_and_distinct_ids_at_every_chunk_size(
    planted: Path, tmp_path: Path
) -> None:
    script = _script()
    got = {c: fetch_at(script, tmp_path / f"c{c}", c) for c in CHUNKS}
    assert len(set(got.values())) == 1
    for c in CHUNKS:
        table = pq.read_table(tmp_path / f"c{c}" / "co_no=11" / "part.parquet")
        ids = table["parcel_id"].to_pylist()
        assert len(ids) == len(set(ids)) == DISTINCT_11, c


def test_the_county_rows_are_grouped_by_one_duckdb_query_before_chunking(
    planted: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    opened: list[int] = []
    real = script.store.open_duckdb

    def spy(*args: object, **kwargs: object) -> object:
        opened.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(script.store, "open_duckdb", spy)
    seen: list[int] = []
    chunk = script._chunk

    def watched(wkb: np.ndarray, counts: np.ndarray, crs: pyproj.CRS) -> object:
        seen.append(int(counts.sum()))
        return chunk(wkb, counts, crs)

    monkeypatch.setattr(script, "_chunk", watched)
    fetch_at(script, tmp_path / "out", 2)
    assert opened == [1]  # one GROUP BY for the county, not one per chunk
    assert len(seen) == -(-DISTINCT_11 // 2)  # chunks of two whole parcels
    assert sum(seen) == sum(1 for r in PLANTED if r[0] == 11)


def test_a_parcel_split_in_three_parts_across_chunks_is_one_parcel_with_union_area(
    planted: Path, tmp_path: Path
) -> None:
    fetch_at(_script(), tmp_path / "out", 1)
    row = rows_of(tmp_path / "out" / "co_no=11" / "part.parquet")["SYN-SPLIT3"]
    union = shapely.union_all([PART_A, PART_B, PART_C])
    assert row["polygon_rows"] == 3
    assert row["lot_area_m2"] == pytest.approx(3 * 20 * 20)
    assert shapely.from_wkb(row["geometry"]).equals(union)
    # the point belongs to the unioned shape (its point on surface here, since the
    # union's centroid lies between the parts), never to the first part alone
    back = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:6439", always_xy=True)
    point = shapely.Point(back.transform(row["lon"], row["lat"]))
    assert not union.contains(union.centroid)
    assert point.distance(shapely.point_on_surface(union)) < 1e-3
    assert union.contains(point)


def test_an_empty_part_and_duplicate_parts_add_no_area_and_are_counted(
    planted: Path, tmp_path: Path
) -> None:
    fetch_at(_script(), tmp_path / "out", 3)
    rows = rows_of(tmp_path / "out" / "co_no=11" / "part.parquet")
    assert rows["SYN-DUP"]["lot_area_m2"] == pytest.approx(30 * 30)
    assert rows["SYN-DUP"]["polygon_rows"] == 2
    assert rows["SYN-EMPTYPART"]["lot_area_m2"] == pytest.approx(25 * 20)
    assert rows["SYN-EMPTYPART"]["polygon_rows"] == 2
    none = rows["SYN-NOSHAPE"]
    assert [none[k] for k in ("lot_area_m2", "lon", "lat", "geometry")] == [None] * 4


def test_counts_record_distinct_ids_no_geometry_and_excluded_co_no_0_rows(
    planted: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _script()
    fetch_at(script, tmp_path / "out", 4)
    meta = pq.read_schema(tmp_path / "out" / "co_no=11" / "part.parquet").metadata
    counts = json.loads(meta[script.COUNTS_KEY])
    assert counts == {
        "co_no_0_rows_excluded": 3,
        "distinct_parcel_ids": DISTINCT_11,
        "multipart_parcels": 3,
        "no_geometry": 1,
        "source_rows": sum(1 for r in PLANTED if r[0] == 11),
    }
    assert not (tmp_path / "out" / "co_no=00").exists()
    err = capsys.readouterr().err
    assert "3 CO_NO 0 rows (no county) excluded and counted" in err
    assert f"{DISTINCT_11} distinct parcel ids" in err


# Team lead L-1 (2026-11-07): the measured run child fixed memory (two runs, 0.418 and
# 0.456 GB), the two measured slopes (15,821 and 16,349 bytes per parcel) and the API
# process (about 0.44 GB) and the live worker's cap (1,280 MiB, V25 WP2) must fit
# the D-2.5 cap of 8 GB at the default chunk.
MEASURED_FIXED = (418_000_000, 456_000_000)
MEASURED_SLOPES = (15_821, 16_349)
MEASURED_API = 440_000_000
LIVE_CAP = 1280 * 2**20


def test_default_chunk_stays_under_the_cap_with_the_measured_fixed_memory() -> None:
    chunk = store.chunk_parcels({})
    assert chunk % store.CHUNK_BLOCK == 0
    assert abs(store.DEFAULT_PARCELS_PER_CHUNK - 352_000) <= 3_520  # about 352,000
    for fixed in MEASURED_FIXED:
        for slope in MEASURED_SLOPES:
            peak = fixed + slope * chunk + MEASURED_API + LIVE_CAP
            assert peak <= 8 * 10**9, (fixed, slope)


def test_chunk_env_override_rounds_to_whole_blocks_and_refuses_bad_values() -> None:
    env = store.CHUNK_ENV
    assert store.chunk_parcels({env: " 100000 "}) == 100_000 // 4096 * 4096
    assert store.chunk_parcels({env: ""}) == store.chunk_parcels({})
    for bad in ("100", "4095", "abc", "1e6", "-8192", "8192.0", "\u0661\u0662"):
        with pytest.raises(ValueError, match=env):
            store.chunk_parcels({env: bad})


def test_parcels_per_chunk_is_not_a_run_input(monkeypatch: pytest.MonkeyPatch) -> None:
    # Team lead L-2 (2026-11-07): chunk size never changes outputs, so it is not in
    # the assumption set, its hash or the run inputs; pre-V06 runs keep reproducing.
    assert "parcels_per_chunk" not in SIMULATION_KEYS
    path = ROOT / "assumptions" / "fl-2026q3.yaml"
    s = load_assumptions(path)
    assert "parcels_per_chunk" not in {a.key for a in s.assumptions}
    before = assumptions_hash(s)
    monkeypatch.setenv(store.CHUNK_ENV, "8192")
    small = store.chunk_parcels()
    monkeypatch.setenv(store.CHUNK_ENV, "409600")
    assert store.chunk_parcels() != small
    assert assumptions_hash(load_assumptions(path)) == before


def _points() -> np.ndarray:
    rng = np.random.default_rng(3)
    xy = rng.uniform(-2, 52, size=(4000, 2))
    points = shapely.points(np.vstack([xy, [(0, 5), (10, 10), (25, 2), (60, 60)]]))
    points[::97] = None
    return points


def _shapes() -> np.ndarray:
    holed = shapely.Polygon(
        [(20, 0), (30, 0), (30, 10), (20, 10)], [[(22, 2), (28, 2), (28, 8), (22, 8)]]
    )
    many = shapely.Point(5, 5).buffer(4, quad_segs=2000)
    return np.array([BOX(0, 0, 10, 10), holed, many, None, BOX(-5, -5, 60, 60)])


@pytest.mark.parametrize("chunk", [1, 7, 100, 4096, 10**6])
def test_point_chunks_give_the_pairs_of_one_tree_of_all_points(chunk: int) -> None:
    points, shapes = _points(), _shapes()
    want = parcels._covering(shapely.STRtree(points), shapes)
    got = parcels.PointIndex(points, chunk).covering(shapes)
    assert np.array_equal(got[0], want[0]) and np.array_equal(got[1], want[1])
    assert len(want[0]) > 1000


def test_box_index_finds_what_a_brute_force_box_test_finds() -> None:
    rng = np.random.default_rng(7)
    lo = rng.uniform(0, 1000, size=(5000, 2))
    bounds = np.column_stack([lo, lo + rng.uniform(0, 30, size=(5000, 2))])
    bounds[::50] = np.nan  # missing shapes are never found
    index = BoxIndex(bounds, block=16)
    for q in rng.uniform(-50, 1050, size=(200, 2)):
        x0, y0, x1, y1 = q[0], q[1], q[0] + 40, q[1] + 25
        want = np.flatnonzero(
            (bounds[:, 0] <= x1)
            & (bounds[:, 2] >= x0)
            & (bounds[:, 1] <= y1)
            & (bounds[:, 3] >= y0)
        )
        assert np.array_equal(index.query(x0, y0, x1, y1), want)


def test_hilbert_keys_follow_the_curve_and_put_missing_points_last() -> None:
    x = np.array([0.0, 0.0, 1.0, 1.0, np.nan])
    y = np.array([0.0, 1.0, 1.0, 0.0, 2.0])
    keys = hilbert_keys(x, y, order=1)
    assert keys.tolist() == [0, 1, 2, 3, 4]


def test_parcel_joins_are_byte_identical_at_several_chunk_sizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synth_parcels import NO_POINT, write_new_layers
    from synth_store import (
        CITY_A,
        CITY_B,
        write_attributes,
        write_places,
        write_polygon_part,
        write_polygons,
    )

    data = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    write_polygons(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    store.build_store(data)
    joins = data / "store" / "parcel_joins"
    files: dict[int, dict[str, bytes]] = {}
    for chunk in (1, 3, 4096, 10**9):
        parcels.build_parcel_joins(data, chunk=chunk)
        files[chunk] = {
            p.parent.name: p.read_bytes() for p in sorted(joins.glob("*/part.parquet"))
        }
    assert len(files[1]) >= 2
    assert all(f == files[1] for f in files.values())


REAL = os.environ.get("B2P_REAL_ALACHUA_GDB", "")


@pytest.mark.skipif(not REAL, reason="set B2P_REAL_ALACHUA_GDB to the real Parcels.gdb")
def test_real_alachua_has_the_same_distinct_ids_and_bytes_at_every_chunk_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real Alachua (CO_NO 11) from the local FGIO geodatabase: 107,934 distinct
    PARCEL_ID (the 2025-12-30 file; 06-DESIGN D-2.1 names 108,938, not found in it)."""
    data = Path(os.environ.get("B2P_DATA_DIR", tmp_path / "data"))
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_FGIO_GDB", REAL)
    script = _script()
    seen = []
    for chunk in (4096, 40_960, None):
        out = tmp_path / f"c{chunk}"
        out.mkdir()
        script.fetch(out, [11], chunk=chunk if chunk is not None else 10**9)
        part = out / "co_no=11" / "part.parquet"
        table = pq.read_table(part, columns=["parcel_id"])
        assert table.num_rows == len(set(table["parcel_id"].to_pylist())) == 107_934
        seen.append(part.read_bytes())
        if chunk is not None:
            shutil.rmtree(out)
    assert len(set(seen)) == 1
