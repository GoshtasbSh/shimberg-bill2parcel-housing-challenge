# These tests check that the construction-cost-bps fetch never resumes a .part file
# left by an earlier run and leaves none behind when a download fails. Session 03 made
# them after a review; they were moved here from test_layer_construction_cost.py to
# keep that file under about 300 lines.
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from b2p import download as dl
from b2p.download import DownloadError
from synth import LAST_MODIFIED, Routes, local_server
from test_layer_construction_cost import LAYER, data, pick, run, standard_routes

__all__ = ["data"]  # the autouse pytest fixture, used by name below


class Ranged(Routes):
    """Answers a Range request with 206 and the rest of the file.

    With cut set, it never sends the last 10 bytes of co2016a.txt.
    """

    cut = False

    def do_GET(self) -> None:
        body: bytes = self.server.routes.get(self.path, b"")  # type: ignore[attr-defined]
        start = int((self.headers.get("Range") or "bytes=0-")[6:].rstrip("-") or 0)
        end = len(body) - (10 if self.cut and self.path.endswith("co2016a.txt") else 0)
        self.send_response(206 if start else 200)
        if start:
            self.send_header(
                "Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}"
            )
        self.send_header("Content-Length", str(len(body) - start))
        self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(body[start:end])


@contextmanager
def ranged_server(monkeypatch: pytest.MonkeyPatch, cut: bool) -> Iterator[None]:
    handler = type("CutRanged", (Ranged,), {"cut": True}) if cut else Ranged
    with local_server(standard_routes(), handler) as base:
        monkeypatch.setenv("B2P_CONSTRUCTION_COST_BPS_BASE_URL", base)
        yield


def test_fetch_never_resumes_a_stale_part_file_from_an_earlier_run(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = data / "tmp" / LAYER / "co2024a.txt.part"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"JUNK" * 100)
    with ranged_server(monkeypatch, cut=False):
        rows = run(tmp_path)
    assert pick(rows, 2024, "1-unit")["units"] == 822
    assert not stale.exists()


def test_a_failed_fetch_leaves_no_part_file_behind(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)
    with ranged_server(monkeypatch, cut=True), pytest.raises(DownloadError):
        run(tmp_path)
    assert list((data / "tmp").rglob("*.part")) == []
