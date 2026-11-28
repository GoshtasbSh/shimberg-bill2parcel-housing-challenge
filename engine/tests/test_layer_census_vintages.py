# These tests check the census-vintages layer: the ACS 5-year Alachua lines ending
# t-2 (Range requests) and the BPS 11-month county files of t-1 (round 2) for origins
# 2020 to 2025, each a catalogue entry with its own data.lock row. Session V15 made
# them; the files are synthetic, served from 127.0.0.1, and every number is a fixture.
import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from b2p.datalock import lock_path, read_lock, verify_lock
from b2p.registry import fetch_function, fetch_layer
from b2p.vintage import CENSUS, read_catalogue_file
from synth import REAL_LAYERS, copy_real_layers, layer_path
from test_layer_construction_cost import FL, HEAD1, HEAD2, SYN_NUMBERS, row
from test_layer_rents_acs import dat

DATED = "Tue, 22 Nov 2022 10:00:00 GMT"
ALACHUA = "7,7,2100000,1,2,300000,0,0,0,2,40,4000000,9,9,9,9,9,9,9,9,9,9,9,9"
B31 = {"12001": ([1001, 701, 801, 901, 1101, 1201, 1301], [11, 21, 31, 41, 51, 61, 71])}
B11 = {"12001": ([1001, -666666666, *range(990, 981, -1)], [11, -222222222, *[5] * 9])}


def bps(year: int, survey: str = "11") -> bytes:
    """A synthetic year-to-date county file: survey date <year><month>. As in the real
    co1911y.txt to co2111y.txt, the 2019 to 2021 files list 26 Florida counties and
    no Alachua line."""
    date = int(f"{year}{survey}")
    counties = [c for c in FL if c != "001"][:26] if year < 2022 else FL
    rows = [
        row(date, "12", c, ALACHUA if c == "001" else SYN_NUMBERS) for c in counties
    ]
    return ("\n".join([HEAD1, HEAD2, *rows]) + "\n").encode("ascii")


def bps_annual(year: int) -> bytes:
    """A synthetic annual county file co<YYYY>a.txt: survey year <year>, 67 counties."""
    rows = [row(year, "12", c, ALACHUA if c == "001" else SYN_NUMBERS) for c in FL]
    return ("\n".join([HEAD1, HEAD2, *rows]) + "\n").encode("ascii")


def routes() -> dict[str, bytes]:
    files = {}
    for year in (2021, 2022, 2023):  # 2018 to 2020 are absent (HTTP 404)
        stem = f"/{year}/table-based-SF/data/5YRData/acsdt5y{year}"
        files[f"{stem}-b25031.dat"] = dat("B25031", B31, 7)
        files[f"{stem}-b25111.dat"] = dat("B25111", B11, 11)
    for year in range(2019, 2025):
        files[f"/County/co{year % 100:02d}11y.txt"] = bps(year)
        files[f"/County/co{year}a.txt"] = bps_annual(year)
    return files


