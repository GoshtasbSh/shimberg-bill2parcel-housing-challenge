# These tests check the parcels-mapdata-dor layer (06-DESIGN D-1.38): one data.lock row
# per Map Data PIN vintage with its own URL, raw sha256 and as-of date from the dbf,
# no owner column kept, a file over the 100 MB approval cap never asked for off the
# statewide server (any size on it, team lead 2026-12-06), and a
# changed vintage (sha mismatch) refused with no lock row. Session V11b made them; a
# fake DOR portal on 127.0.0.1 serves synthetic zips.
import datetime as dt
import hashlib
import shutil
from pathlib import Path
from urllib.parse import unquote

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from b2p.datalock import layer_dir, lock_path, read_lock, verify_lock
from b2p.manifests import classify_licence
from b2p.registry import fetch_layer
from b2p.vintage import read_catalogue_file
from synth import REAL_LAYERS, local_server
from synth_nal import Portal
from synth_vintage import MAPDATA, pin_zip, portal

ID = "parcels-mapdata-dor"
BIG = 678_994_212  # listed only; never served


LOG: list[str] = []  # every path the fake portal was asked for


class Logged(Portal):
    def do_GET(self) -> None:
        LOG.append(unquote(self.path))
        super().do_GET()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    shutil.copytree(REAL_LAYERS / ID, layers / ID)
    entry = {"id": ID, "name": "x", "consumer_steps": []}
    (layers / "index.yaml").write_text(yaml.safe_dump({"layers": [entry]}), "utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2014F,2018F,2019F,2020F,2024F")
    return data


def files(tmp: Path, ids19: list[str] | None = None) -> dict[str, bytes]:
    return {
        "2014F/Alachua_pin.zip": b"never served",
        "2018F/Alachua_pin.zip": pin_zip(
            tmp / "a18",
            "alachua_pin",
            ["A1", "A2"],
            dt.date(2018, 3, 30),
            (2018, 3, 29, 9, 0, 0),
        ),
        "2019F/alachua_2019pin.zip": pin_zip(
            tmp / "a19", "alachua_2019pin", ids19 or ["B1", "B2", "B2"], None
        ),
        "2019F/baker_2019pin.zip": b"another county",
        "2024F/2024F PIN/alachua_2024pin.zip": pin_zip(
            tmp / "a24",
            "alachua_2024pin",
            ["C1"],
            dt.date(2024, 5, 3),
            (2024, 5, 1, 8, 0, 0),
            z=True,
        ),
    }


def test_the_licence_is_the_reviewed_nal_dor_text() -> None:
    def licence(layer: str) -> str:
        text = (REAL_LAYERS / layer / "manifest.yaml").read_text("utf-8")
        return str(yaml.safe_load(text)["license"])

    assert licence(ID) == licence("nal-dor")
    assert classify_licence(licence(ID)) == "public-record"


