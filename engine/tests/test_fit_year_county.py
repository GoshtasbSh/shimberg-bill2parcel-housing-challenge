"""These tests check that the fit chain takes any county (Step 2 session A, team lead
2026-11-28): b2p.fit_year builds the fit-year folder of synthetic county 12 (FIPS
12003) beside an unchanged Alachua partition, the Alachua cache key and protocol keep
their old fields, b2p.vintage reads one county's catalogue, and b2p fit write-fitted
takes --county (Alachua only off the statewide server, A3). All data is synthetic.
"""

import argparse
import datetime as dt
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from b2p import cli, vintage
from b2p import fit_write as fw
from b2p import fit_year as fy
from b2p.datalock import DataLock, current_rows, layer_dir, read_lock, write_lock
from b2p.vintage import PARCELS, Catalogue, VintageInput, lock_rows, with_catalogue
from synth_store import NO_NAL, build_sample, nal_columns, parcel_point, parcels
from test_fit_year import WHEN, Y, _box, _digest, _licence, _row

CO, FIPS = 12, "12003"
# parcel_id -> (act_yr_blt, dor_uc) of county 12's NAL; every other row 1990, "001"
EDITS = {"SYN-12001": (2015, "011"), "SYN-12002": (2016, "004"),
         "SYN-12004": (2014, "001")}  # fmt: skip


def _write_nal(data: Path, co: int) -> None:
    ids = [p for c, _, p in parcels() if c == co and (c, p) not in NO_NAL]
    cols = nal_columns(co, ids)
    cols["act_yr_blt"] = pa.array([EDITS.get(i, (1990, "001"))[0] for i in ids],
                                  pa.int64())  # fmt: skip
    cols["dor_uc"] = pa.array([EDITS.get(i, (1990, "001"))[1] for i in ids])
    pq.write_table(pa.table(cols), data / "nal-dor" / f"co_no={co}" / "part.parquet")


def _write_pins(data: Path, co: int) -> int:
    rows: list[tuple[str | None, Any]] = []
    for c, i, pid in parcels():
        if c == co:
            rows.append((pid, _box(*parcel_point(c, i))))
    table = pa.table({
        "co_no": pa.array([co] * len(rows), pa.int16()),
        "vintage": ["2015F"] * len(rows),
        "fid": list(range(len(rows))),
        "parcel_id": [r[0] for r in rows],
        "geometry": pa.array([shapely.to_wkb(r[1]) for r in rows], pa.binary()),
    })  # fmt: skip
    item = VintageInput(
        input_id="parcels-mapdata-dor-2015f", layer=PARCELS, kind="mapdata-pin",
        vintage="2015F", roll_year=2015, file="pin",
        url=f"https://floridarevenue.com/syn/2015F/county{co}_pin.zip", bytes=10,
        sha256="d" * 64, asof=dt.date(2015, 3, 18), asof_evidence="synthetic",
        rows=len(rows), distinct_ids=len(rows), details={"crs": "EPSG:2238"},
    )  # fmt: skip
    path = data / PARCELS / f"co_no={co}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    cat = Catalogue(inputs=[item], skipped=[])
    pq.write_table(table.cast(with_catalogue(table.schema, cat)), path)
    return len(rows)


def _lock(data: Path, path: Path) -> None:
    rows = [_row(layer, data / layer / f"co_no={co}", fips)
            for layer in ("nal-dor", "parcels-fgio")
            for co, fips in ((11, "12001"), (12, "12003"))]  # fmt: skip
    rows.append(_row(PARCELS, data / PARCELS / f"co_no={CO}", FIPS))
    extra = lock_rows(data / PARCELS, PARCELS, _licence(PARCELS))
    rows += [r.model_copy(update={"fetched_at": WHEN}) for r in extra]
    write_lock(path, DataLock(schema_version=1, entries=rows))


