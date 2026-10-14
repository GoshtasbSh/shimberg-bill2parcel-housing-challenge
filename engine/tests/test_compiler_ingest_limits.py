# These tests check that the compiler ingest stage keeps its error codes and its time
# limits on hostile input: malformed URLs, long whitespace lines, bad Unicode, slow
# HTML and PDFs with many forms. Session 07 made them in the second WP1 fix pass.
import http.client
import io
import socket
import time
import urllib.request
import urllib.response
from pathlib import Path

import pytest
from b2p.compiler import ingest, pdf
from b2p.compiler.ingest import IngestError
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    EncodedStreamObject,
    FloatObject,
    NameObject,
    StreamObject,
)

HOME = "https://www.flsenate.gov/Laws/Statutes/2026/166.04151"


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
    """Answers every https request with the reply function instead of the network."""

    def __init__(self, reply: object) -> None:
        super().__init__()
        self.reply = reply

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        return self.reply(req)  # type: ignore[operator, no-any-return]


def redirect_to(target: str) -> FakeHTTPS:
    return FakeHTTPS(lambda req: response(b"", req.full_url, 302, {"Location": target}))


def url_code(url: str, *handlers: urllib.request.BaseHandler) -> str:
    with pytest.raises(IngestError) as err:
        ingest.ingest_url(url, handlers=handlers)
    return err.value.code


def code_of(call: object, *args: object) -> str:
    with pytest.raises(IngestError) as err:
        call(*args)  # type: ignore[operator]
    return err.value.code


def many_forms_pdf(path: Path, forms: int, size: int) -> Path:
    """Write a one-page PDF whose page draws many distinct form XObjects."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    names = {}
    for n in range(forms):
        form = StreamObject()
        form.set_data(b"%" + b"x" * size + b"\n")
        form.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Form"),
                NameObject("/BBox"): ArrayObject(
                    [FloatObject(0)] * 2 + [FloatObject(9)] * 2
                ),
            }
        )
        names[NameObject(f"/Fm{n}")] = writer._add_object(form)
    content = StreamObject()
    content.set_data(b" ".join(f"/Fm{n} Do".encode() for n in range(forms)))
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject(names)}
    )
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_a_url_with_a_malformed_bracketed_host_is_refused_as_url_not_allowed() -> None:
    assert code_of(ingest.ingest, "https://[::1/x") == "url_not_allowed"


def test_a_redirect_to_a_malformed_bracketed_host_is_refused_as_url_not_allowed() -> (
    None
):
    assert url_code(HOME, redirect_to("https://[::1/x")) == "url_not_allowed"


def test_a_supplied_redirect_handler_with_a_negative_order_never_sends_off_list() -> (
    None
):
    sent: list[str] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        if req.host != "www.flsenate.gov":
            sent.append(req.full_url)
            return response(b"text", req.full_url)
        return response(b"", req.full_url, 302, {"Location": "https://example.com/"})

    early = urllib.request.HTTPRedirectHandler()
    early.handler_order = -10
    assert url_code(HOME, early, FakeHTTPS(reply)) == "url_not_allowed"
    assert sent == []


def test_a_single_line_of_a_million_spaces_and_tabs_is_ingested_in_under_a_second() -> (
    None
):
    text = "x\n" + " \t" * 500_000 + "y"
    start = time.monotonic()
    ingest.ingest_text(text)
    assert time.monotonic() - start < 1.0


def test_a_bill_with_200_thousand_blank_lines_is_ingested_in_under_a_second() -> None:
    text = (
        "Be It Enacted by the Legislature of the State of Florida:\n" + "\n" * 200_000
    )
    start = time.monotonic()
    ingest.ingest_bytes(text.encode(), "pasted.txt")
    assert time.monotonic() - start < 1.0


def test_an_enrolled_line_among_blank_and_whitespace_lines_is_still_found() -> None:
    for text in (
        "x\n\n \t\n  ENROLLED \t\n\n y",
        "x\r\nENROLLED\r\n",
        "x\n\n\nENROLLED",
    ):
        assert ingest.detect_metadata(text, "bill").version == "er", repr(text)
    assert ingest.detect_metadata("x\nNOT ENROLLED\n", "bill").version != "er"


def test_pasted_text_with_a_lone_surrogate_is_refused_with_code_unreadable() -> None:
    assert code_of(ingest.ingest_text, "abc\ud800") == "unreadable"


def test_text_made_only_of_nul_bytes_is_refused_with_code_empty() -> None:
    assert code_of(ingest.ingest_text, "\x00" * 100) == "empty"


def test_html_that_parses_past_the_time_budget_is_refused_as_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "HTML_BUDGET_S", 0.2)
    start = time.monotonic()
    assert (
        code_of(ingest.ingest_text, "<html>" + "<" * (ingest.MAX_BYTES - 6))
        == "unreadable"
    )
    assert time.monotonic() - start < 5.0


def test_form_sizes_stop_being_decoded_once_the_page_is_over_the_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pdf, "PDF_MAX_PAGE_CONTENT", 1500)
    path = many_forms_pdf(tmp_path / "forms.pdf", forms=20, size=1000)
    decoded: list[int] = []
    for cls in (DecodedStreamObject, EncodedStreamObject):
        real = cls.get_data

        def counting(self: StreamObject, real: object = real) -> bytes:
            data: bytes = real(self)  # type: ignore[operator]
            decoded.append(len(data))
            return data

        monkeypatch.setattr(cls, "get_data", counting)
    assert code_of(pdf.pdf_text, path) == "too_large"
    assert len(decoded) <= 3


def test_form_sizes_stop_when_the_pdf_time_budget_runs_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = many_forms_pdf(tmp_path / "forms.pdf", forms=5, size=10)
    reader = pdf.PdfReader(str(path))
    ticks = iter(range(0, 10_000, 100))
    monkeypatch.setattr(pdf, "_clock", lambda: float(next(ticks)))
    with pytest.raises(IngestError) as err:
        pdf._forms_size(reader.pages[0], 10**9, pdf._clock())
    assert err.value.code == "unreadable"


def test_the_ingest_size_limit_is_50_mb() -> None:
    assert ingest.MAX_BYTES == 50 * 1024 * 1024