def test_one_lock_row_per_vintage_with_its_own_url_sha_and_as_of(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = files(tmp_path / "syn")
    routes = portal(MAPDATA, body, {"2014F/Alachua_pin.zip": BIG})
    with local_server(routes, Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        LOG.clear()
        fetch_layer(ID, [11])
    rows = {r.source: r for r in read_lock(lock_path()).entries}
    assert sorted(rows) == [
        ID,
        f"{ID}-2018f",
        f"{ID}-2019f",
        f"{ID}-2024f",
    ]
    v18, v19, v24 = rows[f"{ID}-2018f"], rows[f"{ID}-2019f"], rows[f"{ID}-2024f"]
    assert v18.last_edit_date == dt.date(2018, 3, 30)  # dbf header date
    assert v19.last_edit_date == dt.date(2019, 4, 4)  # dbf invalid: zip entry date
    assert v24.last_edit_date == dt.date(2024, 5, 3)  # the later of dbf and zip
    assert str(v24.url) == (
        "https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20"
        "Portal/Map%20Data/2024F/2024F%20PIN/alachua_2024pin.zip"
    )
    want = hashlib.sha256(body["2019F/alachua_2019pin.zip"]).hexdigest()
    assert (v19.sha256, v19.rows, v19.distinct_ids) == (want, 3, 2)
    assert {r.licence_class for r in rows.values()} == {"public-record"}
    assert {r.county_fips for r in rows.values()} == {"12001"}
    part = layer_dir(ID, env) / "co_no=11" / "part.parquet"
    table = pq.read_table(part)
    assert table.column_names == ["co_no", "vintage", "fid", "parcel_id", "geometry"]
    assert table.num_rows == 6
    assert pc.unique(table["vintage"]).to_pylist() == ["2018F", "2019F", "2024F"]
    assert shapely.from_wkb(table["geometry"].to_pylist()).tolist()[-1].has_z is False
    cat = read_catalogue_file(part)
    assert cat is not None
    by = {v.vintage: v for v in cat.inputs}
    assert by["2019F"].details["dbf_fields_dropped"] == ["OWNER"]
    assert "EPSG:2238" in str(by["2019F"].details["crs"])
    assert by["2024F"].details["geometry_type"] == "Polygon Z"  # as the file says
    skipped = {s.vintage: s.reason for s in cat.skipped}
    assert "approval cap" in skipped["2014F"]
    assert "NOT FOUND" in skipped["2020F"]
    assert not any("2014F/Alachua" in p or "baker" in p for p in LOG)
    assert verify_lock(lock_path(), env) == []
    assert not list((env / "tmp").rglob("*.zip"))


def test_a_changed_vintage_is_refused_and_writes_no_lock_row(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = portal(MAPDATA, files(tmp_path / "s1"), {"2014F/Alachua_pin.zip": BIG})
    with local_server(routes, Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
        before, old = lock_path().read_bytes(), layer_dir(ID, env)
        changed = portal(
            MAPDATA,
            files(tmp_path / "s2", ids19=["PLANTED"]),
            {"2014F/Alachua_pin.zip": BIG},
        )
        routes.clear()
        routes.update(changed)
        with pytest.raises(Exception, match="sha256"):
            fetch_layer(ID, [11])
    assert lock_path().read_bytes() == before
    assert layer_dir(ID, env) == old
    assert not list((env / "tmp").rglob("*.zip"))


@pytest.mark.parametrize("counties", [None, [12], [11, 12]])
def test_only_alachua_is_fetched_off_the_server(
    env: Path, monkeypatch: pytest.MonkeyPatch, counties: list[int] | None
) -> None:
    # Step 2 A (team lead 2026-11-28): other counties only on the statewide server
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    monkeypatch.setenv("B2P_DOR_PORTAL_URL", "http://127.0.0.1:9")
    with pytest.raises(ValueError, match="Alachua"):
        fetch_layer(ID, counties)
    assert not lock_path().exists()


def test_on_the_server_each_county_gets_its_own_pin_partition(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2018F,2019F")
    body = files(tmp_path / "s2")
    body["2019F/baker_2019pin.zip"] = pin_zip(
        tmp_path / "b19", "baker_2019pin", ["K1"], dt.date(2019, 4, 1),
        (2019, 4, 1, 9, 0, 0),
    )  # fmt: skip
    body["2018F/BAKER_PIN.zip"] = pin_zip(
        tmp_path / "b18", "BAKER_PIN", ["K0"], dt.date(2018, 4, 1),
        (2018, 4, 1, 9, 0, 0),
    )  # fmt: skip
    routes = portal(MAPDATA, body, {"2018F/BAKER_PIN.zip": BIG})
    routes[f"{MAPDATA}/2018F/BAKER_PIN.zip"] = body["2018F/BAKER_PIN.zip"]  # served
    with local_server(routes, Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    folder = layer_dir(ID, env)
    a = pq.read_table(folder / "co_no=11" / "part.parquet").to_pylist()
    b = pq.read_table(folder / "co_no=12" / "part.parquet").to_pylist()
    assert {r["co_no"] for r in a} == {11} and {r["co_no"] for r in b} == {12}
    assert sorted(r["parcel_id"] for r in b) == ["K0", "K1"]
    cat = read_catalogue_file(folder / "co_no=12" / "part.parquet")
    assert cat is not None
    # Baker's 2018F zip is listed over 100 MB: on the statewide server a file of any
    # size is approved (team lead 2026-12-06), so it is fetched, not skipped
    assert not [s for s in cat.skipped if s.vintage == "2018F"]
    rows = read_lock(lock_path()).entries
    by = {(r.source, r.county_fips) for r in rows}
    assert (f"{ID}-2019f", "12003") in by and (f"{ID}-2018f", "12003") in by
    assert verify_lock(lock_path(), env) == []


def test_pin_zip_names_match_any_spelling_of_the_county() -> None:
    from b2p.registry import fetch_function

    is_pin = fetch_function(ID, REAL_LAYERS).__globals__["is_pin"]
    assert is_pin("alachua_2019pin.zip") and not is_pin("baker_2019pin.zip")
    assert is_pin("Baker_pin.zip", 12) and is_pin("BAKER_2024PIN.shp.zip", 12)
    assert is_pin("st_johns_pin.zip", 65) and is_pin("StJohns_2020pin.zip", 65)
    assert is_pin("miami-dade_pin.zip", 23) and is_pin("dade_pin.zip", 23)
    assert not is_pin("alachua_pin.zip", 12)


def test_verify_reports_a_vintage_row_that_differs_from_the_catalogue(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.datalock import append_rows

    routes = portal(MAPDATA, files(tmp_path / "syn"), {"2014F/Alachua_pin.zip": BIG})
    with local_server(routes, Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
    row = next(r for r in read_lock(lock_path()).entries if r.source == f"{ID}-2019f")
    append_rows(lock_path(), [row.model_copy(update={"sha256": "b" * 64})])
    problems = verify_lock(lock_path(), env)
    assert any(f"{ID}-2019f 12001: data.lock sha256" in p for p in problems)


# 2026-12-20: on the statewide server one county file of an unexpected layout (a zip
# with no .shp) stopped the whole layer after hours; outside Alachua it is set aside
# with its reason, and Alachua stays strict.
def test_on_the_server_a_bad_county_file_is_set_aside_not_the_layer(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    import io
    import zipfile

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2018F,2019F")
    body = files(tmp_path / "s3")
    no_shp = io.BytesIO()
    with zipfile.ZipFile(no_shp, "w") as z:
        z.writestr("baker_2019pin.txt", "no shapefile here")
    body["2019F/baker_2019pin.zip"] = no_shp.getvalue()
    body["2018F/BAKER_PIN.zip"] = pin_zip(
        tmp_path / "b18", "BAKER_PIN", ["K0"], dt.date(2018, 4, 1),
        (2018, 4, 1, 9, 0, 0),
    )  # fmt: skip
    with local_server(portal(MAPDATA, body, {}), Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    folder = layer_dir(ID, env)
    b = pq.read_table(folder / "co_no=12" / "part.parquet").to_pylist()
    assert sorted(r["parcel_id"] for r in b) == ["K0"]
    cat = read_catalogue_file(folder / "co_no=12" / "part.parquet")
    assert cat is not None
    (skip,) = [s for s in cat.skipped if s.vintage == "2019F"]
    assert skip.reason.startswith("NOT FOUND: baker_2019pin.zip refused:")
    assert "holds 0 .shp files" in skip.reason
    assert "Baker 2019F: baker_2019pin.zip refused" in capsys.readouterr().err


def test_a_bad_alachua_file_still_stops_the_fetch(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import zipfile

    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2019F")
    body = files(tmp_path / "s4")
    no_shp = io.BytesIO()
    with zipfile.ZipFile(no_shp, "w") as z:
        z.writestr("alachua_2019pin.txt", "no shapefile here")
    body["2019F/alachua_2019pin.zip"] = no_shp.getvalue()
    with local_server(portal(MAPDATA, body, {}), Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        with pytest.raises(Exception, match="holds 0 .shp files"):
            fetch_layer(ID, [11])


def test_on_the_server_an_unreadable_county_zip_is_set_aside(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2018F,2019F")
    body = files(tmp_path / "s5")
    body["2019F/baker_2019pin.zip"] = b"<html>not a zip</html>"
    body["2018F/BAKER_PIN.zip"] = pin_zip(
        tmp_path / "b18", "BAKER_PIN", ["K0"], dt.date(2018, 4, 1),
        (2018, 4, 1, 9, 0, 0),
    )  # fmt: skip
    with local_server(portal(MAPDATA, body, {}), Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    cat = read_catalogue_file(layer_dir(ID, env) / "co_no=12" / "part.parquet")
    assert cat is not None
    assert [s.vintage for s in cat.skipped if "refused" in s.reason] == ["2019F"]


def test_a_file_writing_parcelid_is_read_as_the_parcel_id(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Hillsborough 2018F writes PARCELID (dbf headers read 2026-12-20)
    import zipfile

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setenv("B2P_MAPDATA_VINTAGES", "2018F,2019F")
    body = files(tmp_path / "s6")
    raw = pin_zip(tmp_path / "b18", "BAKER_PIN", ["K0", "K1"], dt.date(2018, 4, 1),
                  (2018, 4, 1, 9, 0, 0))  # fmt: skip
    src, out = tmp_path / "in.zip", tmp_path / "out.zip"
    src.write_bytes(raw)
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename.lower().endswith(".dbf"):
                data = data.replace(b"PARCELNO\x00\x00\x00", b"PARCELID\x00\x00\x00")
            zout.writestr(item, data)
    body["2018F/BAKER_PIN.zip"] = out.read_bytes()
    with local_server(portal(MAPDATA, body, {}), Logged) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    part = layer_dir(ID, env) / "co_no=12" / "part.parquet"
    rows = pq.read_table(part).to_pylist()
    assert sorted(r["parcel_id"] for r in rows) == ["K0", "K1"]
    cat = read_catalogue_file(part)
    assert cat is not None
    (v18,) = [v for v in cat.inputs if v.vintage == "2018F"]
    assert v18.details["id_field"] == "PARCELID"
    assert "OWNER" in v18.details["dbf_fields_dropped"]
    alachua = read_catalogue_file(layer_dir(ID, env) / "co_no=11" / "part.parquet")
    assert alachua is not None
    assert all("id_field" not in v.details for v in alachua.inputs)


def test_a_shape_geos_cannot_read_is_kept_as_written() -> None:
    # 2026-12-20: a statewide county file held a polygon whose ring is not closed
    # (GEOS IllegalArgumentException), which stopped the whole layer
    import importlib.util
    import struct

    import pyarrow as pa

    spec = importlib.util.spec_from_file_location(
        "mapdata_fetch", REAL_LAYERS / ID / "fetch.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    good = shapely.to_wkb(shapely.Polygon([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 0, 1)]))
    bad = struct.pack("<BII", 1, 3, 1) + struct.pack("<I", 4)
    bad += struct.pack("<8d", 0, 0, 1, 0, 1, 1, 0, 1)  # four points, not closed
    with pytest.raises(shapely.errors.GEOSException, match="closed linestring"):
        shapely.from_wkb([bad])
    out = mod._flat(pa.chunked_array([pa.array([good, bad, None], pa.binary())]))
    got = out.to_pylist()
    assert not shapely.from_wkb(got[0]).has_z  # read shapes are still made 2D
    assert got[1] == bad and got[2] is None
