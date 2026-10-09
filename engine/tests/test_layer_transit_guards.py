# These tests check that the transit-gtfs fetch refuses hostile or broken feed zips
# quickly and as a listed feed failure. Session 03 made them after a review: stops.txt
# was read whole before any check, with no row cap and no cap on its own size.
import io
import zipfile
from pathlib import Path

import pytest
from test_layer_transit import (
    FEED_INFO,
    RTS,
    STOPS_HEAD,
    data,
    gtfs_zip,
    module,
    routes,
    run,
    stop,
    syn_stops,
    two_feeds,
)

__all__ = ["data", "routes"]  # pytest fixtures used by name below


def read(tmp_path: Path, body: bytes) -> list[dict[str, object]]:
    """Write a feed zip under tmp_path and read it with the fetch's read_feed."""
    path = tmp_path / "feed.zip"
    path.write_bytes(body)
    return list(module().read_feed(path, "syn"))


def many_stops(count: int) -> str:
    """Return a stops.txt body of count distinct synthetic stops."""
    rows = (stop(str(i), "S", "29.6", "-82.3") for i in range(count))
    return "\n".join([STOPS_HEAD, *rows]) + "\n"


def test_a_stops_file_with_more_rows_than_the_cap_is_refused(tmp_path: Path) -> None:
    cap = module().MAX_STOPS
    with pytest.raises(ValueError, match=f"more than {cap:,} rows"):
        read(tmp_path, gtfs_zip(stops_text=many_stops(cap + 1)))


def test_a_stops_file_at_the_row_cap_is_read(tmp_path: Path) -> None:
    cap = module().MAX_STOPS
    assert len(read(tmp_path, gtfs_zip(stops_text=many_stops(cap)))) == cap


def test_the_row_cap_is_far_above_the_measured_rts_feed() -> None:
    assert module().MAX_STOPS >= 100 * 972  # RTS Fall 2026: 972 stops (2026-10-05)


def test_a_repeated_stop_id_is_refused_before_the_rest_of_the_file_is_read(
    tmp_path: Path,
) -> None:
    long = stop("200", "x" * 200_000, "29.6", "-82.3")  # over the csv field limit
    body = "\n".join([STOPS_HEAD, *syn_stops(2), syn_stops(1)[0], long]) + "\n"
    with pytest.raises(ValueError, match="duplicate stop_id 100"):
        read(tmp_path, gtfs_zip(stops_text=body))


def test_a_stops_member_larger_than_its_own_cap_is_refused(tmp_path: Path) -> None:
    cap = module().MAX_STOPS_BYTES
    body = STOPS_HEAD + "\n" + " " * cap
    with pytest.raises(ValueError, match=f"stops.txt unpacks to more than {cap:,}"):
        read(tmp_path, gtfs_zip(stops_text=body))


def test_a_feed_unpacking_past_the_lowered_zip_cap_is_refused(tmp_path: Path) -> None:
    cap = module().MAX_UNZIPPED_BYTES
    assert cap <= 100_000_000  # RTS Fall 2026 unpacks to 7,477,081 bytes
    filler = {"stop_times.txt": b"\0" * (cap + 1)}
    with pytest.raises(ValueError, match="over the"):
        read(tmp_path, gtfs_zip(extra=filler))


