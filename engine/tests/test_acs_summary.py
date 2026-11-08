# These tests check b2p.acs_summary, the reader of ACS table-based summary files that
# finds a few GEO_ID lines in a nationwide pipe-delimited file sorted by GEO_ID with
# HTTP Range requests only (A3: never the whole nation). Session V12 made them; the
# synthetic .dat is built at test time and served from 127.0.0.1 with Range support.
import re
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from b2p import acs_summary
from b2p.acs_summary import JAM_VALUES, RangeStats, cell, read_lines

HEAD = ["GEO_ID"] + [f"B25111_{k}{n:03d}" for n in range(1, 4) for k in "EM"]
LAST_MODIFIED = "Thu, 29 Jan 2026 15:00:00 GMT"


def _line(geo: str, i: int) -> str:
    return "|".join([geo, *(str(1000 + i + j) for j in range(6))])


def dat_file(extra: list[str] | None = None) -> tuple[bytes, list[str]]:
    """Return a sorted synthetic .dat of about 2.5 MB and its GEO_IDs in file order."""
    geos = ["0100000US", "0400000US01", "0400000US12"]
    geos += [
        f"0500000US{s}{c:03d}" for s in ("01", "12", "13") for c in range(1, 200, 2)
    ]
    geos += [f"1400000US12001{t:06d}" for t in range(30_000)]
    geos += extra or []
    geos = sorted(set(geos))
    body = "|".join(HEAD) + "\n"
    body += "".join(_line(g, i) + "\n" for i, g in enumerate(geos))
    return body.encode("ascii"), geos


class RangeServer(BaseHTTPRequestHandler):
    """Answers GET with HTTP 206 for one bytes=a-b range of the served file."""

    def body(self) -> bytes:
        return self.server.file  # type: ignore[attr-defined,no-any-return]

    def do_GET(self) -> None:
        data = self.body()
        got = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        if got is None:
            self.send_error(400, "a Range is required")
            return
        start, end = int(got[1]), min(int(got[2]), len(data) - 1)
        self.server.requests += 1  # type: ignore[attr-defined]
        self.reply(data, start, end)

    def reply(self, data: bytes, start: int, end: int) -> None:
        part = data[start : end + 1]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(len(part)))
        self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(part)

    def log_message(self, format: str, *args: Any) -> None:
        return


class IgnoresRange(RangeServer):
    """Sends the whole file with HTTP 200, as a server that ignores Range would."""

    def reply(self, data: bytes, start: int, end: int) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ShortRange(RangeServer):
    """Claims the asked range but sends ten bytes fewer (Content-Length says so)."""

    def reply(self, data: bytes, start: int, end: int) -> None:
        part = data[start : end + 1 - 10]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        self.wfile.write(part)


class WrongRange(RangeServer):
    """Answers every range with the first bytes of the file (a garbled reply)."""

    def reply(self, data: bytes, start: int, end: int) -> None:
        super().reply(data, 0, end - start)


@pytest.fixture
def serve() -> Iterator[Any]:
    servers: list[ThreadingHTTPServer] = []

    def start(file: bytes, handler: type[RangeServer] = RangeServer) -> str:
        import threading

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        httpd.file = file  # type: ignore[attr-defined]
        httpd.requests = 0  # type: ignore[attr-defined]
        threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
        servers.append(httpd)
        return f"http://127.0.0.1:{httpd.server_address[1]}/acsdt5y2024-b25111.dat"

    yield start
    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()


def test_finds_a_county_line_with_a_few_range_requests(serve: Any) -> None:
    file, geos = dat_file()
    url = serve(file)
    stats = RangeStats()
    got = read_lines(url, HEAD, ["0500000US12001"], allow_local=True, stats=stats)
    assert got.lines["0500000US12001"] == _line(
        "0500000US12001", geos.index("0500000US12001")
    ).split("|")
    assert got.size == len(file)
    assert got.modified is not None and got.modified.isoformat() == "2026-01-29"
    assert stats.bytes < 0.05 * len(file)
    assert 2 <= stats.requests <= 40


@pytest.mark.parametrize("where", ["first", "last"])
def test_finds_the_first_and_the_last_line_of_the_file(serve: Any, where: str) -> None:
    file, geos = dat_file()
    geo = geos[0] if where == "first" else geos[-1]
    got = read_lines(serve(file), HEAD, [geo], allow_local=True, stats=RangeStats())
    assert got.lines[geo] == _line(geo, geos.index(geo)).split("|")


def test_finds_the_last_line_when_the_file_has_no_final_newline(serve: Any) -> None:
    file, geos = dat_file()
    got = read_lines(
        serve(file.rstrip(b"\n")),
        HEAD,
        [geos[-1]],
        allow_local=True,
        stats=RangeStats(),
    )
    assert got.lines[geos[-1]][0] == geos[-1]


def test_finds_two_counties_and_counts_every_request_and_byte(serve: Any) -> None:
    file, _ = dat_file()
    stats = RangeStats()
    wanted = ["0500000US12001", "0500000US12003"]
    got = read_lines(serve(file), HEAD, wanted, allow_local=True, stats=stats)
    assert [got.lines[g][0] for g in wanted] == wanted
    assert stats.bytes < 0.05 * len(file)


