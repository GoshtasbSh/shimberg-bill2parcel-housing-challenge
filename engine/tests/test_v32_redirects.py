"""These tests check that a layer fetcher follows a redirect only within the allowed
hosts: the domain of the URL it was asked for and, while a layer fetch runs, the
domain of the layer manifest's source_url. A planted redirect to another host is
refused before any socket opens there. Session V32 made them (F4, lead decision Q2
(a)); every server is a loopback server, so no test reaches the network."""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p import transport
from b2p.arcgis_pbf import PageCaps, Stats, _Ctx, _once
from b2p.download import DownloadError, download
from b2p.transport import RedirectRefused


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        cfg: dict[str, Any] = self.server.config  # type: ignore[attr-defined]
        cfg["seen"].append(self.headers.get("Host"))
        if self.path.startswith("/start"):
            self.send_response(302)
            self.send_header("Location", cfg["to"])
            self.end_headers()
            return
        body = b"{}" if self.path.startswith("/q") else b"x" * 100
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def server() -> Iterator[dict[str, Any]]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = httpd.server_address[1]
    cfg: dict[str, Any] = {"seen": [], "port": port, "to": ""}
    httpd.config = cfg  # type: ignore[attr-defined]
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    try:
        yield cfg
    finally:
        httpd.shutdown()
        httpd.server_close()


def _fetch(tmp_path: Path, url: str) -> Path:
    return download(
        url,
        tmp_path / "f.bin",
        root=tmp_path,
        max_bytes=10_000,
        retries=0,
        allow_local_http=True,
    ).path


# -- the domain rule -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "domain"),
    [
        ("www.census.gov", "census.gov"),
        ("www2.census.gov", "census.gov"),
        ("floir.gov", "floir.gov"),
        ("services.arcgis.com", "arcgis.com"),
        ("ci.gainesville.fl.us", "gainesville.fl.us"),
        ("www.example.co.uk", "example.co.uk"),
        ("127.0.0.1", "127.0.0.1"),
        ("localhost", "localhost"),
        ("WWW.Census.GOV.", "census.gov"),
        # V32 checker LOW: a two-label .us or country-code domain behind www.
        ("www.alachuacounty.us", "alachuacounty.us"),
        ("alachuacounty.us", "alachuacounty.us"),
        ("gis.alachuacounty.us", "alachuacounty.us"),
        ("www.abc.de", "abc.de"),
        ("www.city.fl.us", "city.fl.us"),
    ],
)
def test_the_redirect_domain_of_a_host(host: str, domain: str) -> None:
    assert transport.redirect_domain(host) == domain


def test_a_redirect_policy_allows_its_domains_and_refuses_others() -> None:
    policy = transport.redirect_policy(
        "https://www.census.gov/a", ("https://floir.gov/b",)
    )
    policy("https://www2.census.gov/x")
    policy("https://www.floir.gov/y")
    for bad in ("https://census.gov.evil.example/", "https://evil.example/"):
        with pytest.raises(RedirectRefused, match="another host"):
            policy(bad)


# -- download (every layer fetch.py, geo, gtfs, dor portal) ------------------------


def test_download_follows_a_redirect_on_its_own_host(
    server: dict[str, Any], tmp_path: Path
) -> None:
    port = server["port"]
    server["to"] = f"http://127.0.0.1:{port}/file"
    got = _fetch(tmp_path, f"http://127.0.0.1:{port}/start")
    assert got.read_bytes() == b"x" * 100


def test_download_refuses_a_redirect_to_another_host(
    server: dict[str, Any], tmp_path: Path
) -> None:
    port = server["port"]
    server["to"] = f"http://localhost:{port}/file"
    with pytest.raises((RedirectRefused, DownloadError), match="another host"):
        _fetch(tmp_path, f"http://127.0.0.1:{port}/start")
    assert server["seen"] == [f"127.0.0.1:{port}"]  # the other host never asked


def test_a_layer_fetch_allows_a_redirect_to_its_manifest_source_host(
    server: dict[str, Any], tmp_path: Path
) -> None:
    port = server["port"]
    server["to"] = f"http://localhost:{port}/file"
    with transport.layer_hosts([f"http://localhost:{port}/landing"]):
        got = _fetch(tmp_path, f"http://127.0.0.1:{port}/start")
    assert got.read_bytes() == b"x" * 100


# -- arcgis_pbf ----------------------------------------------------------------------


def test_arcgis_refuses_a_redirect_to_another_host(server: dict[str, Any]) -> None:
    port = server["port"]
    server["to"] = f"http://localhost:{port}/q"
    ctx = _Ctx(f"http://127.0.0.1:{port}", True, PageCaps(), Stats())
    with pytest.raises(RedirectRefused, match="another host"):
        _once(f"http://127.0.0.1:{port}/start", ctx)
    assert server["seen"] == [f"127.0.0.1:{port}"]


def test_arcgis_follows_a_redirect_on_its_own_host(server: dict[str, Any]) -> None:
    port = server["port"]
    server["to"] = f"http://127.0.0.1:{port}/q"
    ctx = _Ctx(f"http://127.0.0.1:{port}", True, PageCaps(), Stats())
    assert _once(f"http://127.0.0.1:{port}/start", ctx) == b"{}"


# -- the registry sets the manifest host for the fetch it runs ------------------------


def test_fetch_layer_runs_the_fetch_under_its_manifest_source_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from b2p import registry

    seen: list[tuple[str, ...]] = []

    def spy(out: Path, counties: Any) -> Any:
        seen.append(transport.current_layer_hosts())
        raise ValueError("stop after the host check")

    monkeypatch.setattr(registry, "fetch_function", lambda *_a, **_k: spy)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    from synth import copy_real_layers

    layers = copy_real_layers(tmp_path / "layers")
    with pytest.raises(ValueError, match="stop after the host check"):
        registry.fetch_layer("oir-premiums", [11], layers)
    assert seen == [("https://floir.gov/docs-sf/default-source/property-and-casualty/"
                     "stability-unit-reports/july-2026-isu-report.pdf",)]  # fmt: skip
    assert transport.current_layer_hosts() == ()


def test_a_www_us_host_may_redirect_to_its_bare_domain_and_back() -> None:
    """V32 checker LOW: www.alachuacounty.us and alachuacounty.us are one domain."""
    policy = transport.redirect_policy("https://www.alachuacounty.us/a")
    policy("https://alachuacounty.us/b")
    policy("https://gis.alachuacounty.us/c")
    with pytest.raises(RedirectRefused, match="another host"):
        policy("https://othercounty.us/d")
