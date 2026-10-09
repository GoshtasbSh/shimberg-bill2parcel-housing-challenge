# These tests check that the download deadline also holds over https, where the TLS
# layer takes over the plain socket the watchdog first saw. Session 03 made them after
# a review found the watchdog shut nothing on https, so a server dripping its headers
# held a fetch open for 50 s. Each test makes a throwaway self-signed certificate in
# tmp_path with the openssl command and trusts only it; no network is used. The
# certificate reads a minimal config written next to it, so an older openssl (such as
# 1.1.1, which adds basicConstraints twice from its default config) makes the same one.
import shutil
import socket
import ssl
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from b2p import download as dl
from b2p import transport
from synth import Routes


def make_cert(folder: Path) -> tuple[Path, Path]:
    """Write a one-day self-signed certificate for 127.0.0.1 and its key."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("the openssl command is needed to make a test certificate")
    cert, key = folder / "cert.pem", folder / "key.pem"
    config = folder / "openssl.cnf"
    config.write_text("[req]\ndistinguished_name = dn\n[dn]\n")
    subprocess.run(  # noqa: S603 (fixed arguments, local tool)
        [
            openssl, "req", "-config", str(config), "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "1",
            "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,digitalSignature",
            "-keyout", str(key), "-out", str(cert),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return cert, key


@contextmanager
def tls_server(
    tmp_path: Path, handler: type[Routes], monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    """Serve handler over TLS on 127.0.0.1, trusted by transport; yield the base URL."""
    cert, key = make_cert(tmp_path)
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(cert, key)
    monkeypatch.setattr(
        transport, "tls_context", lambda: ssl.create_default_context(cafile=cert)
    )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.socket = server_ctx.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield f"https://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


class Raw(Routes):
    """Writes a raw answer: a head, then one piece every 0.1 s until 5 s pass."""

    head = b""
    piece = b""

    def do_GET(self) -> None:
        end = time.monotonic() + 5
        try:
            self.wfile.write(self.head)
            while time.monotonic() < end:
                self.wfile.write(self.piece)
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            return


class Whole(Raw):
    head = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"


class HeaderDrip(Raw):
    head = b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nX-Slow: "
    piece = b"y"


class SlowTrailer(Raw):
    head = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1\r\nx\r\n0\r\n"
    piece = b"X-T: yyyy\r\n"


def fetch(url: str, tmp_path: Path, seconds: float) -> dl.Downloaded:
    return dl.download(
        url + "/f",
        tmp_path / "out" / "f.bin",
        root=tmp_path,
        max_bytes=10,
        retries=0,
        allow_local_http=True,
        deadline=time.monotonic() + seconds,
    )


def test_an_honest_tls_server_is_read_in_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with tls_server(tmp_path, Whole, monkeypatch) as url:
        got = fetch(url, tmp_path, 10)
    assert got.path.read_bytes() == b"hello"


def test_a_tls_server_that_drips_its_headers_is_stopped_at_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    began = time.monotonic()
    with (
        tls_server(tmp_path, HeaderDrip, monkeypatch) as url,
        pytest.raises(dl.DeadlinePassed, match="deadline"),
    ):
        fetch(url, tmp_path, 0.5)
    assert time.monotonic() - began < 3
    assert not (tmp_path / "out" / "f.bin").exists()


def test_a_slow_chunked_trailer_over_tls_is_stopped_at_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    began = time.monotonic()
    with (
        tls_server(tmp_path, SlowTrailer, monkeypatch) as url,
        pytest.raises(dl.DeadlinePassed, match="deadline"),
    ):
        fetch(url, tmp_path, 0.5)
    assert time.monotonic() - began < 3
    assert not (tmp_path / "out" / "f.bin").exists()


@contextmanager
def handshake_drip_server() -> Iterator[str]:
    """Begin a 16 KiB TLS handshake record, then send one byte of it every 0.1 s."""
    listener = socket.create_server(("127.0.0.1", 0))

    def serve() -> None:
        try:
            conn = listener.accept()[0]
            with conn:
                conn.sendall(b"\x16\x03\x03\x40\x00")
                for _ in range(50):
                    conn.sendall(b"\x00")
                    time.sleep(0.1)
        except OSError:
            return

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield f"https://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        listener.close()


def test_a_tls_handshake_dripped_a_byte_at_a_time_is_stopped_at_the_deadline(
    tmp_path: Path,
) -> None:
    began = time.monotonic()
    with (
        handshake_drip_server() as url,
        pytest.raises(dl.DeadlinePassed, match="deadline"),
    ):
        fetch(url, tmp_path, 0.5)
    assert time.monotonic() - began < 3
