# These tests prove the D-1.29 acceptance rule of the V22 fix round: the walk network
# changes no non-Live-Local output. transit_dist_m and transit_within_1mi of the
# synthetic sample equal the pre-V22 values (digest taken with main 09f7a02 code), and
# adding transit-ntad stops and roads-tiger roads changes no benchmark output while
# walk_dist_m appears. Session V22 (fix round) made them; all data is synthetic.
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from b2p import runnames
from b2p.pipeline import run_deterministic
from b2p.store import build_store
from synth_store import build_sample, write_illustrative_assumptions, write_part

# sha256 of the sorted "co_no|parcel_id|transit_dist_m|transit_within_1mi" lines of the
# synthetic sample's parcel_joins, built by main 09f7a02 (pre-V22) on 2026-11-08.
PRE_V22 = "ed01eb936c09923fbced94276a78e0d71534c19939e4cda2a6ead61c52dfabb0"
WALK_STOP = (-82.39, 29.65)  # on the first county 11 parcel; the GTFS stop is 1.1 km


def digest(data: Path) -> str:
    rows = joins(data, ["transit_dist_m", "transit_within_1mi"]).to_pylist()
    rows.sort(key=lambda d: (d["co_no"], d["parcel_id"]))
    text = "\n".join(
        f"{d['co_no']}|{d['parcel_id']}|{d['transit_dist_m']!r}|"
        f"{d['transit_within_1mi']}"
        for d in rows
    )
    return hashlib.sha256(text.encode()).hexdigest()


def joins(data: Path, columns: list[str]) -> pa.Table:
    parts = sorted((data / "store" / "parcel_joins").glob("co_no=*/part.parquet"))
    keep = ["co_no", "parcel_id", *columns]
    return pa.concat_tables(pq.read_table(p, columns=keep) for p in parts)


def outputs(run: Path) -> dict[str, object]:
    """Every scenario table and funnel of a deterministic run, without run ids."""
    found: dict[str, object] = {}
    for p in sorted(run.rglob("*")):
        name = p.relative_to(run).as_posix()
        if p.suffix == ".parquet":
            found[name] = pq.read_table(p)
        elif p.name == "funnel.json":
            found[name] = json.loads(p.read_text(encoding="utf-8"))
    return found


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("zero-change") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


def add_walk_layers(data: Path) -> None:
    write_part(
        data,
        "transit-ntad",
        11,
        {
            "stop_id": ["W1"],
            "stop_type_text": ['"Bus"'],
            "lon": [WALK_STOP[0]],
            "lat": [WALK_STOP[1]],
        },
    )
    road = shapely.LineString(
        np.column_stack((np.linspace(-82.40, -82.20, 401), np.full(401, 29.65)))
    )
    geometry = pa.array([shapely.to_wkb(road)], pa.binary())
    write_part(data, "roads-tiger", 11, {"geometry": geometry})


def test_sample_transit_distance_equals_the_pre_v22_values(sample: Path) -> None:
    assert digest(sample) == PRE_V22


def test_walk_layers_change_no_benchmark_output(sample: Path, tmp_path: Path) -> None:
    scenarios = list(runnames.DEFAULT_SCENARIOS)
    args = {"data": sample, "assumptions": sample / "illustrative.yaml"}
    before = outputs(run_deterministic([11], scenarios, tmp_path / "a", **args))
    add_walk_layers(sample)
    build_store(sample)
    assert digest(sample) == PRE_V22
    walk = joins(sample, ["walk_dist_m", "walk_dist_basis"]).to_pylist()
    first = next(r for r in walk if r["parcel_id"] == "00042")
    assert first["walk_dist_basis"] == "network" and first["walk_dist_m"] < 1.0
    after = outputs(run_deterministic([11], scenarios, tmp_path / "b", **args))
    assert before.keys() == after.keys() and len(before) > len(scenarios)
    for name, table in before.items():
        if isinstance(table, dict):
            assert after[name] == table, name
        else:
            assert after[name].equals(table), name  # type: ignore[attr-defined]
