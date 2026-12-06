# These tests check the housing-units-pep layer (V20 WP3, STATUS "V20 WP3 decisions"
# Q-W3-3): the Census Population Estimates Program county housing-unit estimates, the
# Alachua row only for the vintage years 2014 to 2025, one catalogue entry per workbook
# dated by its Last-Modified, raw files deleted after parsing. Session V20 made them;
# the workbooks are synthetic, served from 127.0.0.1, and every number is a fixture.
import datetime as dt
import hashlib
import io
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pyarrow.parquet as pq
import pytest
from b2p.datalock import lock_path, read_lock, verify_lock
from b2p.registry import fetch_function, fetch_layer
from b2p.vintage import PEP, read_catalogue_file
from synth import REAL_LAYERS, copy_real_layers

DATES = {
    "2019": "Thu, 21 May 2020 14:34:44 GMT",
    "2025": "Thu, 14 May 2026 13:00:33 GMT",
}
OLD = (
    "/programs-surveys/popest/tables/2010-2019/housing/totals/CO-EST2019-ANNHU-12.xlsx"
)
NEW = "/programs-surveys/popest/tables/2020-2025/housing/totals/CO-EST2025-HU-12.xlsx"


def hu(year: int) -> int:
    return 100_000 + 1_000 * (year - 2010)


