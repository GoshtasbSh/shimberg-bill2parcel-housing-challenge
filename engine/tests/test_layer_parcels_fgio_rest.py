# These tests check the parcels-fgio-rest layer: a fetch through the registry writes
# one data.lock row with the reviewed public-record licence, a failed page writes no
# row and keeps the old data, and only Alachua is fetched here. Session V11b made them;
# the layer is served synthetically from 127.0.0.1.
import datetime as dt
import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import yaml
from b2p import arcgis_pbf
from b2p.datalock import layer_dir, lock_path, read_lock, verify_lock
from b2p.manifests import classify_licence
from b2p.registry import fetch_layer
from synth import REAL_LAYERS
from synth_arcgis_pbf import page_requests, syn_layer, syn_parcels

ID = "parcels-fgio-rest"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    shutil.copytree(REAL_LAYERS / ID, layers / ID)
    entry = {"id": ID, "name": "x", "consumer_steps": []}
    (layers / "index.yaml").write_text(yaml.safe_dump({"layers": [entry]}), "utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_FGIO_REST_STREAMS", "2")
    return data


def test_the_licence_is_the_reviewed_parcels_fgio_text() -> None:
    def licence(layer: str) -> str:
        text = (REAL_LAYERS / layer / "manifest.yaml").read_text("utf-8")
        return str(yaml.safe_load(text)["license"])

    assert licence(ID) == licence("parcels-fgio")
    assert classify_licence(licence(ID)) == "public-record"


def test_a_fetch_writes_one_lock_row_and_verifies(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with syn_layer(syn_parcels(30)) as state:
        monkeypatch.setenv("B2P_FGIO_REST_URL", state["url"])
        fetch_layer(ID, [11])
    rows = read_lock(lock_path()).entries
    assert len(rows) == 1
    row = rows[0]
    assert (row.source, row.county_fips, row.rows) == (ID, "12001", 30)
    assert row.licence_class == "public-record"
    assert row.last_edit_date == dt.date(2026, 10, 22)
    assert str(row.url).startswith("https://services9.arcgis.com/")
    part = layer_dir(ID, env) / "co_no=11" / "part.parquet"
    assert pq.read_schema(part).names == ["objectid", "co_no", "parcel_id", "geometry"]
    assert verify_lock(lock_path(), env) == []
    assert not list((env / "tmp").rglob("*.arrow"))  # no spool left behind


def test_a_failed_page_writes_no_lock_row_and_keeps_the_old_data(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = syn_parcels(30)
    with syn_layer(rows) as state:
        monkeypatch.setenv("B2P_FGIO_REST_URL", state["url"])
        fetch_layer(ID, [11])
        before = lock_path().read_bytes()
        old = layer_dir(ID, env)
        state["rows"] = syn_parcels(30)  # same ids; the third page now fails
        state["fail"] = {rows[20]["OBJECTID"]: ["truncate"] * 9}
        monkeypatch.setattr(arcgis_pbf, "_backoff", lambda ctx, attempt: 0.0)
        with pytest.raises(ValueError, match="after 6 attempts"):
            fetch_layer(ID, [11])
        assert len(page_requests(state)) > 5
    assert lock_path().read_bytes() == before
    assert layer_dir(ID, env) == old


@pytest.mark.parametrize("counties", [None, [12], [11, 12]])
def test_only_alachua_is_fetched_here(
    env: Path, monkeypatch: pytest.MonkeyPatch, counties: list[int] | None
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with syn_layer(syn_parcels(5)) as state:
        monkeypatch.setenv("B2P_FGIO_REST_URL", state["url"])
        with pytest.raises(ValueError, match="Alachua"):
            fetch_layer(ID, counties)
        assert state["log"] == []
    assert not lock_path().exists()
