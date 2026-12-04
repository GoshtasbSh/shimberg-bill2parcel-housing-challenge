# These tests check the rents-acs layer: ACS 2020-2024 5-year median gross rent by
# bedrooms (B25031) and by year built (B25111) per county, read by Range requests.
# Session V12 made them; the two summary files are synthetic, built at test time and
# served from 127.0.0.1 with Range support. Every number here is a fixture, never real.
import math
import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from b2p.datalock import lock_path, read_lock
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers, layer_path

B25111 = "/acsdt5y2024-b25111.dat"
B25031 = "/acsdt5y2024-b25031.dat"
LAST_MODIFIED = "Thu, 29 Jan 2026 15:00:00 GMT"
# Fixture cells per county: B25031 E001-E007 and M001-M007, B25111 E001-E011, M001-M011.
B31 = {
    "12001": ([1500, 900, 1100, 1300, 1600, 1900, 2100], [20, 50, 30, 25, 40, 90, 200]),
    "12003": (
        [1000, 700, 800, 950, -666666666, 1400, -666666666],
        [30, 60, 40, 35, -222222222, 150, -222222222],
    ),
    "12005": ([1200, 801, 901, 1001, 1101, 1201, 1301], [9, 9, 9, 9, 9, 9, 9]),
}
B11 = {
    "12001": ([1500, 1800, *range(1400, 1391, -1)], [20, 60, *[25] * 9]),
    "12003": ([1000, -666666666, *range(990, 981, -1)], [30, -222222222, *[30] * 9]),
    "12005": ([1200, 1300, *range(1190, 1181, -1)], [9, 9, *[9] * 9]),
}

# V20-vac (D-1.14 vacancy and group quarters, team lead approval 2026-11-22): B25002
# occupancy (3 cells), B25004 vacancy status (8), B26001 group quarters population (1)
# and B01003 total population (1), fixture counts per county.
B25002, B25004 = "/acsdt5y2024-b25002.dat", "/acsdt5y2024-b25004.dat"
B26001, B01003 = "/acsdt5y2024-b26001.dat", "/acsdt5y2024-b01003.dat"
V02 = {f: ([1000, 900, 100], [10, 10, 10]) for f in ("12001", "12003", "12005")}
V04 = {
    f: ([100, 40, 10, 20, 5, 15, 0, 10], [9] * 8) for f in ("12001", "12003", "12005")
}
G26 = {f: ([300], [30]) for f in ("12001", "12003", "12005")}
P03 = {f: ([3000], [0]) for f in ("12001", "12003", "12005")}
NEW_FILES = {
    B25002: ("B25002", V02, 3), B25004: ("B25004", V04, 8),
    B26001: ("B26001", G26, 1), B01003: ("B01003", P03, 1),
}  # fmt: skip


def _head(table: str, n: int) -> list[str]:
    return ["GEO_ID"] + [f"{table}_{k}{i:03d}" for i in range(1, n + 1) for k in "EM"]


def dat(table: str, cells: dict[str, tuple[list[int], list[int]]], n: int) -> bytes:
    """Return a sorted synthetic summary file with county rows and tract filler."""
    rows: dict[str, list[int]] = {}
    for fips, (est, moe) in cells.items():
        rows[f"0500000US{fips}"] = [
            v for pair in zip(est, moe, strict=True) for v in pair
        ]
    for t in range(4000):
        rows[f"1400000US12001{t:06d}"] = [500 + t % 7] * (2 * n)
    rows["0100000US"] = [1] * (2 * n)
    rows["0400000US12"] = [2] * (2 * n)
    body = "|".join(_head(table, n)) + "\n"
    body += "".join(
        "|".join([geo, *map(str, rows[geo])]) + "\n" for geo in sorted(rows)
    )
    return body.encode("ascii")


