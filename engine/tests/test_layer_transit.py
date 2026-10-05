# These tests check the transit-gtfs layer, bus stops read from GTFS feed zips.
# Session 03 made them; synthetic GTFS zips shaped like the RTS Fall 2026 feed are
# served from 127.0.0.1, so no test touches the network.
import datetime as dt
import importlib.util
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pyarrow.parquet as pq
import pytest
from b2p.manifests import load_layer
from b2p.registry import fetch_layer
from synth import REAL_LAYERS, copy_real_layers, local_server

RTS = "/wp-content/uploads/2026/08/RTSGTFS_Fall2026-1.zip"
COLUMNS = ["stop_id", "stop_name", "lat", "lon", "feed", "feed_start", "feed_end"]
# The real stops.txt header (RTS Fall 2026, opened 2026-10-04).
STOPS_HEAD = (
    "stop_id,stop_code,stop_name,stop_lat,stop_lon,stop_desc,wheelchair_boarding,"
    "platform_code,location_type,parent_station,stop_timezone,stop_url,"
    "tts_stop_name,zone_id"
)
FEED_INFO = (
    "feed_publisher_name,feed_publisher_url,feed_lang,feed_contact_url,"
    "feed_contact_email,feed_start_date,feed_end_date,feed_version\n"
    "Synthetic Transit,https://example.org/,en,,,20260817,20270502,"
    '"Updated: Aug 24, 2026, 6:35 AM"\n'
)


def stop(stop_id: str, name: str, lat: str, lon: str, location_type: str = "0") -> str:
    return f'{stop_id},{stop_id},"{name}",{lat},{lon},,,,{location_type},,,,,'


def syn_stops(count: int = 12) -> list[str]:
    """Return count synthetic stops inside the Alachua extent, ids 100, 101, ..."""
    return [
        stop(str(100 + i), f"Synthetic Stop {i}", f"29.6{i:02d}", f"-82.3{i:02d}")
        for i in range(count)
    ]


def gtfs_zip(
    stops: list[str] | None = None,
    feed_info: str | None = FEED_INFO,
    bom: bool = False,
    extra: dict[str, bytes] | None = None,
    stops_text: str | None = None,
) -> bytes:
    """Return a synthetic GTFS zip with stops.txt and, optionally, feed_info.txt."""
    text = "\n".join([STOPS_HEAD, *(syn_stops() if stops is None else stops)]) + "\n"
    text = text if stops_text is None else stops_text
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("stops.txt", ("﻿" if bom else "") + text)
        archive.writestr("agency.txt", "agency_id,agency_name\n1,Synthetic Transit\n")
        if feed_info is not None:
            archive.writestr("feed_info.txt", feed_info)
        for name, body in (extra or {}).items():
            archive.writestr(name, body)
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_TRANSIT_GTFS_BASE_URL", raising=False)
    return folder


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    files = {RTS: gtfs_zip()}
    with local_server(files) as base:
        monkeypatch.setenv("B2P_TRANSIT_GTFS_BASE_URL", base)
        yield files


def module() -> ModuleType:
    """Load layers/transit-gtfs/fetch.py as a module so tests can reach its helpers."""
    path = REAL_LAYERS / "transit-gtfs" / "fetch.py"
    spec = importlib.util.spec_from_file_location("syn_transit_fetch", path)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def run(tmp_path: Path, counties: list[int] | None = None) -> Path:
    out = tmp_path / "out"
    out.mkdir()
    module().fetch(out, counties)
    return out


def part(out: Path, co_no: int = 11) -> list[dict[str, object]]:
    path = out / f"co_no={co_no:02d}" / "part.parquet"
    return list(pq.read_table(path).to_pylist())


