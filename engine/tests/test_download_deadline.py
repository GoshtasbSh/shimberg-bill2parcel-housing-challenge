# These tests check that every download has a deadline, even when its caller gives
# none, so a server that sends one byte at a time cannot hold a fetch open for hours.
# Session 03 made them after reviews: only the ArcGIS path passed a deadline, and
# headers and chunked trailers were read with no deadline or byte limit at all.
import time
from pathlib import Path

import pytest
from b2p import download as dl
from synth import Routes, local_server


class Drip(Routes):
    """Announces 30 bytes and sends one byte every 0.1 seconds (3 s in all)."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "30")
        self.end_headers()
        try:
            for _ in range(30):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            return


def test_a_download_without_a_deadline_stops_a_slow_drip_at_the_default_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dl, "DEADLINE_FLOOR_S", 0.5)
    monkeypatch.setattr(dl, "MIN_BYTES_PER_S", 10**12)
    with (
        local_server({}, Drip) as url,
        pytest.raises(dl.DeadlinePassed, match="deadline"),
    ):
        dl.download(
            url + "/f",
            tmp_path / "f.bin",
            root=tmp_path,
            max_bytes=10_000,
            allow_local_http=True,
        )


def test_the_default_deadline_is_the_floor_plus_the_size_cap_at_the_slowest_rate() -> (
    None
):
    assert dl.default_seconds(5_000_000) == 300 + 5_000_000 / 100_000


def test_a_given_deadline_is_kept_instead_of_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dl, "DEADLINE_FLOOR_S", 0.5)
    monkeypatch.setattr(dl, "MIN_BYTES_PER_S", 10**12)
    with local_server({}, Drip) as url:
        got = dl.download(
            url + "/f",
            tmp_path / "f.bin",
            root=tmp_path,
            max_bytes=10_000,
            allow_local_http=True,
            deadline=time.monotonic() + 60,
        )
    assert got.bytes == 30


class Raw(Routes):
    """Writes a raw answer: a head, then one piece every pause until 5 s pass."""

    head = b""
    piece = b""
    pause = 0.1

    def do_GET(self) -> None:
        end = time.monotonic() + 5
        try:
            self.wfile.write(self.head)
            while time.monotonic() < end:
                self.wfile.write(self.piece)
                self.wfile.flush()
                time.sleep(self.pause)
        except OSError:
            return


class HeaderDrip(Raw):
    head = b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nX-Slow: "
    piece = b"y"


CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1\r\nx\r\n0\r\n"


class SlowTrailer(Raw):
    head = CHUNKED
    piece = b"X-T: yyyy\r\n"


class EndlessTrailer(Raw):
    head = CHUNKED
    # 20 kB per trailer reaches the 1 MiB wire budget in about 53 trailers, before the
    # 100-trailer cap that CPython 3.12.15+ http.client enforces on its own.
    piece = b"X-T: " + b"y" * 20000 + b"\r\n"
    pause = 0.0


def fetch_from(handler: type[Routes], tmp_path: Path, seconds: float) -> dl.Downloaded:
    with local_server({}, handler) as url:
        return dl.download(
            url + "/f",
            tmp_path / "f.bin",
            root=tmp_path,
            max_bytes=10,
            retries=0,
            allow_local_http=True,
            deadline=time.monotonic() + seconds,
        )


def test_a_server_that_drips_its_headers_is_stopped_at_the_deadline(
    tmp_path: Path,
) -> None:
    began = time.monotonic()
    with pytest.raises(dl.DeadlinePassed, match="deadline"):
        fetch_from(HeaderDrip, tmp_path, 0.5)
    assert time.monotonic() - began < 3
    assert not (tmp_path / "f.bin").exists()


def test_a_slow_chunked_trailer_is_stopped_at_the_deadline(tmp_path: Path) -> None:
    began = time.monotonic()
    with pytest.raises(dl.DeadlinePassed, match="deadline"):
        fetch_from(SlowTrailer, tmp_path, 0.5)
    assert time.monotonic() - began < 3
    assert not (tmp_path / "f.bin").exists()


def test_an_endless_chunked_trailer_counts_against_the_byte_limit(
    tmp_path: Path,
) -> None:
    began = time.monotonic()
    with pytest.raises(dl.TooLarge, match="byte limit"):
        fetch_from(EndlessTrailer, tmp_path, 30)
    assert time.monotonic() - began < 3
    assert not (tmp_path / "f.bin").exists()


class _QuietGuard:
    """A watchdog that never fires, as when the socket timeout wins the race."""

    fired = False

    def __init__(self, *_: object) -> None:
        pass

    def close(self) -> None:
        pass


def test_a_socket_timeout_at_the_deadline_is_reported_as_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The socket timeout is the time left, so it can fire before the watchdog does.
    def times_out(*_: object) -> None:
        raise TimeoutError("The handshake operation timed out")

    monkeypatch.setattr(dl, "Guard", _QuietGuard)
    monkeypatch.setattr(dl, "_exchange", times_out)
    with pytest.raises(dl.DeadlinePassed, match="deadline"):
        dl.download(
            "https://example.org/f",
            tmp_path / "f.bin",
            root=tmp_path,
            max_bytes=10,
            retries=0,
            deadline=time.monotonic() - 1,
        )
