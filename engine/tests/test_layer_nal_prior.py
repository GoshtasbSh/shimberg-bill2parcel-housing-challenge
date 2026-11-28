# These tests check the nal-prior-dor layer: the prior-year NAL roll 2023F read from a
# statewide staging zip for its Alachua rows only, no owner or address column read,
# the zip deleted after reading, one data.lock row with the raw zip sha256, and a listed
# size other than the approved one refused. Session V15 made them; a fake DOR portal on
# 127.0.0.1 serves a synthetic zip, and every number is a fixture.
import datetime as dt
import hashlib
import io
import shutil
import zipfile
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import yaml
from b2p.datalock import (
    LockRow,
    append_rows,
    current_rows,
    layer_dir,
    lock_path,
    read_lock,
    verify_lock,
)
from b2p.download import DownloadError
from b2p.manifests import classify_licence
from b2p.registry import fetch_function, fetch_layer
from b2p.vintage import PRIOR_NAL, read_catalogue_file
from synth import REAL_LAYERS, local_server
from synth_nal import Portal
from synth_vintage import portal

ID = PRIOR_NAL
# DOR moved the staging folder from ~NAL-Temp (404 on 2026-11-28) to ~NAL-Temp2.
STAGING = "/property/dataportal/Documents/PTO Data Portal/~Public Records/~NAL-Temp2"
HEAD = (
    "CO_NO,PARCEL_ID,ASMNT_YR,DOR_UC,JV,LND_VAL,LND_SQFOOT,TOT_LVG_AREA,ACT_YR_BLT,"
    "EFF_YR_BLT,NO_RES_UNTS,NO_BULDNG,TAX_AUTH_CD,JV_HMSTD,EXEMPTIONS,OWN_NAME,"
    "OWN_ADDR1,PHY_ADDR1"
)
ALACHUA = [
    '11,"00001-000-000",2023,"001",200000,50000,10000,1500,1990,1990,1,1,"0100",'
    '200000,"01;25000;05;500","SYN OWNER A","SYN ST","1 SYN RD"',
    '11,"00002-000-000",2023,"000",60000,60000,10000,,,,0,,"0100",,"20;1;05;500",'
    '"SYN OWNER B","SYN ST","2 SYN RD"',
]
BAKER = ['12,"99999-000-000",2023,"001",1,1,1,1,1,1,1,1,"0100",,"","X","Y","Z"']


def zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in (("11Alachua", ALACHUA), ("12Baker", BAKER)):
            info = zipfile.ZipInfo(
                f"2023F\\NAL_2023_{name}_F.csv", (2026, 10, 29, 9, 50, 0)
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, "\n".join([HEAD, *rows]) + "\n")
    return buf.getvalue()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    shutil.copytree(REAL_LAYERS / ID, layers / ID)
    body = zip_bytes()
    script = layers / ID / "fetch.py"  # the synthetic zip's size stands in for the real
    text = script.read_text("utf-8").replace("872_657_414}", f"{len(body)}}}")
    script.write_text(text, "utf-8")
    entry = {"id": ID, "name": "x", "consumer_steps": []}
    (layers / "index.yaml").write_text(yaml.safe_dump({"layers": [entry]}), "utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    return data


def test_the_licence_is_the_reviewed_nal_dor_text() -> None:
    def licence(layer: str) -> str:
        text = (REAL_LAYERS / layer / "manifest.yaml").read_text("utf-8")
        return str(yaml.safe_load(text)["license"])

    assert licence(ID) == licence("nal-dor")
    assert classify_licence(licence(ID)) == "public-record"


def test_the_approved_size_and_cap_are_this_one_file_only() -> None:
    text = (REAL_LAYERS / ID / "fetch.py").read_text("utf-8")
    assert 'VINTAGES = ("2023F",)' in text
    # Team lead OK 2026-11-28: the DOR re-post of 2026-11-14 replaces the 11-09 file.
    assert 'LISTED_BYTES = {"2023F": 872_657_414}' in text
    assert "CAP = 900_000_000" in text
    # Step 2 A (team lead 2026-11-28): other counties and vintages only through the
    # shared gate b2p.fetch_scope, never a direct read of the variable here
    assert 'environ.get("B2P_STATEWIDE")' not in text
    assert "fetch_counties(LAYER, counties)" in text


def test_alachua_rows_only_one_lock_row_and_the_zip_is_deleted(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = zip_bytes()
    routes = portal(STAGING, {"NAL/2023F.zip": body, "NAL/2022F.zip": b"never served"})
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
    rows = {r.source: r for r in read_lock(lock_path()).entries}
    assert sorted(rows) == [ID, f"{ID}-2023f"]
    row = rows[f"{ID}-2023f"]
    assert row.sha256 == hashlib.sha256(body).hexdigest()
    assert row.last_edit_date == dt.date(2026, 10, 29)  # the member date
    assert (row.rows, row.distinct_ids, row.county_fips) == (2, 2, "12001")
    assert row.licence_class == "public-record"
    assert str(row.url).endswith("~NAL-Temp2/NAL/2023F.zip")
    part = layer_dir(ID, env) / "co_no=11" / "part.parquet"
    table = pq.read_table(part)
    assert not [c for c in table.column_names if "own" in c or "addr" in c]
    got = {r["parcel_id"]: r for r in table.to_pylist()}
    assert sorted(got) == ["00001-000-000", "00002-000-000"]
    assert got["00001-000-000"]["homestead"] is True
    assert got["00002-000-000"]["homestead"] is False
    assert got["00002-000-000"]["no_buldng"] is None
    cat = read_catalogue_file(part)
    assert cat is not None and cat.inputs[0].kind == "nal-roll"
    assert verify_lock(lock_path(), env) == []
    assert not list(env.rglob("*.zip")) and not list(env.rglob("*.csv"))


def test_a_listed_size_other_than_the_approved_one_is_refused(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = portal(
        STAGING, {"NAL/2023F.zip": zip_bytes()}, {"NAL/2023F.zip": 872_655_425}
    )
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        with pytest.raises(DownloadError, match="approved"):
            fetch_layer(ID, [11])
    assert not lock_path().exists() or ID not in lock_path().read_text()


OLD_SHA = "8b2501ee1498cd693acf466a2ad0959857dcfd3d749ce71d7f465d3a0b0e9bba"


def _locked(sha: str) -> None:
    row = LockRow(
        source=f"{ID}-2023f", county_fips="12001",
        url="https://floridarevenue.com/x/2023F.zip",
        last_edit_date=dt.date(2026, 10, 29), rows=1, distinct_ids=1, sha256=sha,
        licence_text="public record (Florida Department of Revenue property tax roll "
        "data portal)", licence_class="public-record",
        fetched_at=dt.datetime(2026, 11, 9, tzinfo=dt.UTC),
    )  # fmt: skip
    append_rows(lock_path(), [row])


def test_the_superseded_2026_11_09_file_is_replaced_once_by_the_re_post(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _locked(OLD_SHA)
    body = zip_bytes()
    with local_server(portal(STAGING, {"NAL/2023F.zip": body}), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
    rows = current_rows(read_lock(lock_path()))
    assert rows[(f"{ID}-2023f", "12001")].sha256 == hashlib.sha256(body).hexdigest()


def test_a_locked_sha_that_is_not_the_superseded_one_still_refuses_new_bytes(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _locked("0" * 64)
    with local_server(portal(STAGING, {"NAL/2023F.zip": zip_bytes()}), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        with pytest.raises(DownloadError):
            fetch_layer(ID, [11])


def test_only_alachua_is_fetched(env: Path) -> None:
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_layer(ID, [11, 12])


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_two_counties_read_from_one_zip_get_their_own_partitions(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    routes = portal(STAGING, {"NAL/2023F.zip": zip_bytes()})
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    a = pq.read_table(layer_dir(ID, env) / "co_no=11" / "part.parquet").to_pylist()
    b = pq.read_table(layer_dir(ID, env) / "co_no=12" / "part.parquet").to_pylist()
    assert sorted(r["parcel_id"] for r in a) == ["00001-000-000", "00002-000-000"]
    assert [(r["parcel_id"], r["co_no"]) for r in b] == [("99999-000-000", 12)]
    rows = [r for r in read_lock(lock_path()).entries if r.source == f"{ID}-2023f"]
    assert {r.county_fips for r in rows} == {"12001", "12003"}
    assert verify_lock(lock_path(), env) == []


def test_member_names_match_by_county_number() -> None:
    g = fetch_function(ID, REAL_LAYERS).__globals__
    pat = g["member_pattern"]
    assert pat("2023F").fullmatch("2023F\\NAL_2023_11Alachua_F.csv")
    assert pat("2023F", 23).fullmatch("NAL_2023_23Miami-Dade_F.csv")
    assert pat("2023F", 65).fullmatch("2023F/NAL_2023_65St. Johns_F.csv")
    assert not pat("2023F", 12).fullmatch("NAL_2023_11Alachua_F.csv")


def test_more_vintages_only_on_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    g = fetch_function(ID, REAL_LAYERS).__globals__
    monkeypatch.setenv("B2P_NAL_PRIOR_VINTAGES", "2019F,2020F")
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with pytest.raises(ValueError, match="statewide server"):
        g["vintages"]()
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert g["vintages"]() == ("2019F", "2020F", "2023F")
    monkeypatch.setenv("B2P_NAL_PRIOR_VINTAGES", "2019S")
    with pytest.raises(ValueError, match="final rolls"):
        g["vintages"]()