class Served(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        data = self.server.files.get(self.path)  # type: ignore[attr-defined]
        if data is None:
            self.send_error(404)
            return
        got = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        start, end = (0, len(data) - 1) if got is None else (int(got[1]), int(got[2]))
        end = min(end, len(data) - 1)
        self.send_response(200 if got is None else 206)
        if got is not None:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Last-Modified", DATED)
        self.end_headers()
        self.wfile.write(data[start : end + 1])

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    httpd.files = routes()  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setenv("B2P_CENSUS_VINTAGES_ACS_BASE_URL", base)
    monkeypatch.setenv("B2P_CENSUS_VINTAGES_BPS_BASE_URL", base)
    yield folder
    httpd.shutdown()
    httpd.server_close()


def fetched(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    out.mkdir()
    fetch_function(CENSUS, REAL_LAYERS)(out, [11])
    return out / "co_no=11" / "part.parquet"


def test_alachua_only() -> None:
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_function(CENSUS, REAL_LAYERS)(Path("unused"), [11, 12])


def test_each_found_vintage_is_one_catalogue_entry_and_absent_ones_are_skipped(
    tmp_path: Path,
) -> None:
    cat = read_catalogue_file(fetched(tmp_path))
    assert cat is not None
    ids = sorted(v.input_id for v in cat.inputs)
    assert ids == sorted(
        [
            f"{CENSUS}-acs5-{t}-{y}"
            for t in ("b25031", "b25111")
            for y in (2021, 2022, 2023)
        ]
        + [f"{CENSUS}-bps-11month-{y}" for y in (2022, 2023, 2024)]
        + [f"{CENSUS}-bps-annual-{y}" for y in (2019, 2020, 2021)]  # round 3
    )
    skipped = {(s.vintage, s.file): s for s in cat.skipped}
    assert set(skipped) == {
        (str(y), f"acs5-{t}") for y in (2018, 2019, 2020) for t in ("b25031", "b25111")
    } | {(str(y), "bps-11month") for y in (2019, 2020, 2021)}
    assert all("HTTP 404" in s.reason for s in cat.skipped if s.file != "bps-11month")
    no_line = skipped[("2019", "bps-11month")]
    assert "no Alachua line" in no_line.reason and "26 of 67" in no_line.reason
    assert no_line.url is not None and no_line.url.endswith("co1911y.txt")
    assert {v.asof.isoformat() for v in cat.inputs} == {"2022-11-22"}  # type: ignore[union-attr]
    # Round 2: the Last-Modified date is a catalogue field, not only in the evidence.
    assert {v.http_last_modified for v in cat.inputs} == {"2022-11-22"}
    assert not [v for v in cat.inputs if "upper bound" in v.asof_evidence]
    bps = [v for v in cat.inputs if v.kind == "bps-11month"]
    assert {v.file for v in bps} == {"bps-11month"}
    assert min(v.url for v in bps).endswith("/econ/bps/County/co2211y.txt")
    assert bps[0].details["label"] == "11-month"
    annual = sorted(
        (v for v in cat.inputs if v.kind == "bps-annual"), key=lambda v: v.vintage
    )
    assert [v.file for v in annual] == ["bps-annual"] * 3
    assert annual[0].url.endswith("/econ/bps/County/co2019a.txt")
    assert annual[0].details["used_by_origin"] == 2020


def test_the_annual_file_gives_alachua_rows_for_2019_to_2021(tmp_path: Path) -> None:
    rows = pq.read_table(fetched(tmp_path)).to_pylist()
    got = {(r["input_id"], r["measure"]): r for r in rows}
    for year in (2019, 2020, 2021):
        iid = f"{CENSUS}-bps-annual-{year}"
        assert got[(iid, "1-unit units")]["value"] == 7.0
        assert got[(iid, "1-unit value_per_unit")]["value"] == 300000.0
    assert not [r for r in rows if r["input_id"] == f"{CENSUS}-bps-annual-2022"]


def test_acs_cells_and_jams_and_bps_alachua_rows(tmp_path: Path) -> None:
    rows = pq.read_table(fetched(tmp_path)).to_pylist()
    got = {(r["input_id"], r["measure"]): r for r in rows}
    acs = f"{CENSUS}-acs5-b25031-2022"
    assert got[(acs, "B25031_E003")]["value"] == 801.0
    jam = got[(f"{CENSUS}-acs5-b25111-2021", "B25111_E002")]
    assert jam["value"] is None and "-666666666" in jam["value_text"]
    bps_id = f"{CENSUS}-bps-11month-2022"
    assert got[(bps_id, "1-unit units")]["value"] == 7.0
    assert got[(bps_id, "1-unit value_per_unit")]["value"] == 300000.0
    assert got[(bps_id, "3-4 units value_per_unit")]["value"] is None
    assert {r["co_no"] for r in rows} == {11}


def test_fetch_layer_writes_one_lock_row_per_vintage_and_verifies(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    fetch_layer(CENSUS, [11], layers)
    sources = [r.source for r in read_lock(lock_path()).entries]
    assert sources.count(CENSUS) == 1
    assert len([s for s in sources if s.startswith(f"{CENSUS}-")]) == 12
    assert (layer_path(data, CENSUS) / "co_no=11" / "part.parquet").is_file()
    assert verify_lock(data=data) == []
    assert not (data / "tmp" / CENSUS).exists()  # raw BPS files deleted


def test_an_11_month_file_with_another_survey_month_is_refused(
    tmp_path: Path, data: Path
) -> None:
    del data
    httpd_files = routes()
    httpd_files["/County/co2211y.txt"] = bps(2022, "12")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    server.files = httpd_files  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("B2P_CENSUS_VINTAGES_BPS_BASE_URL", base)
            mp.setenv("B2P_CENSUS_VINTAGES_ACS_BASE_URL", base)
            with pytest.raises(ValueError, match="202212"):
                fetched(tmp_path)
    finally:
        server.shutdown()
        server.server_close()


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_other_counties_need_the_statewide_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with pytest.raises(ValueError, match="B2P_STATEWIDE=1"):
        fetch_function(CENSUS, REAL_LAYERS)(Path("unused"), [12])


def test_two_counties_get_their_own_partitions_and_alachua_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    alone = fetched(tmp_path / "a")
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "two"
    out.mkdir()
    fetch_function(CENSUS, REAL_LAYERS)(out, [11, 12])
    # the Alachua partition holds the same rows as an Alachua-only fetch
    assert pq.read_table(out / "co_no=11" / "part.parquet").equals(pq.read_table(alone))
    part = out / "co_no=12" / "part.parquet"
    rows = pq.read_table(part).to_pylist()
    assert {r["co_no"] for r in rows} == {12}
    got = {(r["input_id"], r["measure"]): r["value"] for r in rows}
    assert got[(f"{CENSUS}-bps-11month-2022", "1-unit bldgs")] is not None
    cat = read_catalogue_file(part)
    assert cat is not None
    # the synthetic ACS files have no Baker line: skipped NOT FOUND, never filled
    acs = [
        s for s in cat.skipped if s.file.startswith("acs5-") and "HTTP" not in s.reason
    ]
    assert acs and all(
        "0500000US12003" in s.reason and "Baker" in s.reason for s in acs
    )
    assert not [v for v in cat.inputs if v.kind == "acs-county-line"]
    bps_ids = {v.input_id for v in cat.inputs if v.kind.startswith("bps")}
    assert f"{CENSUS}-bps-annual-2019" in bps_ids
    # the partial 2019 11-month file lists Baker, but the annual file is used
    assert f"{CENSUS}-bps-11month-2019" not in bps_ids
    used = [s for s in cat.skipped if s.vintage == "2019" and s.file == "bps-11month"]
    assert "one rule statewide" in used[0].reason
    assert {v.details["county_fips"] for v in cat.inputs} == {"12003"}


def test_a_statewide_fetch_locks_each_countys_vintages(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    fetch_layer(CENSUS, [11, 12], layers)
    rows = read_lock(lock_path()).entries
    assert {r.county_fips for r in rows if r.source == CENSUS} == {"12001", "12003"}
    assert verify_lock(data=data) == []
