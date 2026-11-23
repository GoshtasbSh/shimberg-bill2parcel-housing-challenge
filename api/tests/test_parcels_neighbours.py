# These tests check the Session V06 sketch neighbours (ARCH-7): the bbox and Hilbert
# index finds every parcel within NEIGHBOR_M, nearest first with equal distances in
# store order, as a brute-force distance test over every shape of the county does,
# and keeps no decoded shape or STRtree. The shapes are synthetic.
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from b2p.store import build_store
from b2p_api import parcels, store
from b2p_api.app import RECORDINGS, Settings
from synth_store import write_polygon_part


def tiny_store(
    tmp_path: Path, rows: list[tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """Write a store holding only county 11 polygons (id, shapely geometry) rows."""
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "tiny"))
    data = tmp_path / "tiny"
    write_polygon_part(data, 11, [(pid, -82.3, 29.6) for pid, _ in rows])
    part = data / "parcels-fgio" / "co_no=11" / "part.parquet"
    table = pq.read_table(part)
    wkb = pa.array([shapely.to_wkb(g) for _, g in rows], pa.binary())
    table = table.set_column(table.schema.get_field_index("geometry"), "geometry", wkb)
    pq.write_table(table, part)
    build_store(data)
    return Settings(
        workspace=tmp_path / "ws",
        sample=True,
        data_dir=data,
        layers_dir=tmp_path / "layers",
        assumptions=tmp_path / "a.yaml",
        origins=("http://localhost:5173",),
        env_file=tmp_path / "no.env",
        counties=(11,),
        label="synthetic sample (illustrative)",
        statute_cache=data / "statutes",
        recordings_dir=RECORDINGS,
        summary_recordings_dir=tmp_path / "summaries",
    )


def sketch(s: Settings, parcel_id: str) -> str:
    cur = store.store_cursor(s)
    try:
        return parcels.parcel_svg(s, cur, 11, parcel_id)
    finally:
        cur.close()


def _rows() -> list[tuple[str, Any]]:
    rng = np.random.default_rng(11)
    rows: list[tuple[str, Any]] = []
    for i in range(400):
        x, y = rng.uniform(0, 600, 2)
        w, h = rng.uniform(5, 40, 2)
        rows.append((f"P{i:04d}", shapely.box(x, y, x + w, y + h)))
    for i in range(80):  # a dense block of equal boxes: many equal distances
        rows.append((f"Q{i:03d}", shapely.box(700, 700, 720, 730)))
    rows.append(("BIG", shapely.Point(300, 300).buffer(50, quad_segs=600)))
    rows.append(("EMPTY", shapely.Polygon()))
    return rows


def _brute(rows: list[tuple[str, Any]], pid: str) -> str:
    """The sketch from a test of every shape: dwithin, then distance, then row."""
    ids = [r[0] for r in rows]
    shapes = np.array([r[1] for r in rows], dtype=object)
    i = ids.index(pid)
    target = shapes[i]
    others = np.array([j for j in range(len(rows)) if j != i])
    near = others[shapely.dwithin(shapes[others], target, parcels.NEIGHBOR_M)]
    order = np.argsort(shapely.distance(shapes[near], target), kind="stable")
    near = near[order][: parcels.NEIGHBORS_MAX]
    drawn = [("parcel", parcels._simplified(target))]
    drawn += [("neighbor", parcels._simplified(g)) for g in shapes[near]]
    drawn = parcels._to_mercator(drawn)  # the sketch is drawn in Web Mercator (basemap)
    bounds = tuple(shapely.total_bounds([g for _, g in drawn]).tolist())
    return parcels._svg(pid, drawn, bounds)


def test_sketch_neighbours_match_a_brute_force_distance_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _rows()
    s = tiny_store(tmp_path, rows, monkeypatch)
    picks = [r[0] for r in rows[::7]] + ["Q000", "Q050", "BIG"]
    for pid in picks:
        assert sketch(s, pid) == _brute([r for r in rows if r[0] != "EMPTY"], pid), pid


def test_the_county_index_keeps_wkb_and_boxes_not_decoded_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = tiny_store(tmp_path, _rows(), monkeypatch)
    sketch(s, "P0001")
    (index,) = [
        t for k, t in parcels._TREES.items() if k[1] == str(s.data_dir.resolve())
    ]
    assert not hasattr(index, "tree") and not hasattr(index, "geoms")
    assert index.boxes.boxes.shape[1] == 4
    assert len(index.wkb) == len(index.index)  # one WKB per stored row