def workbook(vintage: str, alachua: bool = True, twice: bool = False) -> bytes:
    """A workbook shaped as the real PEP county tables (header rows 3 and 4, a
    Florida line, dotted county lines)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"CO-EST{vintage}"
    if vintage == "2019":
        years = list(range(2010, 2020))
        ws.append(["table with row headers in column A"])
        ws.append(["Annual Estimates of Housing Units for Counties in Florida"])
        ws.append(["Geographic Area", dt.datetime(2010, 4, 1), None, "Estimate"])
        ws.append([None, "Census", "Estimates Base", *years])
        line = [hu(2010) - 50, hu(2010) - 50, *(hu(y) for y in years)]
    else:
        years = list(range(2020, 2026))
        ws.append(["table with row headers in column A"])
        ws.append(["Annual Estimates of Housing Units for Counties in Florida"])
        ws.append(["Geographic Area", "April 1, 2020\nEstimates Base", "Estimate"])
        ws.append([None, None, *years])
        line = [hu(2020) - 50, *(hu(y) for y in years)]
    ws.append(["Florida", *(9 * v for v in line)])
    if alachua:
        ws.append([".Alachua County, Florida", *line])
        if twice:
            ws.append([".Alachua County, Florida", *line])
    ws.append([".Baker County, Florida", *(v // 10 for v in line)])
    ws.append(["Source: U.S. Census Bureau, Population Division"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Served(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        got = self.server.files.get(self.path)  # type: ignore[attr-defined]
        if got is None:
            self.send_error(404)
            return
        body, date = got
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", date)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def files() -> dict[str, tuple[bytes, str]]:
    return {
        OLD: (workbook("2019"), DATES["2019"]),
        NEW: (workbook("2025"), DATES["2025"]),
    }


@pytest.fixture(autouse=True)
def data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, Any]
) -> Iterator[Path]:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    httpd.files = files  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    monkeypatch.setenv(
        "B2P_HOUSING_UNITS_PEP_BASE_URL", f"http://127.0.0.1:{httpd.server_address[1]}"
    )
    yield folder
    httpd.shutdown()
    httpd.server_close()


def fetched(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    out.mkdir()
    fetch_function(PEP, REAL_LAYERS)(out, [11])
    return out / "co_no=11" / "part.parquet"


def test_alachua_only() -> None:
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_function(PEP, REAL_LAYERS)(Path("unused"), [11, 12])


def test_the_alachua_july_1_estimates_of_the_vintage_years_are_kept(
    tmp_path: Path,
) -> None:
    rows = pq.read_table(fetched(tmp_path)).to_pylist()
    got = {(r["vintage"], r["year"]): r["value"] for r in rows}
    assert sorted(got) == [("2019", y) for y in range(2014, 2020)] + [
        ("2025", y) for y in range(2020, 2026)
    ]
    assert all(got[k] == float(hu(k[1])) for k in got)
    assert {r["measure"] for r in rows} == {"housing_units_july_1"}
    assert {r["co_no"] for r in rows} == {11}


def test_each_workbook_is_one_entry_dated_by_its_last_modified(
    tmp_path: Path, files: dict[str, Any]
) -> None:
    cat = read_catalogue_file(fetched(tmp_path))
    assert cat is not None and cat.skipped == []
    by = {v.vintage: v for v in cat.inputs}
    assert sorted(by) == ["2019", "2025"]
    assert by["2019"].asof.isoformat() == "2020-05-21"  # type: ignore[union-attr]
    assert by["2025"].asof.isoformat() == "2026-05-14"  # type: ignore[union-attr]
    assert by["2019"].url.endswith("CO-EST2019-ANNHU-12.xlsx")
    # the served bytes: openpyxl stamps the save time, so a rebuilt workbook differs
    assert by["2019"].sha256 == hashlib.sha256(files[OLD][0]).hexdigest()
    assert all(v.kind == "pep-housing-units" for v in cat.inputs)


def test_raw_files_are_deleted_after_parsing(tmp_path: Path, data: Path) -> None:
    fetched(tmp_path)
    left = [p for p in (data / "tmp").rglob("*") if p.is_file()] if (
        data / "tmp").exists() else []  # fmt: skip
    assert left == []


def test_fetch_layer_writes_one_lock_row_per_workbook_and_verifies(
    tmp_path: Path, files: dict[str, Any]
) -> None:
    fetch_layer(PEP, [11], copy_real_layers(tmp_path / "layers"))
    rows = [r for r in read_lock(lock_path()).entries if r.source.startswith(PEP)]
    assert sorted(r.source for r in rows) == sorted(
        [PEP, f"{PEP}-co-est2019-annhu-12", f"{PEP}-co-est2025-hu-12"]
    )
    by = {r.source: r for r in rows}
    want = hashlib.sha256(files[NEW][0]).hexdigest()
    assert by[f"{PEP}-co-est2025-hu-12"].sha256 == want
    assert {r.licence_class for r in rows} == {"permissive"}
    assert verify_lock() == []


@pytest.mark.parametrize("kind", ["missing", "twice"])
def test_a_workbook_without_exactly_one_alachua_row_is_refused(
    tmp_path: Path, files: dict[str, Any], kind: str
) -> None:
    files[OLD] = (workbook("2019", alachua=kind == "twice", twice=kind == "twice"),
                  DATES["2019"])  # fmt: skip
    with pytest.raises(ValueError, match="Alachua"):
        fetched(tmp_path)


def test_a_file_over_the_cap_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function(PEP, REAL_LAYERS)
    monkeypatch.setitem(fetch.__globals__, "MAX_BYTES", 100)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(Exception, match="100|bytes|large"):
        fetch(out, [11])


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_each_county_line_goes_to_its_own_partition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    alone = fetched(tmp_path / "a")
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "two"
    out.mkdir()
    fetch_function(PEP, REAL_LAYERS)(out, [11, 12])
    assert pq.read_table(out / "co_no=11" / "part.parquet").equals(pq.read_table(alone))
    rows = pq.read_table(out / "co_no=12" / "part.parquet").to_pylist()
    assert {r["co_no"] for r in rows} == {12}
    got = {r["year"]: r["value"] for r in rows if r["vintage"] == "2025"}
    assert got[2025] == float(hu(2025) // 10)  # the Baker fixture line
    cat = read_catalogue_file(out / "co_no=12" / "part.parquet")
    assert cat is not None
    assert {v.details["line"] for v in cat.inputs} == {".Baker County, Florida"}


def test_a_county_missing_from_the_workbook_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "three"
    out.mkdir()
    with pytest.raises(ValueError, match="0 Bay County lines"):
        fetch_function(PEP, REAL_LAYERS)(out, [11, 13])
