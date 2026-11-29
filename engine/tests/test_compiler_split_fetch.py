# These tests check the statute fetch with its local cache in the compiler split stage.
# Session 07 made them; each test checks one behavior of b2p.compiler.split.
# Real sockets are blocked; network answers come from a fake HTTPS handler.
import http.client
import io
import socket
import urllib.request
import urllib.response
from collections.abc import Callable
from pathlib import Path

import pytest
from b2p.compiler import ingest
from b2p.compiler.ingest import IngestError
from b2p.compiler.split import fetch_statute

STATUTES = Path(__file__).parent / "fixtures" / "compiler" / "statutes"
PAGE = (STATUTES / "166.04151-2026.html").read_bytes()
Reply = Callable[[urllib.request.Request], urllib.response.addinfourl]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to open a real socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def response(
    body: bytes, url: str, code: int = 200, headers: dict[str, str] | None = None
) -> urllib.response.addinfourl:
    msg = http.client.HTTPMessage()
    for key, value in (headers or {}).items():
        msg[key] = value
    resp = urllib.response.addinfourl(io.BytesIO(body), msg, url, code)
    resp.msg = "fake"  # type: ignore[attr-defined]
    return resp


class FakeHTTPS(urllib.request.HTTPSHandler):
    """Answers every https request with the reply function and records the URLs."""

    def __init__(self, reply: Reply) -> None:
        super().__init__()
        self.reply = reply
        self.urls: list[str] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        self.urls.append(req.full_url)
        return self.reply(req)


def serve(body: bytes) -> FakeHTTPS:
    return FakeHTTPS(lambda req: response(body, req.full_url))


def never() -> FakeHTTPS:
    def fail(req: urllib.request.Request) -> urllib.response.addinfourl:
        raise AssertionError("the statute fetch used the network")

    return FakeHTTPS(fail)


def fetch_code(*args: object, **kwargs: object) -> str:
    with pytest.raises(IngestError) as err:
        fetch_statute(*args, **kwargs)  # type: ignore[arg-type]
    return err.value.code


def test_a_cached_statute_is_read_from_the_cache_without_any_network_call() -> None:
    text = fetch_statute("166.04151", 2026, cache_dir=STATUTES, handlers=[never()])
    assert "(7)(a)1. A municipality must authorize" in text


def test_a_cache_miss_in_offline_mode_raises_fetch_failed(tmp_path: Path) -> None:
    assert fetch_code("166.04151", 2026, cache_dir=tmp_path, offline=True) == (
        "fetch_failed"
    )


def test_a_cache_miss_online_fetches_the_flsenate_statute_page(tmp_path: Path) -> None:
    fake = serve(PAGE)
    fetch_statute("166.04151", 2026, cache_dir=tmp_path, handlers=[fake])
    assert fake.urls == ["https://www.flsenate.gov/Laws/Statutes/2026/166.04151"]


def test_a_cache_miss_online_fetches_once_and_writes_the_cache_file(
    tmp_path: Path,
) -> None:
    fake = serve(PAGE)
    for _ in range(2):
        fetch_statute("166.04151", 2026, cache_dir=tmp_path, handlers=[fake])
    assert len(fake.urls) == 1
    assert (tmp_path / "166.04151-2026.html").read_bytes() == PAGE


def test_a_cache_write_leaves_no_temp_file_behind(tmp_path: Path) -> None:
    fetch_statute("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(PAGE)])
    assert [p.name for p in tmp_path.iterdir()] == ["166.04151-2026.html"]


def test_a_statute_fetch_redirect_is_re_checked_even_with_test_handlers(
    tmp_path: Path,
) -> None:
    away = FakeHTTPS(
        lambda req: response(b"", req.full_url, 302, {"Location": "https://e.com/"})
    )
    plain = urllib.request.HTTPRedirectHandler()
    code = fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[plain, away])
    assert code == "url_not_allowed"
    assert not list(tmp_path.iterdir())


def test_a_final_response_url_off_the_list_is_refused(tmp_path: Path) -> None:
    off = FakeHTTPS(lambda req: response(PAGE, "https://example.com/x"))
    assert fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[off]) == (
        "url_not_allowed"
    )


def test_a_statute_page_over_the_size_cap_is_refused_with_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingest, "MAX_BYTES", 100)
    code = fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(PAGE)])
    assert code == "too_large"


@pytest.mark.parametrize(
    "section",
    [
        "../etc",
        "166.04151/../../x",
        "166.04151\x00",
        "166",
        "1.2.3",
        "\u0661\u0666\u0666.04151",
        "\uff11\uff16\uff16.\uff10\uff14\uff11\uff15\uff11",
    ],
)
def test_a_section_number_outside_the_pattern_is_refused_before_any_path_is_built(
    tmp_path: Path, section: str
) -> None:
    fake = never()
    code = fetch_code(section, 2026, cache_dir=tmp_path, handlers=[fake])
    assert code == "url_not_allowed"
    assert not fake.urls and not list(tmp_path.iterdir())


def test_cache_dir_defaults_to_b2p_data_dir_statutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "statutes").mkdir()
    (tmp_path / "statutes" / "166.04151-2026.html").write_bytes(PAGE)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path))
    assert "(7)(a)1." in fetch_statute("166.04151", 2026, offline=True)


