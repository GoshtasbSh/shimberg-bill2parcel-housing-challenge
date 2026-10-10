# These tests check that a fetch process stopped by b2p data fetch --all (Ctrl-C in a
# terminal, or its parent's death) deletes its raw downloads and .part files on the
# way out, as the fetchers' own cleanup does when a fetch ends normally; a file it
# did not write is left alone. Session 03 made them after a review found stopped
# fetches left downloads in data/tmp; every layer and server is synthetic.
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from synth import add_layer_folder, layer_manifest
from test_registry_fetch_stop import RUNNER, child_pids, gone, wait_until

SCRIPT = """
import os
from pathlib import Path

from b2p.download import data_dir, download, safe_child

BASE = {base!r}


def fetch(out_dir, counties=None):
    (Path({signals!r}) / "pid-{layer}").write_text(str(os.getpid()))
    root = data_dir()
    (out_dir / "work.txt").write_text("half done")
    for name in ("full-a", "full-b"):  # finished raw downloads, deleted at the end
        download(BASE + "/full", safe_child(root, "tmp/{layer}/" + name),
                 root=root, max_bytes=10_000_000, allow_local_http=True)
    download(BASE + "/slow", safe_child(root, "tmp/{layer}-slow.bin"),
             root=root, max_bytes=10_000_000, allow_local_http=True)
    raise AssertionError("the slow download never ends")
"""

LAYERS = ["syn-0", "syn-1"]
CLOSING = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "1000000")
        self.end_headers()
        if self.path == "/full":
            self.wfile.write(b"x" * 1_000_000)
            return
        self.wfile.write(b"y" * 4096)  # then hang, so a .part file stays open
        self.wfile.flush()
        CLOSING.wait(60)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def base() -> Iterator[str]:
    CLOSING.clear()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    CLOSING.set()
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def layers(tmp_path: Path, base: str, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path / "layers"))
    (tmp_path / "signals").mkdir()
    for layer in LAYERS:
        add_layer_folder(tmp_path / "layers", layer_manifest(layer))
        text = SCRIPT.format(base=base, signals=str(tmp_path / "signals"), layer=layer)
        (tmp_path / "layers" / layer / "fetch.py").write_text(text, encoding="utf-8")
    return tmp_path / "layers"


def runner(tmp_path: Path) -> subprocess.Popen[bytes]:
    script = tmp_path / "runner.py"
    script.write_text(RUNNER, encoding="utf-8")
    command = [sys.executable, str(script), str(tmp_path / "layers"), "2"]
    return subprocess.Popen(  # noqa: S603 - this interpreter and a test script
        command, start_new_session=True, stderr=subprocess.DEVNULL
    )


def files_in(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


@pytest.mark.parametrize("how", ["ctrl-c", "parent killed"])
def test_a_stopped_fetch_leaves_no_download_behind(
    tmp_path: Path, layers: Path, how: str
) -> None:
    tmp = tmp_path / "data" / "tmp"
    tmp.mkdir(parents=True)
    (tmp / "not-ours.txt").write_text("placed by hand")  # a stop must not touch it
    proc = runner(tmp_path)
    try:
        wait_until(lambda: len(list(tmp.glob("syn-*-slow.bin.part"))) == len(LAYERS))
        if how == "ctrl-c":
            os.killpg(proc.pid, signal.SIGINT)  # a terminal sends it to the group
        else:
            proc.kill()
        proc.wait(15)
        pids = child_pids(tmp_path / "signals")
        wait_until(lambda: all(gone(pid) for pid in pids), 10)
    finally:
        if proc.poll() is None:
            proc.kill()
    time.sleep(0.5)
    assert files_in(tmp) == ["not-ours.txt"]
