"""Tests for the county-first parcels read (Session V02b, AMENDMENT-A1 A1-3a item 1).

read_parcels must return exactly what SELECT ... FROM parcels WHERE co_no IN (...) ORDER
BY ALL returns from the stored view (same table_hash: columns, types, rows, NULLs), for
every county and chunk of counties, with layers missing, and its time must not grow with
the other counties in the store. The histograms take the run's parcels table instead of
reading the store again.
"""

import statistics
import time
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import histograms, pipeline
from b2p.assumptions import load_assumptions
from b2p.parcels_view import county_parcels_sql, parcels_sql
from b2p.pipeline import PARCEL_COLUMNS, read_parcels, table_hash
from b2p.store import _create_views, build_store, connect
from synth_parcels import NO_POINT, write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_point,
    parcels,
    write_attributes,
    write_places,
    write_polygon_part,
    write_polygons,
)
from test_parcels_rows import add_copy, write_duplicates

CHUNKS = [[11], [12], [13], [11, 12], [12, 13], [11, 12, 13]]


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def old_read(data: Path, counties: list[int]) -> pa.Table:
    """The read as it was before Session V02b: the stored view, filtered after."""
    con = connect(data)
    try:
        keep = ", ".join(str(n) for n in counties)
        sql = (
            f"SELECT {', '.join(PARCEL_COLUMNS)} FROM parcels "  # noqa: S608
            f"WHERE co_no IN ({keep}) ORDER BY ALL"
        )
        return con.sql(sql).to_arrow_table().combine_chunks()
    finally:
        con.close()


def write_everything(data: Path) -> None:
    """Counties 11, 12, 13 with duplicates, a NULL parcel id, a point outside every
    place, a polygon without a point, county rents and every fee area."""
    write_polygons(data)
    rows = [(p, *parcel_point(co, i)) for co, i, p in parcels() if co == 11]
    write_polygon_part(data, 11, [*rows, (None, *parcel_point(11, 4))])  # type: ignore[list-item]
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    write_duplicates(data)
    # An older assessment year of one parcel, and a not_stated fee row in each county.
    nal = data / "nal-dor" / "co_no=11" / "part.parquet"
    table = pq.read_table(nal)
    older = table.slice(3, 1)
    i = older.schema.get_field_index("asmnt_yr")
    older = older.set_column(i, "asmnt_yr", pa.array([2020], pa.int64()))
    pq.write_table(pa.concat_tables([table, older]), nal)
    fees = data / "impact-fees" / "co_no=11" / "part.parquet"
    base = pq.read_table(fees)
    extra = base.slice(0, 1).to_pydict()
    extra["applies_in"] = ["not_stated"]
    other = pa.table(extra, schema=base.schema)
    pq.write_table(pa.concat_tables([base, other]), fees)
    county12 = base.slice(1, 1).to_pydict()
    county12["co_no"] = [12]
    county12["county_fips"] = ["12003"]
    pq.write_table(
        pa.table(county12, schema=base.schema),
        _part(data, "impact-fees", 12),
    )
    add_copy(data, "bebr-projections", 0, {"county_fips": "12003"})


def _part(data: Path, layer: str, co_no: int) -> Path:
    path = data / layer / f"co_no={co_no:02d}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# Layer folders taken out before the store is built: the view must still be typed.
MISSING = [
    [],
    ["nal-dor"],
    ["places-census"],
    ["millage-dor", "impact-fees"],
    ["rents-acs", "income-limits-fhfc", "bebr-projections"],
    [
        "flood-nfhl",
        "transit-gtfs",
        "zoning-verified",
        "zoning-proxy",
        "acsc-boundaries",
    ],
    [
        "nal-dor",
        "places-census",
        "millage-dor",
        "impact-fees",
        "rents-acs",
        "income-limits-fhfc",
        "bebr-projections",
        "flood-nfhl",
        "transit-gtfs",
        "zoning-verified",
        "zoning-proxy",
        "acsc-boundaries",
    ],  # fmt: skip
]


@pytest.mark.parametrize("missing", MISSING, ids=lambda m: f"missing-{len(m)}")
def test_county_read_hashes_like_the_stored_view_for_every_chunk(
    data: Path, missing: list[str]
) -> None:
    import shutil

    write_everything(data)
    for layer in missing:
        shutil.rmtree(data / layer, ignore_errors=True)
    build_store(data)
    for chunk in CHUNKS:
        old = old_read(data, chunk)
        new = read_parcels(data, chunk)
        assert new.schema == old.schema, chunk
        assert new.num_rows == old.num_rows > 0, chunk
        assert table_hash(new) == table_hash(old), chunk


