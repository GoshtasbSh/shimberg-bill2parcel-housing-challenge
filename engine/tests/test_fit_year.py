"""These tests check b2p.fit_year, the fit-year data folder of V20 WP3b (STATUS "V20
WP3b answers" and "V20 WP3b cutoff correction"): the {y-1}F Map Data PIN polygons as
parcels-fgio, the NAL rolled back at ACT_YR_BLT >= y-1 as nal-dor, the other layers
hard-linked, a derived data.lock with its own sha, its own store, the base and +10%
run pair and the stacked fit. Session V20 made them; all data is synthetic.
"""

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pyproj
import pytest
import shapely
from b2p import fit
from b2p import fit_year as fy
from b2p.datalock import (
    DataLock,
    LockRow,
    layer_dir,
    pinned,
    read_lock,
    store_lock_sha,
    verify_lock,
    write_lock,
)
from b2p.download import snapshot_of
from b2p.registry import scan
from b2p.vintage import (
    PARCELS,
    Catalogue,
    MissingVintage,
    VintageInput,
    lock_rows,
    with_catalogue,
)
from synth_store import NO_NAL, build_sample, nal_columns, parcel_point, parcels
from test_fit_floor import neutral, pair, target_of

Y = 2016  # fit year; atoms from the 2015F PIN roll, rollback ACT_YR_BLT >= 2015
FT2 = (1200 / 3937) ** 2  # one US survey square foot in m2 (EPSG:2238 unit)
TO_FT = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:2238", always_xy=True)
URL = "https://floridarevenue.com/syn/2015F/alachua_pin.zip"
WHEN = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
# parcel_id -> (act_yr_blt, dor_uc) of the synthetic NAL; every other row 1990, "001"
NAL_EDITS = {
    "SYN-11003": (2015, "011"),  # built in y-1: rolled back, vacant commercial
    "SYN-11004": (2016, "004"),  # built in y: rolled back, vacant residential
    "SYN-11006": (2014, "001"),  # built before y-1: kept
    "SYN-11008": (2015, "055"),  # rolled back, agricultural: no vacant code
}
TWO_ROWS = "SYN-11007"  # a multipart parcel: two adjacent boxes
LEFT_OUT = "SYN-11010"  # in the NAL, not in the PIN roll
EXTRA = "SYN-11999"  # in the PIN roll, not in the NAL
SCENARIOS = ["adu-benchmark", "missing-middle-benchmark"]


def _box(lon: float, lat: float, dx: float = 0.0) -> Any:
    x, y = TO_FT.transform(lon, lat)
    return shapely.box(x - 50 + dx, y - 25, x + 50 + dx, y + 25)  # 100 ft x 50 ft


def _licence(layer: str) -> str:
    states = {s.id: s for s in scan()}
    manifest = states[layer].manifest
    assert manifest is not None
    return manifest.license


def _row(layer: str, scope: Path, fips: str) -> LockRow:
    from b2p.manifests import classify_licence

    snap = snapshot_of(scope, WHEN.date())
    text = _licence(layer)
    return LockRow(
        source=layer, county_fips=fips, url=f"https://example.org/syn/{layer}",
        last_edit_date=WHEN.date(), rows=snap.rows, distinct_ids=snap.rows,
        sha256=snap.sha256, licence_text=text, licence_class=classify_licence(text),
        fetched_at=WHEN,
    )  # fmt: skip


def _write_nal(data: Path) -> None:
    ids = [p for co, _, p in parcels() if co == 11 and (co, p) not in NO_NAL]
    cols = nal_columns(11, ids)
    built = [NAL_EDITS.get(i, (1990, "001"))[0] for i in ids]
    cols["act_yr_blt"] = pa.array(built, pa.int64())
    cols["dor_uc"] = pa.array([NAL_EDITS.get(i, (1990, "001"))[1] for i in ids])
    pq.write_table(pa.table(cols), data / "nal-dor" / "co_no=11" / "part.parquet")


