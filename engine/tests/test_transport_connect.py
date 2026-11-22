# These tests check that the TCP connect runs under the deadline too: a host name that
# resolves to several addresses which drop every SYN cannot hold an attempt past it,
# on the first request or on a redirect hop. The blackholed addresses are TEST-NET-1
# (192.0.2.0/24) and their connect only waits for the socket timeout, so no packet is
# sent. Session 03 made them after a review measured 12 s against a 2 s deadline.
import socket
import time
from pathlib import Path
from typing import Any

import pytest
from b2p import download as dl
from b2p import transport
from synth import Routes, local_server

BLACKHOLED = [f"192.0.2.{i}" for i in range(1, 7)]


@pytest.fixture
def blackholed_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make localhost resolve to six addresses whose connect waits for its timeout."""
    real_gai, real_connect = socket.getaddrinfo, socket.socket.connect

    def gai(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host == "localhost":
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                for ip in BLACKHOLED
            ]
        return real_gai(host, port, *args, **kwargs)

    def connect(self: socket.socket, address: Any) -> None:
        if address[0] in BLACKHOLED:
            time.sleep(self.gettimeout() or 0)
            raise TimeoutError("timed out")
        real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", gai)
    monkeypatch.setattr(socket.socket, "connect", connect)


def fetch(url: str, tmp_path: Path, seconds: float) -> None:
    dl.download(
        url,
        tmp_path / "f.bin",
        root=tmp_path,
        max_bytes=10,
        retries=0,
        allow_local_http=True,
        timeout_s=60,
        deadline=time.monotonic() + seconds,
    )


@pytest.mark.usefixtures("blackholed_localhost")
def test_a_name_with_many_silent_addresses_is_stopped_at_the_deadline(
    tmp_path: Path,
) -> None:
    began = time.monotonic()
    with pytest.raises(dl.DeadlinePassed, match="deadline"):
        fetch("http://localhost:8080/f", tmp_path, 0.5)
    assert time.monotonic() - began < 1.0


class SlowRedirect(Routes):
    """Waits 0.3 seconds, then redirects to localhost on the port in the path."""

    def do_GET(self) -> None:
        time.sleep(0.3)
        self.send_response(302)
        self.send_header("Location", f"http://localhost:{self.path.strip('/')}/y")
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.mark.usefixtures("blackholed_localhost")
def test_a_redirect_hop_connects_only_in_the_time_left(tmp_path: Path) -> None:
    began = time.monotonic()
    with (
        local_server({}, SlowRedirect) as url,
        # V32 F4: the hop to localhost is another host, allowed here as a layer's
        # manifest host would allow it, so the hop's connect time is what is tested
        transport.layer_hosts(["http://localhost/"]),
        pytest.raises(dl.DeadlinePassed, match="deadline"),
    ):
        fetch(url + "/8080", tmp_path, 0.6)
    assert time.monotonic() - began < 1.1