def test_an_absent_geo_id_comes_back_not_found(serve: Any) -> None:
    file, _ = dat_file()
    got = read_lines(
        serve(file), HEAD, ["0500000US12002"], allow_local=True, stats=RangeStats()
    )
    assert got.lines == {"0500000US12002": None}


def test_a_server_that_ignores_range_is_refused_before_the_body_is_read(
    serve: Any,
) -> None:
    file, _ = dat_file()
    stats = RangeStats()
    with pytest.raises(acs_summary.RangeError, match="ignored the Range"):
        read_lines(
            serve(file, IgnoresRange),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=stats,
        )
    assert stats.bytes == 0


def test_a_short_range_reply_is_refused(serve: Any) -> None:
    file, _ = dat_file()
    with pytest.raises(acs_summary.RangeError, match="short"):
        read_lines(
            serve(file, ShortRange),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )


def test_a_reply_for_another_range_is_refused(serve: Any) -> None:
    file, _ = dat_file()
    with pytest.raises(acs_summary.RangeError):
        read_lines(
            serve(file, WrongRange),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )


def test_a_header_with_other_column_names_is_refused(serve: Any) -> None:
    file, _ = dat_file()
    with pytest.raises(acs_summary.RangeError, match="header"):
        read_lines(
            serve(file),
            [*HEAD[:-1], "B25111_M099"],
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )


def test_a_garbled_line_with_too_few_fields_is_refused(serve: Any) -> None:
    file, geos = dat_file()
    line = _line("0500000US12001", geos.index("0500000US12001")).encode()
    bad = file.replace(line, line.rsplit(b"|", 1)[0], 1)
    with pytest.raises(acs_summary.RangeError, match="fields"):
        read_lines(
            serve(bad), HEAD, ["0500000US12001"], allow_local=True, stats=RangeStats()
        )


def test_an_unsorted_file_is_refused(serve: Any) -> None:
    file, geos = dat_file()
    head, _, rest = file.partition(b"\n")
    lines = rest.splitlines()
    lines.reverse()
    with pytest.raises(acs_summary.RangeError, match="sorted"):
        read_lines(
            serve(head + b"\n" + b"\n".join(lines) + b"\n"),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )


def test_a_plain_http_url_that_is_not_loopback_is_refused_before_any_request() -> None:
    with pytest.raises(Exception, match="https|http"):
        read_lines(
            "http://example.org/x.dat",
            HEAD,
            ["0500000US12001"],
            allow_local=False,
            stats=RangeStats(),
        )


@pytest.mark.parametrize(
    "jam", [-666666666, -222222222, -999999999, -888888888, -555555555, -333333333]
)
def test_every_census_jam_value_is_null_with_a_reason(jam: int) -> None:
    value, reason = cell(str(jam))
    assert value is None
    assert reason is not None and str(jam) in reason
    assert jam in JAM_VALUES


def test_an_unknown_negative_value_is_null_with_a_reason_never_a_number() -> None:
    assert cell("-123456789") == (
        None,
        "-123456789: negative value, not a Census median",
    )


def test_a_plain_median_is_a_number() -> None:
    assert cell("1234") == (1234, None)


def test_a_non_number_cell_is_refused() -> None:
    with pytest.raises(acs_summary.RangeError, match="not a whole number"):
        cell("12.5x")


class ChangesMidRead(RangeServer):
    """Sends a newer Last-Modified (and ETag) after the first reply: the file was
    replaced between two Range requests."""

    def reply(self, data: bytes, start: int, end: int) -> None:
        part = data[start : end + 1]
        late = self.server.requests > 1  # type: ignore[attr-defined]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(len(part)))
        stamp = "Fri, 30 Jan 2026 13:15:54 GMT" if late else LAST_MODIFIED
        self.send_header("Last-Modified", stamp)
        self.send_header("ETag", '"b"' if late else '"a"')
        self.end_headers()
        self.wfile.write(part)


class RedirectsAway(RangeServer):
    """Redirects every request to another host name of the same machine."""

    def do_GET(self) -> None:
        self.server.requests += 1  # type: ignore[attr-defined]
        port = self.server.server_address[1]  # type: ignore[attr-defined]
        self.send_response(302)
        self.send_header("Location", f"http://localhost:{port}/other.dat")
        self.send_header("Content-Length", "0")
        self.end_headers()


def test_a_file_replaced_between_range_requests_is_refused(serve: Any) -> None:
    file, _ = dat_file()
    with pytest.raises(acs_summary.RangeError, match="changed during the read"):
        read_lines(
            serve(file, ChangesMidRead),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )


def test_a_redirect_to_another_host_is_refused(serve: Any) -> None:
    file, _ = dat_file()
    with pytest.raises(acs_summary.RangeError, match="another host"):
        read_lines(
            serve(file, RedirectsAway),
            HEAD,
            ["0500000US12001"],
            allow_local=True,
            stats=RangeStats(),
        )
