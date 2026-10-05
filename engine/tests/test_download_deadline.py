# These tests check that every download has a deadline, even when its caller gives
# none, so a server that sends one byte at a time cannot hold a fetch open for hours.
# Session 03 made them after a review: only the ArcGIS path passed a deadline.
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
