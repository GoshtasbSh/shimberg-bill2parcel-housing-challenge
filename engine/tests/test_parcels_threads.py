# These tests check that the parcel joins, which join the flood, transit, zoning and
# ACSC layers of a county on threads at once, raise the failure the one-at-a-time order
# raised and write the same joins on every build. Session 03 made them in the
# performance pass; every layer is synthetic and written into tmp_path.
import hashlib
from pathlib import Path
from typing import Any

import pytest
from b2p import parcels
from b2p.parcels import build_parcel_joins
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
