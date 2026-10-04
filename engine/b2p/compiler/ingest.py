"""This module reads a bill or statute from pasted text, a file, a PDF or a Florida URL.

It enforces size, page and time limits, drops struck HTML text and detects metadata.
Session 07 made it as the first stage of the bill compiler.
"""

import datetime as dt
import hashlib
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from html.parser import HTMLParser
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO, Literal

from pydantic import BaseModel
from pypdf import PdfReader
from pypdf.errors import PyPdfError

Format = Literal["bill", "statute"]

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 400
# OCR limits are design limits chosen in Session 07, not sourced figures.
OCR_DPI = 300
OCR_MAX_PAGES = 50
OCR_PAGE_TIMEOUT_S = 60
OCR_BUDGET_S = 600
MIN_TEXT_CHARS_PER_PAGE = 20
STRUCK_WARNING = "struck_text_undetectable"
ALLOWED_HOSTS = frozenset(
    {"www.flsenate.gov", "flsenate.gov", "www.leg.state.fl.us", "leg.state.fl.us"}
)
FETCH_TIMEOUT_S = 30
_CHUNK = 65536
_PDF_ERRORS = (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError)
_clock = time.monotonic


class IngestError(Exception):
    """An input that cannot be read, with a short code the screen maps to a message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class BillMetadata(BaseModel):
    title: str | None = None
    bill_number: str | None = None
    session_year: int | None = None
    status: Literal["filed", "passed", "enrolled", "enacted", "repealed"] | None = None
    effective_date: dt.date | None = None
    sunset_date: dt.date | None = None
    applies_to: Literal["state", "county", "municipality"] | None = None
    amended_sections: list[str] = []
    created_sections: list[str] = []
    version: Literal["filed", "c1", "c2", "er"] | None = None


class BillText(BaseModel):
    text: str
    format: Format
    source: str
    sha256: str
    metadata: BillMetadata
    warnings: list[str] = []


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_size(size: int, what: str) -> None:
    if size > MAX_BYTES:
        raise IngestError("too_large", f"{what} is over the {MAX_BYTES} byte limit")


def _bill_text(text: str, source: str, digest: str) -> BillText:
    if not text.strip():
        raise IngestError("empty", f"{source} holds no text")
    fmt = detect_format(text)
    meta = detect_metadata(text, fmt)
    return BillText(text=text, format=fmt, source=source, sha256=digest, metadata=meta)


_HTML_START = re.compile(r"\s*<(!doctype html|html)", re.IGNORECASE)
_BLOCK_TAGS = {"div", "p", "br", "tr", "li", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}
_DROP_TAGS = {"script", "style", "sup", "s", "strike", "del"}


class _TextParser(HTMLParser):
    """Collects visible text, dropping struck text and footnote markers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.dropping = 0
        self.in_pre = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_TAGS:
            self.dropping += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        self.in_pre += tag == "pre"

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_TAGS:
            self.dropping = max(0, self.dropping - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "pre":
            self.in_pre = max(0, self.in_pre - 1)

    def handle_data(self, data: str) -> None:
        if not self.dropping:
            self.parts.append(data if self.in_pre else re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    """Turn HTML into lines of text without struck text, scripts or footnote markers."""
    parser = _TextParser()
    parser.feed(html)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def ingest_text(text: str, source: str = "pasted") -> BillText:
    """Read pasted text after checking its UTF-8 size."""
    data = text.encode("utf-8")
    _check_size(len(data), source)
    return _bill_text(text, source, _sha(data))


def ingest_bytes(data: bytes, source: str) -> BillText:
    """Read raw bytes, choosing PDF or text by content rather than by name."""
    _check_size(len(data), source)
    if not data.strip():
        raise IngestError("empty", f"{source} holds no text")
    if data.startswith(b"%PDF-"):
        with tempfile.TemporaryDirectory(prefix="b2p-pdf-") as tmp:
            path = Path(tmp) / "input.pdf"
            path.write_bytes(data)
            return ingest_pdf(path).model_copy(update={"source": source})
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IngestError("unreadable", f"{source} is not UTF-8 text or a PDF") from exc
    if _HTML_START.match(text):
        text = html_to_text(text)
    return _bill_text(text, source, _sha(data))


def _pdf_reader(path: Path) -> tuple[PdfReader, int]:
    """Open a PDF after a size check, then check its page count before reading pages."""
    _check_size(path.stat().st_size, str(path))
    try:
        reader = PdfReader(path)
        pages = len(reader.pages)
    except _PDF_ERRORS as exc:
        raise IngestError("unreadable", f"{path.name} is not a readable PDF") from exc
    if pages > MAX_PAGES:
        raise IngestError("too_many_pages", f"{path.name} is over {MAX_PAGES} pages")
    return reader, pages


def pdf_text(path: Path) -> str:
    """Extract the text layer of a PDF after checking its size and page count."""
    return _extract(_pdf_reader(path)[0], path)


def _extract(reader: PdfReader, path: Path) -> str:
    try:
        return "\n".join(page.extract_text() for page in reader.pages)
    except _PDF_ERRORS as exc:
        raise IngestError("unreadable", f"{path.name} is not a readable PDF") from exc


def _run(args: list[str]) -> bytes:
    try:
        done = subprocess.run(  # noqa: S603 - absolute tool path, list args, no shell
            args,
            shell=False,
            timeout=OCR_PAGE_TIMEOUT_S,
            check=True,
            capture_output=True,
        )
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as exc:
        raise IngestError("unreadable", "OCR could not read this PDF") from exc
    return done.stdout


def ocr_pdf(path: Path) -> str:
    """Read a scanned PDF one page at a time with pdftoppm and tesseract."""
    _, pages = _pdf_reader(path)
    if pages > OCR_MAX_PAGES:
        raise IngestError("too_many_pages", f"OCR reads at most {OCR_MAX_PAGES} pages")
    pdftoppm, tesseract = shutil.which("pdftoppm"), shutil.which("tesseract")
    if not pdftoppm or not tesseract:
        raise IngestError("ocr_unavailable", "no text layer and no OCR tools")
    start = _clock()
    texts: list[str] = []
    with tempfile.TemporaryDirectory(prefix="b2p-ocr-") as tmp:
        prefix = Path(tmp) / "page"
        for n in range(1, pages + 1):
            if _clock() - start > OCR_BUDGET_S:
                raise IngestError("unreadable", f"OCR ran past {OCR_BUDGET_S} s")
            page = ["-f", str(n), "-l", str(n)]
            _run([pdftoppm, "-r", str(OCR_DPI), "-png", *page, str(path), str(prefix)])
            for png in sorted(Path(tmp).glob("page*.png")):
                text = _run([tesseract, str(png), "stdout"])
                texts.append(text.decode("utf-8", "replace"))
                png.unlink()
    return "\n".join(texts)


def ingest_pdf(path: Path) -> BillText:
    """Read a PDF bill through its text layer, falling back to OCR when it has none."""
    reader, pages = _pdf_reader(path)
    text = _extract(reader, path)
    if len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE * pages:
        text = ocr_pdf(path)
    result = _bill_text(text, str(path), _sha(path.read_bytes()))
    if result.format == "bill" and result.metadata.amended_sections:
        result.warnings.append(STRUCK_WARNING)
    return result


def ingest(
    source: str | Path, *, handlers: Sequence[urllib.request.BaseHandler] = ()
) -> BillText:
    """Read a Florida URL or a local file, checking a file's size before reading it."""
    if isinstance(source, str) and "://" in source:
        return ingest_url(source, handlers=handlers)
    path = Path(source)
    _check_size(path.stat().st_size, str(path))
    data = path.read_bytes()
    if data.startswith(b"%PDF-"):
        return ingest_pdf(path)
    return ingest_bytes(data, str(path))


def check_url(url: str) -> None:
    """Allow only https URLs on the Florida legislative hosts, with no port or user."""
    try:
        parts = urllib.parse.urlsplit(url)
        bad = parts.port is not None or parts.username or parts.password
    except ValueError:
        bad = True
    if bad or parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise IngestError("url_not_allowed", f"{url} is not an allowed Florida URL")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """Re-checks every redirect target against the allowed hosts."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener(
    handlers: Sequence[urllib.request.BaseHandler] = (),
) -> urllib.request.OpenerDirector:
    """Build an opener that always re-checks redirects; handlers are only added."""
    return urllib.request.build_opener(_CheckedRedirect(), *handlers)


def ingest_url(
    url: str, *, handlers: Sequence[urllib.request.BaseHandler] = ()
) -> BillText:
    """Fetch an allowed URL with a timeout and a size cap, then read it by content."""
    check_url(url)
    try:
        with build_opener(handlers).open(url, timeout=FETCH_TIMEOUT_S) as resp:
            check_url(resp.geturl())
            data = b""
            while len(data) <= MAX_BYTES and (chunk := resp.read(_CHUNK)):
                data += chunk
    except (urllib.error.URLError, HTTPException, OSError, ValueError) as exc:
        status = getattr(exc, "code", None)
        why = f"HTTP {status}" if status else type(exc).__name__
        raise IngestError("fetch_failed", f"could not fetch {url} ({why})") from exc
    return ingest_bytes(data, url)


_MONTH = (
    r"((?:January|February|March|April|May|June|July|August|September|October"
    r"|November|December) \d{1,2}, \d{4})"
)
_EFFECTIVE = re.compile(r"(?:takes? effect|effective)(?: on)? " + _MONTH)
_SUNSET = re.compile(
    r"(?:This (act|section|subsection|paragraph|subparagraph) )?"
    r"(?:expires|is repealed)(?: on| effective)? " + _MONTH
)
_UNIT_RANK = ["act", "section", "subsection", "paragraph", "subparagraph", None]
_HEADER = re.compile(r"^\s*(\d{1,3}\.\d{2,5})\s+(.+?)\.\s*(?:-|\u2014)", re.MULTILINE)
_PAGE_LINE = re.compile(
    r"^\s*(ENROLLED|CODING:.*|Page \d+ of \d+|[a-z]{2}\d+ -\d+-\w+|F L O R I D A.*"
    r"|.*\d{4} Legislature)\s*$"
)
_SECTION_NUM = re.compile(r"\b\d{1,3}\.\d{2,5}\b")
_INSTRUCTION = r"Section \d+\.(?!\d)\s+((?:(?!Section \d+\.(?!\d)).){0,600}?)"
_BILL_MARK = re.compile(r"Be It Enacted|^\s*\d*\s*Section \d+\.(?!\d)", re.MULTILINE)


def detect_format(text: str) -> Format:
    """Call text a bill when it has an enacting clause or bill section headers."""
    return "bill" if _BILL_MARK.search(text) else "statute"


def _flat_bill(text: str) -> str:
    """Join bill text into one line without page headers or the line-number column."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not _PAGE_LINE.match(ln)]
    trailing = sum(bool(re.search(r"\s\d+\s*$", ln)) for ln in lines)
    leading = sum(bool(re.match(r"\s*\d+\s", ln)) for ln in lines)
    if trailing > len(lines) / 2:
        lines = [re.sub(r"\s\d+\s*$", "", ln) for ln in lines]
    elif leading > len(lines) / 2:
        lines = [re.sub(r"^\s*\d+(\s|$)", "", ln) for ln in lines]
    return " ".join(" ".join(lines).split())


def _day(found: re.Match[str] | None) -> dt.date | None:
    if found is None:
        return None
    return dt.datetime.strptime(found.group(found.lastindex or 0), "%B %d, %Y").date()


def _sunset(flat: str) -> dt.date | None:
    """Pick the sunset of the widest unit, so a subsection beats a subparagraph."""
    found = list(_SUNSET.finditer(flat))
    return _day(min(found, key=lambda m: _UNIT_RANK.index(m.group(1)), default=None))


def _sections(flat: str, verb: str) -> list[str]:
    found: list[str] = []
    for match in re.finditer(_INSTRUCTION + rf"(?:is|are) {verb} to read:", flat):
        found += [n for n in _SECTION_NUM.findall(match.group(1)) if n not in found]
    return found


def detect_metadata(text: str, fmt: Format) -> BillMetadata:
    """Detect what the text says about itself; anything not found stays None."""
    flat = _flat_bill(text) if fmt == "bill" else " ".join(text.split())
    meta = BillMetadata(effective_date=_day(_EFFECTIVE.search(flat)))
    meta.sunset_date = _sunset(flat)
    if fmt == "statute":
        header = _HEADER.search(text)
        if header:
            meta.title, meta.amended_sections = header.group(2), [header.group(1)]
            meta.applies_to = "state"
        return meta
    title = re.search(r"\b(An act relating to [^;]+);", flat)
    meta.title = title.group(1) if title else None
    number = re.search(r"\b((?:CS/)*(?:HB|SB)) (\d+)\b", text)
    if number:
        meta.bill_number = f"{number.group(1)} {number.group(2)}"
    year = re.search(r"\b(\d{4}) Legislature\b", text)
    meta.session_year = int(year.group(1)) if year else None
    if re.search(r"^\s*ENROLLED\s*$", text, re.MULTILINE):
        meta.version, meta.status = "er", "enrolled"
    elif number:
        meta.version = ("filed", "c1", "c2")[min(number.group(1).count("CS/"), 2)]
        meta.status = "filed" if meta.version == "filed" else None
    meta.amended_sections = _sections(flat, "amended")
    meta.created_sections = _sections(flat, "created")
    if meta.amended_sections or meta.created_sections:
        meta.applies_to = "state"
    return meta