def test_fetch_writes_alachua_stops_with_the_feed_dates(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = module().fetch(out, [11])
    table = pq.read_table(out / "co_no=11" / "part.parquet")
    assert table.column_names == COLUMNS
    first = table.to_pylist()[0]
    assert first == {
        "stop_id": "100",
        "stop_name": "Synthetic Stop 0",
        "lat": 29.6,
        "lon": -82.3,
        "feed": "rts-fall-2026",
        "feed_start": dt.date(2026, 8, 17),
        "feed_end": dt.date(2027, 5, 2),
    }
    assert (snap.rows, snap.date) == (12, dt.date(2025, 9, 23))


def test_fetch_keeps_stop_ids_as_text_with_leading_zeros(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip([stop("0042", "Synthetic Zero Stop", "29.65", "-82.33")])
    assert part(run(tmp_path))[0]["stop_id"] == "0042"


def test_fetch_reads_a_byte_order_mark_and_commas_inside_quoted_names(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip(
        [stop("7", "Synthetic Ave, Stop", "29.6", "-82.3")], bom=True
    )
    assert part(run(tmp_path))[0]["stop_name"] == "Synthetic Ave, Stop"


def test_fetch_keeps_only_stops_and_platforms(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    rows = [
        stop("1", "Synthetic Stop", "29.61", "-82.31", "0"),
        stop("2", "Synthetic Empty Type", "29.62", "-82.32", ""),
        stop("3", "Synthetic Station", "29.63", "-82.33", "1"),
        stop("4", "Synthetic Entrance", "29.64", "-82.34", "2"),
        stop("5", "Synthetic Node", "", "", "3"),
        stop("6", "Synthetic Boarding Area", "", "", "4"),
    ]
    routes[RTS] = gtfs_zip(rows)
    assert [r["stop_id"] for r in part(run(tmp_path))] == ["1", "2"]


def test_fetch_leaves_feed_dates_empty_when_the_feed_has_no_feed_info(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip(feed_info=None)
    row = part(run(tmp_path))[0]
    assert (row["feed_start"], row["feed_end"]) == (None, None)


def test_fetch_refuses_an_html_page_served_as_the_zip(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = b"<html><body>Synthetic error page</body></html>"
    with pytest.raises(ValueError, match="not a readable zip"):
        run(tmp_path)


@pytest.mark.parametrize(
    ("lat", "lon"), [("", ""), ("129.6", "-82.3"), ("nan", "-82.3")]
)
def test_fetch_refuses_a_stop_without_valid_coordinates(
    routes: dict[str, bytes], tmp_path: Path, lat: str, lon: str
) -> None:
    routes[RTS] = gtfs_zip([*syn_stops(3), stop("9", "Synthetic Bad", lat, lon)])
    with pytest.raises(ValueError, match="stop 9 has no valid coordinates"):
        run(tmp_path)


def test_fetch_refuses_duplicate_stop_ids(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip(
        [*syn_stops(3), stop("100", "Synthetic Twin", "29.6", "-82.3")]
    )
    with pytest.raises(ValueError, match="duplicate stop_id 100"):
        run(tmp_path)


def test_fetch_refuses_stops_without_a_required_column(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    body = "stop_id,stop_name,stop_lon\n1,Synthetic Stop,-82.3\n"
    routes[RTS] = gtfs_zip(stops_text=body)
    with pytest.raises(ValueError, match="stops.txt lacks stop_lat"):
        run(tmp_path)


def test_fetch_refuses_a_zip_with_an_unsafe_member_name(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip(extra={"../evil.txt": b"synthetic"})
    with pytest.raises(ValueError, match="unsafe member name"):
        run(tmp_path)


@pytest.mark.parametrize("good", [True, False])
def test_fetch_deletes_the_raw_zip_whether_or_not_the_feed_is_read(
    routes: dict[str, bytes], tmp_path: Path, data: Path, good: bool
) -> None:
    routes[RTS] = gtfs_zip(None if good else [stop("9", "Synthetic Bad", "", "")])
    try:
        run(tmp_path)
    except ValueError:
        assert not good
    assert list((data / "tmp").rglob("*.zip*")) == []


def test_fetch_refuses_a_county_with_no_listed_feed(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="no GTFS feed is listed for county 12"):
        run(tmp_path, [12])


def test_fetch_without_counties_reads_every_listed_feed(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    out = run(tmp_path, None)
    assert sorted(p.parent.name for p in out.glob("co_no=*/part.parquet")) == [
        "co_no=11"
    ]


def two_feeds(tmp_path: Path, first: str) -> list[dict[str, object]]:
    """Fetch county 11 from feed first then syn-second; return the stop rows."""
    out = tmp_path / "out"
    out.mkdir()
    feeds = {11: [(first.rsplit("/", 1)[-1], first), ("syn-second", SECOND)]}
    module().fetch_feeds(out, feeds, [11])
    return part(out)


SECOND = "https://example.org/second.zip"


def test_one_failed_feed_is_reported_and_the_other_feeds_are_written(
    routes: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    routes["/second.zip"] = gtfs_zip([stop("S1", "Synthetic Second", "29.7", "-82.4")])
    rows = two_feeds(tmp_path, "https://example.org/missing.zip")
    assert [(r["stop_id"], r["feed"]) for r in rows] == [("S1", "syn-second")]
    assert "feed missing.zip failed" in capsys.readouterr().err


def test_stops_of_two_feeds_are_both_written_for_one_county(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes["/second.zip"] = gtfs_zip([stop("100", "Synthetic Twin", "29.7", "-82.4")])
    rows = two_feeds(tmp_path, "https://go-rts.com" + RTS)
    seen = {(r["feed"], r["stop_id"]) for r in rows}
    assert {("RTSGTFS_Fall2026-1.zip", "100"), ("syn-second", "100")} <= seen


def test_fetch_refuses_a_plain_http_override_to_a_remote_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("B2P_TRANSIT_GTFS_BASE_URL", "http://example.org")
    with pytest.raises(ValueError, match="every GTFS feed failed"):
        run(tmp_path)


def test_failed_fetch_keeps_the_old_data_and_manifest(
    routes: dict[str, bytes],
    tmp_path: Path,
    data: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    fetch_layer("transit-gtfs", [11], layers)
    old = (data / "transit-gtfs" / "co_no=11" / "part.parquet").read_bytes()
    manifest = (layers / "transit-gtfs" / "manifest.yaml").read_text(encoding="utf-8")
    routes[RTS] = b"<html>Synthetic outage</html>"
    with pytest.raises(ValueError, match="the old data is kept"):
        fetch_layer("transit-gtfs", [11], layers)
    assert (data / "transit-gtfs" / "co_no=11" / "part.parquet").read_bytes() == old
    assert (layers / "transit-gtfs" / "manifest.yaml").read_text(
        encoding="utf-8"
    ) == manifest


def test_registry_fetch_marks_the_layer_partial_for_alachua(
    routes: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    state = fetch_layer("transit-gtfs", [11], layers)
    assert (state.status, state.manifest and state.manifest.coverage) == (
        "partial",
        "1 of 67 counties (11)",
    )


def test_manifest_fields_match_the_written_columns() -> None:
    manifest = load_layer(REAL_LAYERS / "transit-gtfs" / "manifest.yaml")
    assert manifest.fields == COLUMNS
    assert manifest.fetch_command == "b2p data fetch transit-gtfs"
    assert manifest.source_url == "https://go-rts.com" + RTS


def _license() -> str:
    return load_layer(REAL_LAYERS / "transit-gtfs" / "manifest.yaml").license


def test_license_quotes_the_city_open_data_license_field() -> None:
    assert 'license field "Public Domain"' in _license()


def test_license_names_the_older_feed_and_date_the_city_listing_covers() -> None:
    text = _license()
    assert "last modified 2022-03-24" in text
    assert "GoogleTransit_UFMarch_14Detours.zip" in text


def test_license_says_the_fall_2026_zip_carries_no_license_statement() -> None:
    assert "RTSGTFS_Fall2026-1.zip itself carries no license statement" in _license()


def test_license_adds_no_interpretation_beyond_the_quoted_text() -> None:
    assert "Recommendation" not in _license()


def test_fetch_raises_when_every_feed_of_one_county_fails(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    feeds = {11: [("rts", "https://go-rts.com" + RTS)], 12: [("syn-gone", SECOND)]}
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="county 12: every GTFS feed failed"):
        module().fetch_feeds(out, feeds, None)