def test_a_stops_field_over_the_csv_limit_is_reported_as_a_failed_feed(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[RTS] = gtfs_zip([*syn_stops(2), stop("9", "x" * 200_000, "29.6", "-82.3")])
    with pytest.raises(ValueError, match="every GTFS feed failed.*cannot read"):
        run(tmp_path)


def test_a_zip_whose_checksum_does_not_match_is_reported_as_a_failed_feed(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("stops.txt", "\n".join([STOPS_HEAD, *syn_stops(3)]) + "\n")
    routes[RTS] = buffer.getvalue().replace(b"Synthetic Stop 1", b"Synthetic Stop X")
    with pytest.raises(ValueError, match="every GTFS feed failed.*cannot read"):
        run(tmp_path)


def test_a_feed_with_a_bad_checksum_is_listed_and_the_other_feed_is_written(
    routes: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("stops.txt", "\n".join([STOPS_HEAD, *syn_stops(3)]) + "\n")
    routes["/bad.zip"] = buffer.getvalue().replace(b"Stop 1", b"Stop X")
    routes["/second.zip"] = gtfs_zip([stop("S1", "Synthetic Second", "29.7", "-82.4")])
    rows = two_feeds(tmp_path, "https://example.org/bad.zip")
    assert [(r["stop_id"], r["feed"]) for r in rows] == [("S1", "syn-second")]
    assert "feed bad.zip failed" in capsys.readouterr().err


def test_a_stop_with_an_unknown_location_type_is_refused(tmp_path: Path) -> None:
    body = gtfs_zip([*syn_stops(2), stop("7", "S", "29.6", "-82.3", "9")])
    with pytest.raises(ValueError, match="stop 7 has unknown location_type '9'"):
        read(tmp_path, body)


def test_a_stop_without_a_name_is_refused(tmp_path: Path) -> None:
    body = gtfs_zip([*syn_stops(2), stop("7", "", "29.6", "-82.3")])
    with pytest.raises(ValueError, match="stop 7 has no stop_name in syn"):
        read(tmp_path, body)


def test_a_feed_zip_without_a_stops_file_is_refused(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("agency.txt", "agency_id,agency_name\n1,Synthetic Transit\n")
    with pytest.raises(ValueError, match="feed.zip has no stops.txt"):
        read(tmp_path, buffer.getvalue())


def test_a_feed_with_only_stations_and_no_boarding_stops_is_refused(
    tmp_path: Path,
) -> None:
    body = gtfs_zip([stop("1", "Station", "29.6", "-82.3", "1")])
    with pytest.raises(ValueError, match="syn has no stops with location_type 0"):
        read(tmp_path, body)


def test_a_stops_file_that_is_not_utf8_names_the_file_and_feed(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("stops.txt", STOPS_HEAD.encode() + b"\n1,S\xff,29.6,-82.3\n")
    with pytest.raises(ValueError, match="^cannot read feed.zip of syn: 'utf-8' codec"):
        read(tmp_path, buffer.getvalue())


def wide(head: str, total: int) -> str:
    """Return head with filler columns added so it names total columns."""
    have = len(head.split(","))
    return ",".join([head, *(f"c{i}" for i in range(total - have))])


def test_a_stops_header_wider_than_the_column_cap_is_refused_before_any_row(
    tmp_path: Path,
) -> None:
    cap = module().MAX_COLUMNS
    rows = [stop("7", "S", "29.6", "-82.3", "9")]  # would fail if any row were read
    body = "\n".join([wide(STOPS_HEAD, cap + 1), *rows]) + "\n"
    with pytest.raises(ValueError, match=f"stops.txt has {cap + 1:,} columns"):
        read(tmp_path, gtfs_zip(stops_text=body))


def test_a_stops_header_at_the_column_cap_is_read(tmp_path: Path) -> None:
    cap = module().MAX_COLUMNS
    body = "\n".join([wide(STOPS_HEAD, cap), *syn_stops(2)]) + "\n"
    assert len(read(tmp_path, gtfs_zip(stops_text=body))) == 2


def test_a_feed_info_header_wider_than_the_column_cap_is_refused(
    tmp_path: Path,
) -> None:
    cap = module().MAX_COLUMNS
    head, rest = FEED_INFO.split("\n", 1)
    info = wide(head, cap + 1) + "\n" + rest
    with pytest.raises(ValueError, match=f"feed_info.txt has {cap + 1:,} columns"):
        read(tmp_path, gtfs_zip(feed_info=info))


def test_the_column_cap_is_far_above_the_measured_rts_feed() -> None:
    # RTS Fall 2026 (measured 2026-10-05): stops.txt 14 columns, feed_info.txt 8.
    assert module().MAX_COLUMNS >= 5 * 14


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
