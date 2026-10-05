# These tests check that download treats a Content-Length it cannot read as unknown,
# so the body is read up to the byte cap as with no length at all. Session 03 made
# them after a review found 5,000 digits raised a raw ValueError (Python's limit on
# converting long digit strings) instead of a DownloadError or a finished download.
from pathlib import Path

import pytest
from b2p.download import download
from synth import Routes, local_server

BODY = b"synthetic body\n" * 10


def _odd_length(value: str) -> type[Routes]:
    """Return a handler answering every GET with BODY and Content-Length value."""

    class OddLength(Routes):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", value)
            self.end_headers()
            self.wfile.write(BODY)

    return OddLength


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("9" * 5_000, id="five thousand digits"),
        pytest.param("1²", id="superscript two"),
    ],
)
def test_a_content_length_that_is_not_a_plain_number_is_treated_as_unknown(
    tmp_path: Path, value: str
) -> None:
    with local_server({}, _odd_length(value)) as base:
        got = download(
            f"{base}/x.bin",
            tmp_path / "x.bin",
            root=tmp_path,
            max_bytes=10_000,
            allow_local_http=True,
        )
    assert got.path.read_bytes() == BODY