def test_the_filtered_query_and_the_stored_view_come_from_one_template() -> None:
    views = {"parcel_polygons", "parcel_attributes"}
    stored = parcels_sql(views)
    assert "CREATE VIEW parcels AS WITH " in stored
    assert "co_no IN" not in stored
    read = county_parcels_sql(views, [11, 12], ", ".join(PARCEL_COLUMNS))
    assert "CREATE VIEW" not in read and "{" not in read
    # Every source below a whole-store window or aggregate carries the filter.
    assert read.count("co_no IN (11, 12)") >= 6
    assert read.endswith("ORDER BY ALL")


def test_read_parcels_does_not_need_a_rebuilt_store(data: Path) -> None:
    """A store whose stored view is an old one still reads through the new SQL."""
    write_everything(data)
    build_store(data)
    con = duckdb.connect(str(data / "b2p.duckdb"))
    con.execute("DROP VIEW parcels")
    # An old, wrong, view text that would give other rows if the read used it.
    con.execute("CREATE VIEW parcels AS SELECT 1 AS co_no")
    con.close()
    table = read_parcels(data, [11])
    assert table.num_rows > 1 and table.column_names == list(PARCEL_COLUMNS)


def test_read_parcels_still_refuses_a_county_without_parcels(data: Path) -> None:
    write_everything(data)
    build_store(data)
    with pytest.raises(ValueError, match="no parcels for county"):
        read_parcels(data, [11, 40])
    with pytest.raises(ValueError, match="run from 11 to 77"):
        read_parcels(data, [5])