class Served(BaseHTTPRequestHandler):
    """Answers a bytes=a-b Range of the routed file with HTTP 206."""

    def do_GET(self) -> None:
        files: dict[str, bytes] = self.server.files  # type: ignore[attr-defined]
        data = files.get(self.path)
        got = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        if data is None or got is None:
            self.send_error(404 if data is None else 400)
            return
        if getattr(self.server, "ignore_range", False):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        start, end = int(got[1]), min(int(got[2]), len(data) - 1)
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(end - start + 1))
        if not getattr(self.server, "undated", False):
            self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(data[start : end + 1])

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[ThreadingHTTPServer]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    httpd.files = {B25111: dat("B25111", B11, 11), B25031: dat("B25031", B31, 7)}  # type: ignore[attr-defined]
    httpd.files |= {k: dat(t, c, n) for k, (t, c, n) in NEW_FILES.items()}  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    monkeypatch.setenv(
        "B2P_RENTS_ACS_BASE_URL", f"http://127.0.0.1:{httpd.server_address[1]}"
    )
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def fetched(tmp_path: Path, counties: list[int]) -> dict[int, dict[str, Any]]:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    fetch_function("rents-acs", REAL_LAYERS)(out, counties)
    rows = {}
    for part in sorted(out.glob("co_no=*/part.parquet")):
        (row,) = pq.read_table(part).to_pylist()
        rows[int(part.parent.name.removeprefix("co_no="))] = row
    return rows


def test_each_county_gets_its_own_b25031_bedroom_medians(tmp_path: Path) -> None:
    rows = fetched(tmp_path, [11, 12])
    assert sorted(rows) == [11, 12]
    a, b = rows[11], rows[12]
    assert [a[f"rent_{n}br"] for n in range(5)] == [900, 1100, 1300, 1600, 1900]
    assert [a[f"rent_{n}br_moe"] for n in range(5)] == [50, 30, 25, 40, 90]
    # 12003's 3-bedroom median is suppressed: the median of the Florida counties
    # with it (1600 and 1101; no RPC peer in the fixture), team lead 2026-12-03
    assert [b[f"rent_{n}br"] for n in range(5)] == [700, 800, 950, 1350, 1400]
    assert (a["county_fips"], b["county_fips"]) == ("12001", "12003")
    assert a["rent_source"] == b["rent_source"] == "acs_b25031"
    assert a["vintage"] == "2020-2024"
    assert a["rent_reason"] is None


def test_a_suppressed_bedroom_cell_is_null_with_its_jam_reason(tmp_path: Path) -> None:
    b = fetched(tmp_path, [12])[12]
    assert b["rent_3br"] == 1350 and b["rent_3br_moe"] is None  # estimate, no moe
    assert "B25031_E005" in b["rent_reason"] and "-666666666" in b["rent_reason"]
    assert "estimate: rent_3br suppressed by ACS" in b["rent_reason"]
    assert "median of 2 counties of Florida" in b["rent_reason"]
    assert b["b25031_e005"] is None  # the raw cell stays as ACS gave it


def test_the_new_build_premium_is_e002_over_e001_minus_one_with_a_moe_range(
    tmp_path: Path,
) -> None:
    a = fetched(tmp_path, [11])[11]
    assert a["premium_new_build"] == pytest.approx(1800 / 1500 - 1)
    ratio = 1800 / 1500
    moe = math.sqrt(60**2 + ratio**2 * 20**2) / 1500
    assert a["premium_low"] == pytest.approx(ratio - 1 - moe)
    assert a["premium_high"] == pytest.approx(ratio - 1 + moe)
    assert a["premium_reason"] is None
    assert (a["b25111_e001"], a["b25111_e002"], a["b25111_m002"]) == (1500, 1800, 60)


