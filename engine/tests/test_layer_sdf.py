# These tests check the sdf-dor layer, sale rows from the DOR sales data file (SDF).
# Session V14a made them; a fake DOR portal on 127.0.0.1 serves synthetic SDF zips,
# and a failing portal must leave data.lock without a row (fail closed).
import io
import json
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p.datalock import read_lock
from b2p.manifests import classify_licence, load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers, local_server
from synth_nal import Portal, listing_entry

SDF = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files/SDF"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/{}"
HEADER = (
    "CO_NO,PARCEL_ID,ASMNT_YR,ATV_STRT,GRP_NO,DOR_UC,NBRHD_CD,MKT_AR,CENSUS_BK,"
    "SALE_ID_CD,SAL_CHNG_CD,VI_CD,OR_BOOK,OR_PAGE,CLERK_NO,QUAL_CD,SALE_YR,SALE_MO,"
    "SALE_PRC,MULTI_PAR_SAL,RS_ID,MP_ID,STATE_PAR_ID"
)


def sdf_zip(co_no: int, rows: int = 4) -> bytes:
    lines = [HEADER]
    for i in range(rows):
        lines.append(
            f"{co_no},0{i}123,2026,,,001,,,,{i:04d},,I,1234,56,999,01,2025,0{i + 1},"
            f"{250000 + i},,,,X"
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"SDF{co_no}F202601.csv", "\n".join(lines) + "\n")
    return buf.getvalue()


def routes_for(files: dict[str, bytes]) -> dict[str, bytes]:
    routes: dict[str, bytes] = {}
    folders: dict[str, list[dict[str, object]]] = {}
    for rel, body in files.items():
        folder, name = rel.split("/", 1)
        url = f"{SDF}/{folder}/{name}"
        folders.setdefault(folder, []).append(
            listing_entry(name, url, len(body), "2026-10-16T18:25:14Z")
        )
        routes[url] = body
    top = [listing_entry(f, f"{SDF}/{f}") for f in folders]
    routes[API.format(SDF, "Folders")] = json.dumps({"value": top}).encode()
    for f, entries in folders.items():
        routes[API.format(f"{SDF}/{f}", "Files")] = json.dumps(
            {"value": entries}
        ).encode()
    return routes


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.setenv("B2P_DATA_LOCK", str(tmp_path / "data.lock"))
    return folder


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    routes = routes_for({"2026F/Alachua 11 Final SDF 2026.zip": sdf_zip(11)})
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_SDF_BASE_URL", base)
        yield routes


def test_sdf_fetch_reads_sales_and_keeps_text_codes(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function("sdf-dor", REAL_LAYERS)(out, [11])
    table = pq.read_table(out / "co_no=11" / "part.parquet")
    assert snap.rows == 4 and table.num_rows == 4
    assert table.column("qual_cd").to_pylist() == ["01"] * 4
    assert table.column("dor_uc").to_pylist() == ["001"] * 4
    assert table.column("sale_prc").to_pylist()[0] == 250000
    assert "or_book" not in table.column_names
    assert not list((data / "tmp").glob("*.zip"))  # the raw zip is deleted


def test_sdf_fetch_failure_writes_no_lock_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    with local_server({}, Portal) as base:  # every request answers 404
        monkeypatch.setenv("B2P_SDF_BASE_URL", base)
        with pytest.raises(Exception):  # noqa: B017 - any fetch failure
            fetch_layer("sdf-dor", [11], layers)
    lock = tmp_path / "data.lock"
    assert not lock.exists() or not any(
        r.source == "sdf-dor" for r in read_lock(lock).entries
    )


def test_sdf_licence_is_the_nal_reviewed_public_record_class() -> None:
    sdf = load_layer(REAL_LAYERS / "sdf-dor" / "manifest.yaml").license
    nal = load_layer(REAL_LAYERS / "nal-dor" / "manifest.yaml").license
    assert classify_licence(sdf) == classify_licence(nal) == "public-record"