def test_histograms_build_reuses_the_run_table_and_skips_the_store(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.pipeline import run_deterministic_with_parcels
    from synth_store import build_sample

    build_sample(data)
    folder, table = run_deterministic_with_parcels(
        [11], ["adu-benchmark"], tmp_path / "out", data
    )
    settings = histograms.HistogramSettings.from_assumptions(
        load_assumptions(pipeline.ASSUMPTIONS)
    )
    alone = histograms.build(folder, ["adu-benchmark"], settings, data)
    calls: list[Any] = []
    real = histograms.read_parcels

    def counted(*args: Any) -> pa.Table:
        calls.append(args)
        return real(*args)

    monkeypatch.setattr(histograms, "read_parcels", counted)
    again = histograms.build(folder, ["adu-benchmark"], settings, data, table)
    assert calls == []
    standalone = histograms.build(folder, ["adu-benchmark"], settings, data)
    assert len(calls) == 1
    for other in (again, standalone):
        assert other.strata == alone.strata
        assert np.array_equal(other.units, alone.units)
        assert np.array_equal(other.parcels, alone.parcels)
        assert np.array_equal(other.atom_cost, alone.atom_cost)
    assert table_hash(table) == table_hash(read_parcels(data, [11]))


# ----- scaling: the read of one county does not grow with the store -----

ROWS = 20000  # parcels per synthetic county: modest, so the test runs in seconds


def write_county(root: Path, co_no: int) -> None:
    """One synthetic county of ROWS parcels, a tenth with two assessment years."""
    rng = np.random.default_rng(co_no)
    ids = pa.array([f"P{co_no}-{i:06d}" for i in range(ROWS)])
    co = pa.array(np.full(ROWS, co_no, dtype=np.int16))
    lon = rng.uniform(-82.5, -82.0, ROWS)
    lat = rng.uniform(29.5, 30.0, ROWS)
    poly = {
        "co_no": co,
        "parcel_id": ids,
        "lot_area_m2": pa.array(rng.uniform(300, 3000, ROWS)),
        "lon": pa.array(lon),
        "lat": pa.array(lat),
    }
    twice = ROWS // 10

    def nal(years: list[int], n: int) -> dict[str, pa.Array]:
        cols: dict[str, Any] = {
            "co_no": pa.array(np.full(n, co_no, dtype=np.int16)),
            "parcel_id": ids.slice(0, n),
            "asmnt_yr": pa.array(np.full(n, years[0], dtype=np.int64)),
        }
        for name in ("jv", "lnd_val", "tot_lvg_area", "act_yr_blt"):
            cols[name] = pa.array(rng.integers(1, 10**6, n))
        cols["homestead"] = pa.array(rng.integers(0, 2, n).astype(bool))
        for name, value in (
            ("dor_uc", "001"),
            ("phy_zipcd", "32601"),
            ("tax_auth_cd", "0100"),
        ):
            cols[name] = pa.array([value] * n)
        return cols

    tables = {
        "parcels-fgio": poly,
        "nal-dor": {
            k: pa.concat_arrays([a, b])
            for (k, a), b in zip(
                nal([2026], ROWS).items(), nal([2020], twice).values(), strict=True
            )
        },
        "store/parcel_place": {
            "co_no": co,
            "parcel_id": ids,
            "place_geoid": pa.array(["1200001" if i % 2 else "" for i in range(ROWS)]),
        },
        "store/parcel_joins": {
            "co_no": co,
            "parcel_id": ids,
            "flood_zone": pa.array(["X"] * ROWS),
            "sfha": pa.array([False] * ROWS),
            "flood_reason": pa.nulls(ROWS, pa.string()),
            "transit_dist_m": pa.array(rng.uniform(0, 5000, ROWS)),
            "transit_within_1mi": pa.array([True] * ROWS),
            "zoning_class": pa.array(["single_family"] * ROWS),
            "zoning_source": pa.array(["synthetic"] * ROWS),
            "zoning_confidence": pa.array(np.full(ROWS, 0.5)),
            "zoning_reason": pa.nulls(ROWS, pa.string()),
            "in_acsc": pa.array([False] * ROWS),
            "acsc_name": pa.nulls(ROWS, pa.string()),
        },
    }
    for layer, columns in tables.items():
        path = root / layer / f"co_no={co_no:02d}" / "part.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table(columns), path)


def scaled_store(root: Path, counties: list[int]) -> Path:
    from b2p.store import partitions

    for co_no in counties:
        write_county(root, co_no)
    sources = {
        view: partitions(root / folder)
        for view, folder in (
            ("parcel_polygons", "parcels-fgio"),
            ("parcel_attributes", "nal-dor"),
            ("parcel_place", "store/parcel_place"),
            ("parcel_joins", "store/parcel_joins"),
        )
    }
    con = duckdb.connect(str(root / "b2p.duckdb"))
    try:
        _create_views(con, sources)
    finally:
        con.close()
    return root


def ratio(
    call: Any, small: Path, large: Path, runs: int = 7
) -> tuple[float, float, float]:
    """Return median seconds on the small store, on the large one, and their ratio.

    The two stores are timed alternately after one warm call each, so a load change on
    a shared machine moves both medians the same way.
    """
    times: dict[Path, list[float]] = {small: [], large: []}
    for store in (small, large):
        call(store)
    for _ in range(runs):
        for store in (small, large):
            start = time.perf_counter()
            call(store)
            times[store].append(time.perf_counter() - start)
    lo, hi = (statistics.median(times[p]) for p in (small, large))
    return lo, hi, hi / lo


def test_one_county_read_time_does_not_grow_with_the_store(tmp_path: Path) -> None:
    small = scaled_store(tmp_path / "x1", [11])
    large = scaled_store(tmp_path / "x25", list(range(11, 36)))
    assert table_hash(read_parcels(small, [11])) == table_hash(
        read_parcels(large, [11])
    )
    assert table_hash(read_parcels(large, [11])) == table_hash(old_read(large, [11]))
    # Ratios, not absolute times, so a loaded machine does not flip the test. The
    # bound 1.5 is an estimate: a flat read gives about 1.0 to 1.3, and the view read
    # (old_read) grows with the store; one retry covers a load spike in the new read.
    old = ratio(lambda p: old_read(p, [11]), small, large)
    best = 99.0
    for _ in range(2):
        lo, hi, best = ratio(lambda p: read_parcels(p, [11]), small, large)
        print(
            f"ms new {lo * 1e3:.0f}/{hi * 1e3:.0f}, "
            f"old {old[0] * 1e3:.0f}/{old[1] * 1e3:.0f}"
        )
        print(f"x25/x1 new {best:.2f}, old view {old[2]:.2f}")
        if best < 1.5:
            break
    assert best < 1.5


def test_pipeline_reads_through_the_county_first_sql() -> None:
    assert pipeline.county_parcels_sql is county_parcels_sql
