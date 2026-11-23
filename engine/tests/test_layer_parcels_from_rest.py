"""Tests that the parcels-fgio layer is built from the REST parcel fetch when no File
Geodatabase is given (AMENDMENT-A1 A1-4: the parcel fetch is fully automatic; V25 row
18, 2026-11-23). Session V25 wrote them before the code. Without B2P_FGIO_GDB the
parcels-fgio fetch reads the parcels-fgio-rest layer (fetching it first when a county
is missing there) and writes one row per parcel id, as the GDB path does. The layer
is served synthetically from 127.0.0.1; every parcel is a planted box.
"""

import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from b2p.datalock import layer_dir, lock_path, read_lock
from b2p.registry import fetch_layer
from synth import REAL_LAYERS
from synth_arcgis_pbf import syn_layer, syn_parcels

REST, GDB = "parcels-fgio-rest", "parcels-fgio"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    entries = []
    for layer in (REST, GDB):
        shutil.copytree(REAL_LAYERS / layer, layers / layer)
        entries.append({"id": layer, "name": "x", "consumer_steps": []})
    (layers / "index.yaml").write_text(yaml.safe_dump({"layers": entries}), "utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_FGIO_REST_STREAMS", "2")
    monkeypatch.delenv("B2P_FGIO_GDB", raising=False)
    return data


def _rows() -> list[dict]:
    rows = syn_parcels(30)
    rows[1]["PARCEL_ID"] = rows[0]["PARCEL_ID"]  # one parcel id, two polygon rows
    return rows


def test_without_a_geodatabase_the_parcels_come_from_the_rest_fetch(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with syn_layer(_rows()) as state:
        monkeypatch.setenv("B2P_FGIO_REST_URL", state["url"])
        fetch_layer(GDB, [11])  # the REST layer is fetched first: no manual step
    sources = sorted(r.source for r in read_lock(lock_path()).entries)
    assert sources == [GDB, REST]
    rest = pq.read_table(layer_dir(REST, env) / "co_no=11" / "part.parquet")
    out = pq.read_table(layer_dir(GDB, env) / "co_no=11" / "part.parquet")
    ids = rest["parcel_id"].to_pylist()
    assert out.num_rows == len(set(ids)) == rest.num_rows - 1
    assert sorted(out["parcel_id"].to_pylist()) == sorted(set(ids))
    # independent area: the shapes of the REST rows of each id, summed by shapely
    want: dict[str, float] = {}
    for pid, wkb in zip(ids, rest["geometry"].to_pylist(), strict=True):
        if wkb is not None:
            want[pid] = want.get(pid, 0.0) + shapely.from_wkb(wkb).area
    got = dict(zip(out["parcel_id"].to_pylist(), out["lot_area_m2"].to_pylist(),
                   strict=True))  # fmt: skip
    for pid, area in want.items():
        assert got[pid] == pytest.approx(area, rel=1e-9), pid
    two = ids[0]
    assert dict(zip(out["parcel_id"].to_pylist(), out["polygon_rows"].to_pylist(),
                    strict=True))[two] == 2  # fmt: skip


def test_a_rest_layer_already_fetched_is_read_not_fetched_again(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with syn_layer(_rows()) as state:
        monkeypatch.setenv("B2P_FGIO_REST_URL", state["url"])
        fetch_layer(REST, [11])
        asked = len(state["log"])
        fetch_layer(GDB, [11])
        assert len(state["log"]) == asked, "the REST layer held the county already"
    assert pq.read_table(layer_dir(GDB, env) / "co_no=11" / "part.parquet").num_rows


def test_a_geodatabase_that_is_named_but_missing_still_asks_for_it(
    env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from b2p.download import ManualStepsNeeded

    monkeypatch.setenv("B2P_FGIO_GDB", str(tmp_path / "nope.gdb"))
    with pytest.raises(ManualStepsNeeded, match="does not exist"):
        fetch_layer(GDB, [11])