def test_a_suppressed_e002_gives_a_null_premium_with_a_reason(tmp_path: Path) -> None:
    b = fetched(tmp_path, [12])[12]
    peers = [1800 / 1500 - 1, 1300 / 1200 - 1]  # 12001 and 12005
    assert b["premium_new_build"] == pytest.approx(sum(peers) / 2)
    assert b["premium_low"] == pytest.approx(min(peers))
    assert b["premium_high"] == pytest.approx(max(peers))
    assert "B25111_E002" in b["premium_reason"] and "-666666666" in b["premium_reason"]
    assert "estimate: premium_new_build suppressed by ACS" in b["premium_reason"]


def test_a_county_with_every_value_reads_no_other_county(
    tmp_path: Path, server: ThreadingHTTPServer
) -> None:
    a = fetched(tmp_path, [11])[11]
    assert a["rent_reason"] is None and a["premium_reason"] is None
    assert a["fetch_requests"] < 200  # one county's lines only


def test_the_fetch_records_its_requests_and_bytes_far_below_the_file_sizes(
    tmp_path: Path, server: ThreadingHTTPServer
) -> None:
    a = fetched(tmp_path, [11])[11]
    files = server.files  # type: ignore[attr-defined]
    assert a["fetch_requests"] >= 4
    assert a["fetch_requests"] >= 12  # V20-vac: six files, at least two reads each
    assert a["fetch_bytes"] < 0.05 * sum(len(b) for b in files.values())


def test_manifest_fields_match_the_written_columns(tmp_path: Path) -> None:
    a = fetched(tmp_path, [11])[11]
    manifest = load_layer(REAL_LAYERS / "rents-acs" / "manifest.yaml")
    assert list(a) == manifest.fields


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def _lock_sources() -> list[str]:
    path = lock_path()
    return [r.source for r in read_lock(path).entries] if path.exists() else []


def test_fetch_layer_commits_county_rows_and_a_lock_row(
    layers: Path, data: Path
) -> None:
    state = fetch_layer("rents-acs", [11], layers)
    assert state.manifest is not None and state.manifest.snapshot is not None
    assert state.manifest.snapshot.date.isoformat() == "2026-01-29"
    assert (layer_path(data, "rents-acs") / "co_no=11" / "part.parquet").is_file()
    assert "rents-acs" in _lock_sources()


def test_an_absent_county_is_not_found_and_writes_no_lock_row(
    layers: Path, data: Path, server: ThreadingHTTPServer
) -> None:
    for name in (B25111, B25031, *NEW_FILES):
        body = server.files[name].decode()  # type: ignore[attr-defined]
        kept = [
            ln for ln in body.splitlines(True) if not ln.startswith("0500000US12005")
        ]
        server.files[name] = "".join(kept).encode()  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="NOT FOUND"):
        fetch_layer("rents-acs", [13], layers)
    assert "rents-acs" not in _lock_sources()


def test_a_server_that_ignores_range_writes_no_lock_row(
    layers: Path, server: ThreadingHTTPServer
) -> None:
    server.ignore_range = True  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="ignored the Range"):
        fetch_layer("rents-acs", [11], layers)
    assert "rents-acs" not in _lock_sources()


def test_a_file_sent_without_a_last_modified_date_is_refused(
    tmp_path: Path, server: ThreadingHTTPServer
) -> None:
    server.undated = True  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="without a Last-Modified date"):
        fetched(tmp_path, [11])


def test_the_vacancy_and_group_quarters_cells_are_fetched(tmp_path: Path) -> None:
    # V20-vac: the D-1.14 inputs, read by b2p.ceiling (v and the GQ share)
    a = fetched(tmp_path, [11])[11]
    assert [a[f"b25002_e{i:03d}"] for i in (1, 2, 3)] == [1000, 900, 100]
    assert [a[f"b25004_e{i:03d}"] for i in range(1, 9)] == [
        100,
        40,
        10,
        20,
        5,
        15,
        0,
        10,
    ]
    assert (a["b26001_e001"], a["b01003_e001"]) == (300, 3000)
    assert a["b26001_m001"] == 30