def _write_pins(data: Path) -> None:
    rows: list[tuple[str | None, Any]] = []
    for co, i, pid in parcels():
        if co != 11 or pid == LEFT_OUT:
            continue
        lon, lat = parcel_point(co, i)
        rows.append((pid, _box(lon, lat)))
        if pid == TWO_ROWS:
            rows.append((pid, _box(lon, lat, dx=100.0)))
    rows += [(EXTRA, _box(-82.5, 29.65)), ("0", _box(-82.5, 29.66))]
    table = pa.table(
        {
            "co_no": pa.array([11] * len(rows), pa.int16()),
            "vintage": ["2015F"] * len(rows),
            "fid": list(range(len(rows))),
            "parcel_id": [r[0] for r in rows],
            "geometry": pa.array([shapely.to_wkb(r[1]) for r in rows], pa.binary()),
        }
    )
    item = VintageInput(
        input_id="parcels-mapdata-dor-2015f", layer=PARCELS, kind="mapdata-pin",
        vintage="2015F", roll_year=2015, file="pin", url=URL, bytes=10,
        sha256="c" * 64, asof=dt.date(2015, 3, 18), asof_evidence="synthetic",
        rows=len(rows), distinct_ids=len({r[0] for r in rows}) - 1,
        details={"crs": "EPSG:2238"},
    )  # fmt: skip
    cat = Catalogue(inputs=[item], skipped=[])
    path = data / PARCELS / "co_no=11" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table.cast(with_catalogue(table.schema, cat)), path)


def _lock(data: Path, path: Path) -> None:
    rows = []
    for layer in ("nal-dor", "parcels-fgio"):
        for co, fips in ((11, "12001"), (12, "12003")):
            rows.append(_row(layer, data / layer / f"co_no={co}", fips))
    rows.append(_row(PARCELS, data / PARCELS / "co_no=11", "12001"))
    extra = lock_rows(data / PARCELS, PARCELS, _licence(PARCELS))
    rows += [r.model_copy(update={"fetched_at": WHEN}) for r in extra]
    write_lock(path, DataLock(schema_version=1, entries=rows))


def _digest(folder: Path) -> str:
    return snapshot_of(folder, WHEN.date()).sha256