@pytest.fixture(scope="module")
def src(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("fit-year-county")
    data = build_sample(root / "data")
    _write_nal(data, CO)
    n_pins = _write_pins(data, CO)
    lock = root / "data.lock"
    _lock(data, lock)
    return {"data": data, "lock": lock, "root": root, "pins": n_pins,
            "alachua_nal": _digest(data / "nal-dor" / "co_no=11")}  # fmt: skip


@pytest.fixture(scope="module")
def built(src: dict[str, Any]) -> fy.FitYear:
    return fy.build(Y, src["data"], src["lock"], src["root"] / "fy-12", co_no=CO)


def test_the_county_number_maps_to_its_fips() -> None:
    assert fy.county_fips(11) == "12001"
    assert fy.county_fips(12) == "12003"
    assert fy.county_fips(23) == "12086"  # Miami-Dade: DOR 23, FIPS 086
    with pytest.raises(ValueError, match="not in the state pack"):
        fy.county_fips(99)


def test_a_fit_year_folder_is_built_for_county_12(
    src: dict[str, Any], built: fy.FitYear
) -> None:
    assert built.co_no == CO and not built.cached
    assert built.protocol["co_no"] == CO
    p = built.protocol["parcels"]
    assert p["pin_rows"] == src["pins"] and p["parcel_rows"] == src["pins"]
    nal = pq.read_table(
        layer_dir("nal-dor", built.data) / f"co_no={CO}" / "part.parquet"
    ).to_pylist()
    by = {r["parcel_id"]: r for r in nal}
    # built in y-1 and y: rolled back to the group's vacant code; before: kept
    assert by["SYN-12001"]["dor_uc"] == "010"
    assert by["SYN-12002"]["dor_uc"] == "000"
    assert by["SYN-12004"]["dor_uc"] == "001"
    assert p["rolled_back"] == 2


def test_the_alachua_partition_is_left_as_it_was(
    src: dict[str, Any], built: fy.FitYear
) -> None:
    folder = layer_dir("nal-dor", built.data) / "co_no=11"
    assert _digest(folder) == src["alachua_nal"]


def test_the_derived_lock_rows_are_county_12s(built: fy.FitYear) -> None:
    rows = current_rows(read_lock(built.lock))
    for layer in ("parcels-fgio", "nal-dor"):
        assert (layer, FIPS) in rows
        assert rows[(layer, FIPS)].rows > 0


def test_only_another_county_adds_co_no_to_the_cache_key(src: dict[str, Any]) -> None:
    layers = fy._layers(src["data"])
    alachua = fy._key_fields(Y, src["lock"], layers)
    other = fy._key_fields(Y, src["lock"], layers, CO)
    assert "co_no" not in alachua  # Alachua keys stay byte-identical
    assert other == alachua | {"co_no": CO}
    assert fy._key(alachua) != fy._key(other)


def test_a_rebuild_reuses_the_county_12_folder(
    src: dict[str, Any], built: fy.FitYear
) -> None:
    again = fy.build(Y, src["data"], src["lock"], src["root"] / "fy-12", co_no=CO)
    assert again.cached and again.co_no == CO and again.lock_sha == built.lock_sha


def test_the_catalogue_is_read_per_county(src: dict[str, Any]) -> None:
    from b2p.datalock import pinned

    data = src["data"]
    got = vintage.read_catalogues(data, pinned(data), (PARCELS,), co_no=CO)
    assert got[PARCELS].inputs[0].url.endswith("county12_pin.zip")
    assert PARCELS not in vintage.read_catalogues(data, pinned(data), (PARCELS,))


def test_fit_labels_name_the_county() -> None:
    assert fw.county_of("12001") == (11, "Alachua")
    assert fw.county_of("12003") == (12, "Baker")
    assert fw.fit_label(fw.YEARS) == "real Alachua fit, fit years 2016-2019 (V20-fit)"
    label = fw.fit_label((2016, 2017), "12003")
    assert label == "real Baker fit, fit years 2016-2017 (V20-fit)"
    from b2p.rolling import fit_years_of

    assert fit_years_of(type("F", (), {"labels": [label]})()) == (2016, 2017)
    with pytest.raises(ValueError, match="not in the state pack"):
        fw.county_of("13001")


def test_write_fitted_takes_one_county_alachua_only_off_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert cli._fit_county("11") == "12001"
    with pytest.raises(argparse.ArgumentTypeError, match="Alachua only"):
        cli._fit_county("12")
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert cli._fit_county("12") == "12003"
    with pytest.raises(argparse.ArgumentTypeError, match="one county"):
        cli._fit_county("11,12")
    args = cli.build_parser().parse_args(
        ["fit", "write-fitted", "--pairs", "p.json", "--county", "23"]
    )
    assert args.county == "12086"
