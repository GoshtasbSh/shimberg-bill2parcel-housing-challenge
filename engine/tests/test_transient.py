# These tests check the transient file list a stopped fetch process deletes on its
# way out: what download writes is on it, a file it did not write is not, and after
# remove_all no new file appears. Session 03 made them after a review; a local
# server on 127.0.0.1 stands in for the network.
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from b2p import download as dl
from b2p import transient


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/missing":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", "5000")
        self.end_headers()
        self.wfile.write(b"z" * 5000)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def url() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transient, "_STATE", transient._Transient())
    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)


def get(url: str, root: Path, name: str) -> dl.Downloaded:
    dest = dl.safe_child(root, name)
    return dl.download(url, dest, root=root, max_bytes=10_000, allow_local_http=True)


def files_in(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_remove_all_deletes_downloads_and_their_folders_but_not_tmp(
    url: str, tmp_path: Path
) -> None:
    root = tmp_path / "data"
    get(url + "/a", root, "tmp/a.bin")
    get(url + "/b", root, "tmp/layer/sub/b.bin")
    (root / "tmp" / "layer" / "sub" / "b.bin.part").write_bytes(b"half")  # a stop
    transient.remove_all()
    assert files_in(root) == ["tmp"]  # data/tmp may be shared, so it stays


def test_remove_all_leaves_files_download_did_not_write(
    url: str, tmp_path: Path
) -> None:
    root = tmp_path / "data"
    (root / "tmp" / "layer").mkdir(parents=True)
    mine = root / "tmp" / "layer" / "kept.txt"
    mine.write_text("placed by hand")
    with pytest.raises(dl.DownloadError):  # a failed download never replaces it
        get(url + "/missing", root, "tmp/layer/kept.txt")
    transient.remove_all()
    assert mine.read_text() == "placed by hand"


def test_after_remove_all_no_new_transient_file_appears(
    url: str, tmp_path: Path
) -> None:
    root = tmp_path / "data"
    transient.remove_all()
    with pytest.raises(transient.Stopping):
        get(url + "/a", root, "tmp/x/a.bin")
    assert not (root / "tmp" / "x").exists()
    with pytest.raises(transient.Stopping):
        transient.open_new(tmp_path / "late.part", "wb")
    assert not (tmp_path / "late.part").exists()


def test_the_list_drops_files_already_deleted_once_it_grows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transient, "PRUNE_AT", 4)
    monkeypatch.setattr(transient, "_STATE", transient._Transient())
    for i in range(20):
        path = tmp_path / f"{i}.part"
        transient.open_new(path, "wb").close()
        path.unlink()
    assert len(transient._STATE.files) <= 5