@pytest.fixture(scope="module")
def src(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("fit-year-src")
    data = build_sample(root / "data")
    _write_nal(data)
    _write_pins(data)
    lock = root / "data.lock"
    _lock(data, lock)
    nal = _digest(data / "nal-dor")
    return {"data": data, "lock": lock, "root": root,
            "lock_bytes": lock.read_bytes(), "nal": nal}  # fmt: skip


@pytest.fixture(scope="module")
def built(src: dict[str, Any]) -> fy.FitYear:
    return fy.build(Y, src["data"], src["lock"], src["root"] / "fy-2016")


def _parcels_of(b: fy.FitYear) -> dict[str, dict[str, Any]]:
    path = layer_dir("parcels-fgio", b.data) / "co_no=11" / "part.parquet"
    return {r["parcel_id"]: r for r in pq.read_table(path).to_pylist()}


def _nal_of(b: fy.FitYear) -> dict[str, dict[str, Any]]:
    path = layer_dir("nal-dor", b.data) / "co_no=11" / "part.parquet"
    return {r["parcel_id"]: r for r in pq.read_table(path).to_pylist()}


def _pin_ids() -> set[str]:
    ids = {p for co, _, p in parcels() if co == 11 and p != LEFT_OUT}
    return ids | {EXTRA}


# --- the rule ------------------------------------------------------------------


def test_the_rollback_cutoff_is_the_pin_roll_year(built: fy.FitYear) -> None:
    assert fy.ROLLBACK_CUTOFF == "pin_roll_year"
    assert fy.cutoff_year(2016) == 2015
    assert fy.pin_vintage(2016) == "2015F"
    assert built.protocol["rollback_cutoff"] == "pin_roll_year"
    assert built.protocol["parcels"]["rollback_cutoff"] == "act_yr_blt >= 2015"


@pytest.mark.parametrize(
    ("code", "vacant"),
    [("001", "000"), ("004", "000"), ("009", "000"), ("011", "010"),
     ("039", "010"), ("041", "040"), ("071", "070"), ("086", "080"),
     ("000", "000"), ("055", None), ("061", None), ("091", None), (None, None),
     ("1", None), ("abc", None)],
)  # fmt: skip
def test_a_rolled_back_parcel_takes_the_vacant_code_of_its_group(
    code: str | None, vacant: str | None
) -> None:
    assert fy.vacant_code(code) == vacant


def test_the_labels_and_the_outcome_note(built: fy.FitYear) -> None:
    assert fy.ZONING_LABEL == "fit-year zoning NOT FOUND, today's rules used"
    assert fy.CHECK_LABEL == "proxy atoms: today's parcels"
    assert built.protocol["zoning"] == fy.ZONING_LABEL
    assert "neither atom state nor" in fy.OUTCOME_NOTE
    assert built.protocol["outcome_note"] == fy.OUTCOME_NOTE


def test_a_fit_year_without_its_pin_roll_is_missing(
    src: dict[str, Any], tmp_path: Path
) -> None:
    with pytest.raises(MissingVintage, match="2014F"):
        fy.build(2015, src["data"], src["lock"], tmp_path / "fy-2015")


# --- parcels-fgio from the PIN polygons -------------------------------------------


def test_one_parcel_row_per_usable_pin_id(built: fy.FitYear) -> None:
    got = _parcels_of(built)
    assert set(got) == _pin_ids()  # "0" has no id; LEFT_OUT is not in the roll
    assert got[TWO_ROWS]["polygon_rows"] == 2
    assert built.protocol["parcels"]["unusable_ids"] == 1
    assert built.protocol["parcels"]["set_size"] == len(_pin_ids())


def test_lot_area_is_the_state_plane_area_in_square_metres(built: fy.FitYear) -> None:
    got = _parcels_of(built)
    assert got["SYN-11011"]["lot_area_m2"] == pytest.approx(5000 * FT2, rel=1e-9)
    assert got[TWO_ROWS]["lot_area_m2"] == pytest.approx(10000 * FT2, rel=1e-9)


def test_the_point_is_the_centroid_in_lon_lat(built: fy.FitYear) -> None:
    got = _parcels_of(built)
    lon, lat = parcel_point(11, 11)
    assert got["SYN-11011"]["lon"] == pytest.approx(lon, abs=1e-9)
    assert got["SYN-11011"]["lat"] == pytest.approx(lat, abs=1e-9)
    assert set(_parcels_of(built)) <= _pin_ids()
    assert all(r["co_no"] == 11 for r in got.values())


# --- nal-dor rolled back -----------------------------------------------------------


def test_attributes_are_the_pin_set_rolled_back_at_y_minus_1(
    built: fy.FitYear, src: dict[str, Any]
) -> None:
    nal = _nal_of(built)
    have = {p for co, _, p in parcels() if co == 11 and (co, p) not in NO_NAL}
    assert set(nal) == (have & _pin_ids())  # absent ids get no row (NOT FOUND)
    names = pq.read_schema(src["data"] / "nal-dor" / "co_no=11" / "part.parquet").names
    path = layer_dir("nal-dor", built.data) / "co_no=11" / "part.parquet"
    assert pq.read_schema(path).names == names
    kept = nal["SYN-11006"]
    assert (kept["act_yr_blt"], kept["dor_uc"]) == (2014, "001")
    raw = pq.read_table(src["data"] / "nal-dor" / "co_no=11" / "part.parquet")
    old = {r["parcel_id"]: r for r in raw.to_pylist()}
    assert kept["jv"] == old["SYN-11006"]["jv"] and kept["jv"] != kept["lnd_val"]
    for pid, code in (("SYN-11003", "010"), ("SYN-11004", "000"),
                      ("SYN-11008", None)):  # fmt: skip
        r = nal[pid]
        assert r["act_yr_blt"] is None and r["eff_yr_blt"] is None
        assert r["dor_uc"] == code
        assert r["jv"] == r["lnd_val"]
        assert (r["tot_lvg_area"], r["no_res_unts"], r["no_buldng"]) == (0, 0, 0)
        assert r["homestead"] is False  # rolled back with the building (LOW 4)
    assert nal["SYN-11006"]["homestead"] == old["SYN-11006"]["homestead"]
    assert "homestead" in fy.HOMESTEAD_NOTE and "estimate" in fy.HOMESTEAD_NOTE


def test_the_rolled_back_share_and_absent_ids_are_reported(built: fy.FitYear) -> None:
    p = built.protocol["parcels"]
    assert p["rolled_back"] == 3
    assert p["absent_from_current"] == 2  # SYN-11005 (no NAL row) and EXTRA
    assert p["matched"] == len(_pin_ids()) - 2
    assert p["rolled_back_pct"] == pytest.approx(100 * 3 / p["matched"], abs=0.01)
    assert p["no_vacant_code"] == 1  # SYN-11008, agricultural


# --- the derived folder, lock and store ------------------------------------------


def test_the_derived_lock_verifies_and_names_the_store(
    built: fy.FitYear, src: dict[str, Any]
) -> None:
    assert verify_lock(built.lock, built.data) == []
    body = built.lock.read_bytes()
    assert built.lock_sha == hashlib.sha256(body).hexdigest()
    assert pinned(built.data).lock_sha == built.lock_sha
    assert store_lock_sha(built.data) == built.lock_sha
    old = read_lock(src["lock"]).entries
    new = read_lock(built.lock).entries
    assert new[: len(old)] == old  # append only
    added = {r.source: r for r in new[len(old) :]}
    assert set(added) == {"parcels-fgio", "nal-dor"}
    assert str(added["parcels-fgio"].url) == URL
    assert added["parcels-fgio"].last_edit_date == dt.date(2015, 3, 18)
    assert {r.county_fips for r in added.values()} == {"12001"}


def test_other_layers_are_hard_linked_not_copied(
    built: fy.FitYear, src: dict[str, Any]
) -> None:
    a = src["data"] / "places-census" / "places-census.parquet"
    b = layer_dir("places-census", built.data) / "places-census.parquet"
    assert a.stat().st_ino == b.stat().st_ino


def test_the_build_is_deterministic_and_cached_by_its_lock_sha(
    built: fy.FitYear, src: dict[str, Any], tmp_path: Path
) -> None:
    again = fy.build(Y, src["data"], src["lock"], src["root"] / "fy-2016")
    assert again.cached and again.lock_sha == built.lock_sha
    other = fy.build(Y, src["data"], src["lock"], tmp_path / "elsewhere")
    assert not other.cached and other.lock_sha == built.lock_sha


def test_the_source_folder_and_lock_are_never_written(
    built: fy.FitYear, src: dict[str, Any]
) -> None:
    assert src["lock"].read_bytes() == src["lock_bytes"]
    assert _digest(src["data"] / "nal-dor") == src["nal"]
    assert built.data.resolve() != src["data"].resolve()
    meta = json.loads((built.data.parent / "fit-year.json").read_text("utf-8"))
    assert meta["lock_sha"] == built.lock_sha


# --- runs and the stacked fit -------------------------------------------------------


def test_run_pair_runs_base_and_plus_on_the_fit_year_store(
    built: fy.FitYear, class_baseline_module: Path, tmp_path: Path
) -> None:
    got = fy.run_pair(built, SCENARIOS, tmp_path / "runs")
    assert got.pair.scale == pytest.approx(1.1)
    assert got.pair.base.size == got.pair.plus.size > 0
    for run in (got.base_run, got.plus_run):
        text = (run / "run.json").read_text(encoding="utf-8")
        assert built.lock_sha in text
    # the fit reads the shared today side only, never a scenario's bill side
    rows = got.pair.rows
    assert rows and all((r.scenario, r.side) == ("today", "today") for r in rows)
    assert got.pair.base.n_rows == len(rows)
    whole = fit.capacity_pair(got.base_run, got.plus_run, built.data)
    assert whole.rows is not None and len(whole.rows) > len(rows)
    assert got.pair.base.size < whole.base.size


def _pairs() -> list[fit.CapacityPair]:
    a0, a1 = pair(seed=3, lots=60)
    b0, b1 = pair(seed=5, lots=40)
    return [fit.CapacityPair(a0, a1, 1.1), fit.CapacityPair(b0, b1, 1.1)]


def test_stack_weights_each_year_one_over_y() -> None:
    ps = _pairs()
    s = fy.stack(ps)
    want = np.concatenate([p.base.parcels for p in ps]) / 2
    assert np.array_equal(s.base.parcels, want)
    assert np.array_equal(s.plus.parcels, want)
    assert s.base.n_rows == 2 and (np.diff(s.base.row) >= 0).all()
    # year i's rows are offset by the rows of the years before it (checker LOW 1)
    rows = np.concatenate([ps[0].base.row, ps[1].base.row + ps[0].base.n_rows])
    assert np.array_equal(s.base.row, rows) and np.array_equal(s.plus.row, rows)
    assert set(s.base.row[: ps[0].base.size]) == {0}
    assert set(s.base.row[ps[0].base.size :]) == {1}
    assert s.scale == 1.1
    assert s.base.size == sum(p.base.size for p in ps)


def test_stack_refuses_pairs_of_other_scales() -> None:
    ps = _pairs()
    ps[1] = fit.CapacityPair(ps[1].base, ps[1].plus, 1.2)
    with pytest.raises(ValueError, match="scale"):
        fy.stack(ps)


def test_the_stacked_fit_reproduces_the_mean_annual_target() -> None:
    ps = _pairs()
    t = [target_of(p.base, share) for p, share in zip(ps, (0.05, 0.08), strict=True)]
    mean = (t[0] + t[1]) / 2
    s = fy.stack(ps)
    u = neutral(3)
    p = fit.picked(s.base, u)
    res = fit.fit_alpha(p, u.beta, mean, 0.0)
    got = fit.annual_units(p, res.alpha, u.beta, 0.0)
    ok = mean > 0
    assert np.all(np.abs(got[:, ok] - mean[ok]) <= 1e-9 * mean[ok])
    # the same alpha on each year's own atoms gives units whose mean is the target
    each = [fit.annual_units(fit.picked(q.base, u), res.alpha, u.beta, 0.0)
            for q in ps]  # fmt: skip
    assert np.allclose((each[0] + each[1])[:, ok] / 2, mean[ok], rtol=1e-9)


def test_a_layer_without_a_lock_row_takes_its_manifest_url_and_licence(
    src: dict[str, Any], tmp_path: Path
) -> None:
    """Adopted legacy layers have no data.lock row (the V20 scratch nal-dor): the
    derived row then names the manifest's source URL and licence, date NOT FOUND."""
    lock = read_lock(src["lock"])
    kept = [r for r in lock.entries if r.source not in ("nal-dor", "parcels-fgio")]
    path = tmp_path / "data.lock"
    write_lock(path, DataLock(schema_version=1, entries=kept))
    b = fy.build(Y, src["data"], path, tmp_path / "fy")
    assert verify_lock(b.lock, b.data) == []
    added = {r.source: r for r in read_lock(b.lock).entries[len(kept) :]}
    states = {s.id: s.manifest for s in scan()}
    nal = states["nal-dor"]
    assert nal is not None
    assert str(added["nal-dor"].url) == str(nal.source_url)
    assert added["nal-dor"].licence_text == nal.license
    assert added["nal-dor"].last_edit_date == "NOT FOUND"
    assert str(added["parcels-fgio"].url) == URL


def test_the_cache_key_names_the_source_lock_sha(
    src: dict[str, Any], tmp_path: Path
) -> None:
    """Checker LOW 2: another source data.lock is another key, so no reuse."""
    from b2p.datalock import current_lock_sha

    out = tmp_path / "fy"
    first = fy.build(Y, src["data"], src["lock"], out)
    meta = json.loads((out / "fit-year.json").read_text(encoding="utf-8"))
    assert meta["key_fields"]["source_lock_sha"] == current_lock_sha(src["lock"])
    lock = read_lock(src["lock"])
    extra = lock.entries[0].model_copy(update={"fetched_at": WHEN + dt.timedelta(1)})
    other = tmp_path / "other.lock"
    write_lock(other, DataLock(schema_version=1, entries=[*lock.entries, extra]))
    again = fy.build(Y, src["data"], other, out)
    assert not again.cached and again.lock_sha != first.lock_sha