def test_fetched_html_goes_through_html_to_text(tmp_path: Path) -> None:
    text = fetch_statute("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(PAGE)])
    assert "<div" not in text and "(7)(a)1." in text


@pytest.mark.parametrize("year", [True, -1, 0, 1899, 2101, 2026.0])
def test_a_year_that_is_not_a_plain_int_from_1900_to_2100_is_refused(
    tmp_path: Path, year: object
) -> None:
    fake = never()
    code = fetch_code("166.04151", year, cache_dir=tmp_path, handlers=[fake])
    assert code == "url_not_allowed"
    assert not fake.urls and not list(tmp_path.iterdir())


def test_a_fetched_page_that_is_not_utf8_is_refused_and_not_cached(
    tmp_path: Path,
) -> None:
    bad = serve(b"<html>\xff\xfe</html>")
    assert fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[bad]) == (
        "unreadable"
    )
    assert not list(tmp_path.iterdir())


def test_a_fetched_page_without_the_requested_statute_header_raises_fetch_failed(
    tmp_path: Path,
) -> None:
    page = b"<html><body><p>Site maintenance. Please try again later.</p></body></html>"
    code = fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(page)])
    assert code == "fetch_failed"


def test_a_fetched_page_without_the_requested_statute_header_is_not_cached(
    tmp_path: Path,
) -> None:
    page = b"<html><body><p>Site maintenance. Please try again later.</p></body></html>"
    fetch_code("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(page)])
    assert list(tmp_path.iterdir()) == []


def test_a_corrupt_cached_statute_is_fetched_again_and_replaced_when_online(
    tmp_path: Path,
) -> None:
    (tmp_path / "166.04151-2026.html").write_bytes(b"<html><p>Maintenance</p></html>")
    text = fetch_statute("166.04151", 2026, cache_dir=tmp_path, handlers=[serve(PAGE)])
    assert "(7)(a)1." in text
    assert (tmp_path / "166.04151-2026.html").read_bytes() == PAGE


def test_a_corrupt_cached_statute_offline_raises_fetch_failed(tmp_path: Path) -> None:
    (tmp_path / "166.04151-2026.html").write_bytes(b"<html><p>Maintenance</p></html>")
    assert fetch_code("166.04151", 2026, cache_dir=tmp_path, offline=True) == (
        "fetch_failed"
    )


def test_a_cache_path_that_is_a_directory_raises_a_coded_error(tmp_path: Path) -> None:
    (tmp_path / "166.04151-2026.html").mkdir()
    assert fetch_code(
        "166.04151", 2026, cache_dir=tmp_path, handlers=[serve(PAGE)]
    ) == ("fetch_failed")


SITE_CHECK = (
    b'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Florida Statutes'
    b"</title><script>document.cookie='fls_st=9f90268fbe433707eb54f4f215c988fb0cc65138;"
    b" Path=/; Max-Age=3600; SameSite=Lax; Secure';location.replace(location.href);"
    b"</script></head><body><p>Loading Florida Statutes&hellip;</p><noscript>Please "
    b"enable JavaScript to view Florida Statutes.</noscript></body></html>"
)


def test_a_statute_fetch_passes_the_site_check_and_caches_the_real_page(
    tmp_path: Path,
) -> None:
    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        body = PAGE if req.get_header("Cookie") else SITE_CHECK
        return response(body, req.full_url)

    text = fetch_statute(
        "166.04151", 2026, cache_dir=tmp_path, handlers=[FakeHTTPS(reply)]
    )
    assert "166.04151" in text
    assert (tmp_path / "166.04151-2026.html").read_bytes() == PAGE


def test_a_429_is_asked_again_with_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A site's rate limiter (HTTP 429, live test 2026-11-28) is asked again after
    its Retry-After (capped) or the backoff steps; after the last step it says to
    wait and try again."""
    import urllib.error

    from b2p.compiler import ingest

    calls: list[str] = []
    waits: list[float] = []

    def fake(url: str, handlers: object, deadline: float, cookie: object = None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url, 429, "Too Many Requests", {"Retry-After": "60"}, None
            )  # type: ignore[arg-type]
        return b"%PDF-1.4 synthetic", url

    monkeypatch.setattr(ingest, "_download", fake)
    monkeypatch.setattr(ingest, "_sleep", waits.append)
    url = "https://www.flsenate.gov/Session/Bill/2024/328/BillText/er/PDF"
    assert ingest.fetch_url(url) == b"%PDF-1.4 synthetic"
    assert len(calls) == 2 and waits == [ingest.RETRY_429_MAX_S]

    calls.clear()
    waits.clear()

    def always(url: str, handlers: object, deadline: float, cookie: object = None):
        calls.append(url)
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(ingest, "_download", always)
    with pytest.raises(ingest.IngestError, match="still limiting requests"):
        ingest.fetch_url(url)
    assert waits == list(ingest.RETRY_429_WAITS_S)
    assert len(calls) == len(ingest.RETRY_429_WAITS_S) + 1

    calls.clear()
    waits.clear()

    def odd(url: str, handlers: object, deadline: float, cookie: object = None):
        calls.append(url)
        if len(calls) == 1:  # a Retry-After that is not a finite number
            raise urllib.error.HTTPError(
                url, 429, "Too Many Requests", {"Retry-After": "nan"}, None
            )  # type: ignore[arg-type]
        return b"%PDF-1.4 synthetic", url

    monkeypatch.setattr(ingest, "_download", odd)
    assert ingest.fetch_url(url) == b"%PDF-1.4 synthetic"
    assert waits == [ingest.RETRY_429_WAITS_S[0]]
