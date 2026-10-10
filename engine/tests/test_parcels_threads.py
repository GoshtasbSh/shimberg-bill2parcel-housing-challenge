# These tests check that the parcel joins, which join the flood, transit, zoning and
# ACSC layers of a county on threads at once, and build_store, which builds the place
# lookup beside them, raise the failure the one-at-a-time order raised, swap nothing in
# after a lookup failure and write the same joins on every build. Session 03 made them
# in the performance pass; every layer is synthetic and written into tmp_path.
import hashlib
import time
from pathlib import Path
from typing import Any

import pytest
from b2p import parcels, store
from b2p.parcels import build_parcel_joins
from b2p.store import build_store
from synth_parcels import NO_POINT, write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    write_attributes,
    write_places,
    write_polygon_part,
    write_polygons,
)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    write_polygons(folder)
    write_polygon_part(folder, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    return folder


def _fails(message: str) -> Any:
    def join(*_args: Any) -> Any:
        raise ValueError(message)

    return join


def test_the_first_failing_join_in_the_old_order_is_the_one_raised(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(parcels, "_acsc", _fails("acsc-boundaries is broken"))
    monkeypatch.setattr(parcels, "_flood", _fails("flood-nfhl is broken"))
    with pytest.raises(ValueError, match="^flood-nfhl is broken$"):
        build_parcel_joins(data)
    monkeypatch.setattr(parcels, "_proxy", _fails("zoning-proxy is broken"))
    with pytest.raises(ValueError, match="^zoning-proxy is broken$"):
        build_parcel_joins(data)


def test_a_failing_join_leaves_no_joins_and_no_scratch_folder(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(parcels, "_transit", _fails("transit-gtfs is broken"))
    with pytest.raises(ValueError, match="transit-gtfs is broken"):
        build_parcel_joins(data)
    assert not (data / parcels.JOINS).exists()
    assert [p.name for p in (data / "tmp").iterdir()] == []


def test_repeated_builds_write_byte_identical_joins(data: Path) -> None:
    def digest() -> dict[str, str]:
        build_parcel_joins(data)
        files = sorted((data / parcels.JOINS).rglob("*.parquet"))
        return {
            p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        }

    first = digest()
    assert len(first) >= 2
    assert all(digest() == first for _ in range(3))


def _joins_bytes(data: Path) -> dict[str, bytes]:
    files = sorted((data / parcels.JOINS).rglob("*.parquet"))
    return {p.parent.name: p.read_bytes() for p in files}


def test_a_failing_place_lookup_is_raised_and_keeps_the_old_joins_and_store(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """build_store builds the lookup and the joins at once; the joins wait for the
    lookup before they are swapped in, so its failure changes nothing."""
    build_store(data)
    joins, built = _joins_bytes(data), (data / "b2p.duckdb").read_bytes()
    (data / "flood-nfhl").rename(data / "flood-nfhl-moved")  # new joins would differ

    def late_failure(_root: Path) -> int:
        time.sleep(0.5)  # the joins are written by now and wait for the lookup
        raise ValueError("places-census is broken")

    monkeypatch.setattr(store, "build_place_lookup", late_failure)
    with pytest.raises(ValueError, match="^places-census is broken$"):
        build_store(data)
    assert _joins_bytes(data) == joins
    assert (data / "b2p.duckdb").read_bytes() == built
    assert [p.name for p in (data / "tmp").iterdir()] == []


def test_the_lookup_failure_wins_when_the_joins_fail_too(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(parcels, "_flood", _fails("flood-nfhl is broken"))
    monkeypatch.setattr(store, "build_place_lookup", _fails("places-census is broken"))
    with pytest.raises(ValueError, match="^places-census is broken$"):
        build_store(data)


def test_a_failing_join_is_raised_after_the_lookup_is_swapped_in(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(parcels, "_flood", _fails("flood-nfhl is broken"))
    with pytest.raises(ValueError, match="^flood-nfhl is broken$"):
        build_store(data)
    assert list((data / store.LOOKUP).rglob("*.parquet"))
    assert not (data / parcels.JOINS).exists()
