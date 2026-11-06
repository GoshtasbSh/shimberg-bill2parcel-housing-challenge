"""These tests check the scale replica builder on a tiny synthetic source store.

Session V02b made them. They build county 11 and 12 synthetic data with the engine test
fixture, copy it into 1 and 3 fake counties and check row counts, county and FIPS
labels, that the engine reads every fake county, the cache hit and the cache miss when
the source or the builder version changes. No real data and no large store is used.
"""

import os
import sys
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from bench import scale_store
from bench.scale_store import ensure_replica, replica_counties, source_fingerprint

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "engine" / "tests"))
import synth_store  # noqa: E402  (engine test fixture, path set above)
from b2p import store  # noqa: E402
from b2p.pipeline import read_parcels  # noqa: E402


@pytest.fixture(scope="module")
def src(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return synth_store.build_sample(tmp_path_factory.mktemp("src") / "data")


def rows(path: Path) -> int:
    return int(pq.ParquetFile(path).metadata.num_rows)


def county11(src: Path, folder: str) -> int:
    return rows(src / folder / "co_no=11" / "part.parquet")


def count(data: Path, sql: str) -> int:
    con = store.connect(data)
    try:
        row = con.sql(sql).fetchone()
        assert row is not None
        return int(row[0])
    finally:
        con.close()


def test_replica_counties_start_at_alachua() -> None:
    assert replica_counties(1) == [11]
    assert replica_counties(3) == [11, 12, 13]
    assert replica_counties(67) == list(range(11, 78))


@pytest.mark.parametrize("n", [0, 68, -1])
def test_replica_counties_refuse_out_of_range(n: int) -> None:
    with pytest.raises(ValueError, match="1 to 67"):
        replica_counties(n)


@pytest.mark.parametrize("n", [1, 3])
def test_row_counts_are_n_times_source(src: Path, tmp_path: Path, n: int) -> None:
    rep = ensure_replica(src, n, tmp_path / "cache")
    assert rep.counties == replica_counties(n)
    poly = county11(src, "parcels-fgio")
    assert rep.parcel_rows == n * poly
    assert count(rep.path, "SELECT count(*) FROM parcel_polygons") == n * poly
    assert count(rep.path, "SELECT count(*) FROM parcels") == n * poly
    nal = county11(src, "nal-dor")
    assert count(rep.path, "SELECT count(*) FROM parcel_attributes") == n * nal
    place = county11(src, "store/parcel_place")
    assert count(rep.path, "SELECT count(*) FROM parcel_place") == n * place
    joins = county11(src, "store/parcel_joins")
    assert count(rep.path, "SELECT count(*) FROM parcel_joins") == n * joins
    fees = county11(src, "impact-fees")
    assert count(rep.path, "SELECT count(*) FROM impact_fees") == n * fees
    assert rep.disk_bytes > 0
    assert not rep.cache_hit


def test_every_co_no_and_fips_is_consistent(src: Path, tmp_path: Path) -> None:
    rep = ensure_replica(src, 3, tmp_path / "cache")
    for layer in ("parcels-fgio", "nal-dor", "impact-fees"):
        folders = sorted(p.name for p in (rep.path / layer).iterdir())
        assert folders == [f"co_no={c}" for c in rep.counties]
        for c in rep.counties:
            table = pq.read_table(rep.path / layer / f"co_no={c}" / "part.parquet")
            assert set(table.column("co_no").to_pylist()) == {c}
            if "county_fips" in table.column_names:
                want = {store.COUNTY_FIPS[c]}
                assert set(table.column("county_fips").to_pylist()) == want
    for c in rep.counties:
        for folder in ("store/parcel_place", "store/parcel_joins"):
            table = pq.read_table(rep.path / folder / f"co_no={c}" / "part.parquet")
            assert set(table.column("co_no").to_pylist()) == {c}
    con = store.connect(rep.path)
    try:
        bad = con.sql(
            "SELECT count(*) FROM parcels WHERE county_fips IS NULL"
        ).fetchone()
    finally:
        con.close()
    assert bad == (0,)


def test_schema_matches_source(src: Path, tmp_path: Path) -> None:
    rep = ensure_replica(src, 3, tmp_path / "cache")
    for layer in ("parcels-fgio", "nal-dor", "impact-fees", "store/parcel_joins"):
        want = pq.read_schema(src / layer / "co_no=11" / "part.parquet")
        for c in rep.counties:
            got = pq.read_schema(rep.path / layer / f"co_no={c}" / "part.parquet")
            assert got.equals(want)


def test_engine_reads_every_fake_county(src: Path, tmp_path: Path) -> None:
    rep = ensure_replica(src, 3, tmp_path / "cache")
    poly = county11(src, "parcels-fgio")
    for c in rep.counties:
        table = read_parcels(rep.path, [c])
        assert table.num_rows == poly
        assert set(table.column("co_no").to_pylist()) == {c}
        assert set(table.column("county_fips").to_pylist()) == {store.COUNTY_FIPS[c]}
    both = read_parcels(rep.path, rep.counties)
    assert both.num_rows == 3 * poly


def test_statewide_layers_use_own_rows_else_alachua_relabelled(
    src: Path, tmp_path: Path
) -> None:
    rep = ensure_replica(src, 3, tmp_path / "cache")
    con = store.connect(rep.path)
    try:
        bebr = dict(
            con.sql(
                "SELECT county_fips, ceiling_units_per_year FROM bebr_projections"
            ).fetchall()
        )
        mill = con.sql("SELECT co_no, count(*) FROM millage GROUP BY ALL").fetchall()
    finally:
        con.close()
    # The source has its own rows for 12001 and 12003; 12005 is filled from 12001.
    assert bebr == {"12001": 1389.2, "12003": 250.0, "12005": 1389.2}
    agg = (
        pq.read_table(src / "millage-dor" / "millage-dor.parquet")
        .group_by("co_no")
        .aggregate([("co_no", "count")])
        .to_pylist()
    )
    mill_src = {int(r["co_no"]): int(r["co_no_count"]) for r in agg}
    got = {int(a): int(b) for a, b in mill}
    assert got[11] == mill_src[11]
    assert got[13] == mill_src[11]  # filled from Alachua
    if 12 in mill_src:
        assert got[12] == mill_src[12]  # own rows kept


def test_source_is_not_changed(src: Path, tmp_path: Path) -> None:
    before = source_fingerprint(src)
    ensure_replica(src, 3, tmp_path / "cache")
    assert source_fingerprint(src) == before


def test_cache_hit_skips_rebuild(src: Path, tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    first = ensure_replica(src, 3, cache)
    part = first.path / "parcels-fgio" / "co_no=13" / "part.parquet"
    stamp = part.stat().st_mtime_ns
    second = ensure_replica(src, 3, cache)
    assert second.cache_hit and not first.cache_hit
    assert second.path == first.path
    assert second.build_s == first.build_s  # the recorded build time, not a new one
    assert part.stat().st_mtime_ns == stamp
    assert second.parcel_rows == first.parcel_rows
    assert second.disk_bytes == first.disk_bytes


def test_cache_key_has_size_and_builder_version(src: Path, tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    a = ensure_replica(src, 1, cache)
    b = ensure_replica(src, 3, cache)
    assert a.path != b.path


def test_cache_misses_when_source_changes(src: Path, tmp_path: Path) -> None:
    # Work on a copy of the source so the module fixture stays untouched.
    import shutil

    mine = tmp_path / "mine"
    shutil.copytree(src, mine)
    cache = tmp_path / "cache"
    first = ensure_replica(mine, 3, cache)
    nal = mine / "nal-dor" / "co_no=11" / "part.parquet"
    stat = nal.stat()
    os.utime(nal, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    second = ensure_replica(mine, 3, cache)
    assert not second.cache_hit
    assert second.path != first.path
    assert not first.path.exists()  # the stale copy of the same size is removed
    assert ensure_replica(mine, 3, cache).cache_hit


def test_cache_misses_when_builder_version_changes(
    src: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    first = ensure_replica(src, 1, cache)
    monkeypatch.setattr(scale_store, "BUILDER_VERSION", scale_store.BUILDER_VERSION + 1)
    second = ensure_replica(src, 1, cache)
    assert not second.cache_hit
    assert second.path != first.path


def test_incomplete_cache_entry_is_rebuilt(src: Path, tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    first = ensure_replica(src, 1, cache)
    (first.path / "meta.json").unlink()  # meta.json is written last
    again = ensure_replica(src, 1, cache)
    assert not again.cache_hit
    assert count(again.path, "SELECT count(*) FROM parcels") == first.parcel_rows


def test_missing_source_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="parcels-fgio"):
        ensure_replica(tmp_path / "nothing", 1, tmp_path / "cache")


ENGINE_FILES = ("parcels_view.sql", "parcels_view.py", "store.py")


@pytest.fixture
def fake_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the three engine files the replica view SQL comes from."""
    import shutil

    real = Path(scale_store.b2p.__file__).resolve().parent
    mine = tmp_path / "engine_b2p"
    mine.mkdir()
    for name in ENGINE_FILES:
        shutil.copy2(real / name, mine / name)
    monkeypatch.setattr(scale_store, "_engine_dir", lambda: mine)
    return mine


@pytest.mark.parametrize("name", ENGINE_FILES)
def test_fingerprint_changes_with_each_engine_view_file(
    src: Path, fake_engine: Path, name: str
) -> None:
    before = source_fingerprint(src)
    assert source_fingerprint(src) == before
    with (fake_engine / name).open("a", encoding="utf-8") as f:
        f.write("\n# changed\n")
    assert source_fingerprint(src) != before


def test_cache_misses_when_engine_view_sql_changes(
    src: Path, tmp_path: Path, fake_engine: Path
) -> None:
    cache = tmp_path / "cache"
    first = ensure_replica(src, 1, cache)
    assert ensure_replica(src, 1, cache).cache_hit
    with (fake_engine / "parcels_view.sql").open("a", encoding="utf-8") as f:
        f.write("\n-- new engine view\n")
    second = ensure_replica(src, 1, cache)
    assert not second.cache_hit
    assert second.path != first.path


def test_meta_without_completed_flag_is_not_a_hit(src: Path, tmp_path: Path) -> None:
    import json

    cache = tmp_path / "cache"
    first = ensure_replica(src, 1, cache)
    meta_path = first.path / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["complete"] is True
    del meta["complete"]  # a meta that does not record a finished build
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    again = ensure_replica(src, 1, cache)
    assert not again.cache_hit
    assert json.loads((again.path / "meta.json").read_text("utf-8"))["complete"]


def test_meta_is_written_atomically_and_last(src: Path, tmp_path: Path) -> None:
    rep = ensure_replica(src, 1, tmp_path / "cache")
    assert not list(rep.path.glob("meta.json.*"))  # no temp file left
    assert (rep.path / "meta.json").stat().st_mtime_ns >= (
        rep.path / store.STORE
    ).stat().st_mtime_ns
