"""This module reads a bill or statute from pasted text, a file, a PDF or a Florida URL.

It enforces size and time limits, hands PDFs to pdf.py, drops struck HTML text
and detects metadata.
Session 07 made it, the first stage of the bill compiler.
"""

import datetime as dt
import hashlib
import math
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from b2p import states
from b2p.compiler.billcheck import BillCheck as BillCheck  # re-exported (b2p.public)
from b2p.compiler.billcheck import check as bill_check
from b2p.transport import BadRedirect, DownloadError, Guard, open_url, wire_budget

Format = Literal["bill", "statute"]

MAX_BYTES = 50 * 1024 * 1024
# A design limit: a real statute page parses in well under a second.
HTML_BUDGET_S = 10
STRUCK_WARNING = "struck_text_undetectable"
# The bill hosts of the state pack active at import (states/<id>.yaml bill_hosts;
# Florida: flsenate.gov and leg.state.fl.us). Session V06 WP2 moved the list there;
# check_url reads the active pack itself.
ALLOWED_HOSTS = frozenset(states.active().bill_hosts)
FETCH_TIMEOUT_S = 30
FETCH_TOTAL_S = 120
_CHUNK = 65536
# A scheme of two or more letters, so a Windows drive letter is not a URL.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")
# HTML and URL budgets use this clock; PDF and OCR budgets use pdf._clock, so a test
# that fakes time patches the module whose budget it drives.
_clock = time.monotonic
# The flsenate.gov script check page (seen 2026-10-11) is about 380 bytes; its
# script sets fls_st and reloads. Only a short body with both parts counts.
_SITE_CHECK_MAX = 4096
_SITE_CHECK = re.compile(
    rb"<script>document\.cookie='fls_st=([^';]{0,256})[^']{0,256}';"
    rb"location\.replace\(location\.href\);</script>"
)
_SITE_CHECK_VALUE = re.compile(rb"[A-Za-z0-9]{1,128}")


class IngestError(Exception):
    """An input that cannot be read, with a short code the screen maps to a message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class BillMetadata(BaseModel):
    """What a bill or statute says about itself; fields not found stay None or empty.

    effective_date is the one date the whole act takes effect: None when the text
    states none, or when its sections take effect on different days (HB 399, 2026:
    Sections 1-3 and 6-8 on January 1, 2027, the rest upon becoming a law). Then
    section_effective lists each bill section's own date, ISO or "upon becoming a
    law" (fix round 1, 2026-11-30); it is empty when no section names its own date.
    sunset_scope names the statute section a sunset covers ("s. 163.31803"); None
    means the sunset ends the whole act (or the text names no sunset).
    """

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
    section_effective: dict[str, str] = {}
    sunset_scope: str | None = None


class BillText(BaseModel):
    """The text read from one input, with its format, source, hash and metadata."""

    text: str
    format: Format
    source: str
    sha256: str
    metadata: BillMetadata
    warnings: list[str] = []
    # Step 2 E: is it a bill, a statute or neither, and which state it names.
    check: BillCheck | None = None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _label(source: str) -> str:
    """Name an input in a message by its URL or file name, never a local folder."""
    return source if "://" in source else Path(source).name


def check_size(size: int, what: str) -> None:
    """Refuse a size over MAX_BYTES; pdf.py uses it too."""
    if size > MAX_BYTES:
        raise IngestError("too_large", f"{what} is over the {MAX_BYTES} byte limit")


def _bill_text(text: str, source: str, digest: str) -> BillText:
    if not any(c.isprintable() and not c.isspace() for c in text):
        raise IngestError("empty", f"{_label(source)} holds no text")
    fmt = detect_format(text)
    meta = detect_metadata(text, fmt)
    found = bill_check(
        text,
        number_column(_content_lines(text)) is not None,
        states.active().name,
    )
    result = BillText(
        text=text,
        format=fmt,
        source=source,
        sha256=digest,
        metadata=meta,
        check=found,
    )
    unit = _sunset_unit(" ".join(text.split()), fmt) if fmt == "statute" else None
    if unit in _PART_UNITS:
        # A statute's sunset may cover only part of the section; say which part.
        result.warnings.append(f"sunset_applies_to_{unit}")
    return result


HTML_START = re.compile(r"[\s\ufeff]*<(!doctype html|html)", re.IGNORECASE)
_BLOCK_TAGS = {"div", "p", "br", "tr", "li", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}
# Known limits: every <sup> is dropped (so "1<sup>st</sup>" loses "st"), struck text
# made by CSS line-through is kept, and an unclosed <s> makes the page unreadable.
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
    parser, start = _TextParser(), _clock()
    for at in range(0, len(html), _CHUNK):
        if _clock() - start > HTML_BUDGET_S:
            raise IngestError("unreadable", f"the HTML took over {HTML_BUDGET_S} s")
        parser.feed(html[at : at + _CHUNK])
    parser.close()
    if parser.dropping:
        raise IngestError("unreadable", "struck text in the HTML is never closed")
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def ingest_text(text: str, source: str = "pasted") -> BillText:
    """Read pasted text after checking its UTF-8 size."""
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise IngestError("unreadable", "the pasted text is not valid Unicode") from exc
    check_size(len(data), _label(source))
    if HTML_START.match(text):
        text = html_to_text(text)
    return _bill_text(text, source, _sha(data))


def ingest_bytes(data: bytes, source: str) -> BillText:
    """Read raw bytes, choosing PDF or text by content rather than by name."""
    check_size(len(data), _label(source))
    if not data.strip():
        raise IngestError("empty", f"{_label(source)} holds no text")
    if data.startswith(b"%PDF-"):
        return _pdf_bill(data, source)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestError(
            "unreadable", f"{_label(source)} is not UTF-8 or a PDF"
        ) from exc
    if HTML_START.match(text):
        text = html_to_text(text)
    return _bill_text(text, source, _sha(data))


def _file_size(path: Path) -> int:
    """Return the size of a regular file, refusing missing paths and special files."""
    try:
        info = path.stat()
    except (OSError, ValueError) as exc:  # ValueError: a NUL byte in the path
        raise IngestError("unreadable", f"{path.name} could not be read") from exc
    if not stat.S_ISREG(info.st_mode):
        raise IngestError("unreadable", f"{path.name} is not a regular file")
    check_size(info.st_size, path.name)
    return info.st_size


def read_file(path: Path) -> bytes:
    """Read a regular file, never more than the size cap plus one byte."""
    _file_size(path)
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise IngestError("unreadable", f"{path.name} could not be read") from exc
    check_size(len(data), path.name)
    return data


def ingest_pdf(path: Path) -> BillText:
    """Read a PDF bill through its text layer, falling back to OCR when it has none."""
    return _pdf_bill(read_file(path), str(path))


def _pdf_bill(data: bytes, source: str) -> BillText:
    """Parse, hash and, when needed, OCR the same bytes (see pdf.py)."""
    # pdf.py imports this module, so it is imported here rather than at the top.
    from b2p.compiler.pdf import pdf_bill_text

    text = pdf_bill_text(data, _label(source))
    result = _bill_text(text, source, _sha(data))
    if result.format == "bill" and result.metadata.amended_sections:
        result.warnings.append(STRUCK_WARNING)
    return result


def ingest(
    source: str | Path, *, handlers: Sequence[urllib.request.BaseHandler] = ()
) -> BillText:
    """Read a Florida URL or a local file, checking a file's size before reading it."""
    if isinstance(source, str) and _SCHEME.match(source) and not Path(source).exists():
        return ingest_url(source, handlers=handlers)
    path = Path(source)
    data = read_file(path)
    return ingest_bytes(data, str(path))


def check_url(url: str) -> None:
    """Allow only https URLs on the state pack's bill hosts, with no port or user."""
    pack = states.active()
    hosts = ", ".join(pack.bill_hosts)
    refused = IngestError(
        "url_not_allowed",
        f"{url!r} is not an allowed {pack.name} URL: use an https:// address on "
        f"{hosts}, or paste the bill text",
    )
    if not url.isprintable() or " " in url:
        raise refused
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError as exc:  # for example a bracketed host that is never closed
        raise refused from exc
    # No ":" or "@" in the host part rules out any port, even an empty one, and users.
    if ":" in parts.netloc or "@" in parts.netloc:
        raise refused
    if parts.scheme != "https" or host not in pack.bill_hosts:
        raise refused


def ingest_url(
    url: str, *, handlers: Sequence[urllib.request.BaseHandler] = ()
) -> BillText:
    """Fetch an allowed URL with a timeout and a size cap, then read it by content."""
    return ingest_bytes(fetch_url(url, handlers=handlers), url)


# flsenate.gov answers 403 to Python's default agent (Python-urllib/3.x), so a bill
# fetch names itself, as the data downloads do (lead walk 2026-11-23).
FETCH_HEADERS = {"User-Agent": "bill2parcel-b2p"}


def _download(
    url: str,
    handlers: Sequence[urllib.request.BaseHandler],
    deadline: float,
    cookie: str | None = None,
) -> tuple[bytes, str]:
    """Read one response body through the transport guard (ARCH-6) under the size cap
    and the shared deadline. check_url is the host policy on url and every redirect
    hop; a cookie goes on the first request only, never across a redirect."""
    data = bytearray()
    guard = Guard(url, time.monotonic() + FETCH_TOTAL_S, wire_budget(MAX_BYTES))
    try:
        with open_url(
            url,
            FETCH_HEADERS,
            False,
            FETCH_TIMEOUT_S,
            guard,
            policy=check_url,
            handlers=handlers,
            first_hop_headers=None if cookie is None else {"Cookie": cookie},
        ) as resp:
            final = resp.geturl()
            check_url(final)
            # read1 returns as soon as any bytes arrive, so a slow drip still
            # reaches the deadline check after every packet.
            while len(data) <= MAX_BYTES and _clock() <= deadline:
                if not (chunk := resp.read1(_CHUNK)):
                    break
                data += chunk
            if _clock() > deadline:
                raise IngestError("fetch_failed", f"{url} took over {FETCH_TOTAL_S} s")
    finally:
        guard.close()
    return bytes(data), final


def _site_check_cookie(data: bytes, url: str) -> str | None:
    """Return the fls_st cookie when the body is the flsenate.gov script check page.

    First seen on 2026-10-11: flsenate.gov sometimes answers with a short page whose
    script sets one cookie and reloads; a browser then gets the real page.
    """
    if len(data) > _SITE_CHECK_MAX or not (found := _SITE_CHECK.search(data)):
        return None
    value = found.group(1)
    if not _SITE_CHECK_VALUE.fullmatch(value):
        raise IngestError(
            "fetch_failed", f"{url} answered with an unreadable site check"
        )
    return "fls_st=" + value.decode("ascii")


RETRY_429_MAX_S = 15.0  # the longest Retry-After wait honoured per retry
# Waits before each retry after a 429 with no readable Retry-After (live test
# 2026-11-28: flsenate.gov's limiter answered 429 in bursts, 200 seconds later).
RETRY_429_WAITS_S = (2.0, 5.0, 10.0, 15.0)
_sleep = time.sleep


def _download_once_more_on_429(
    url: str, handlers: Sequence[urllib.request.BaseHandler], deadline: float
) -> tuple[bytes, str]:
    """_download, asking again after a 429 (a site's rate limiter) up to
    len(RETRY_429_WAITS_S) times. Each wait is the Retry-After seconds (capped at
    RETRY_429_MAX_S) or the next RETRY_429_WAITS_S step, while the deadline allows;
    the last 429 is raised as it came."""
    for step in (*RETRY_429_WAITS_S, None):
        try:
            return _download(url, handlers, deadline)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or step is None:
                raise
            try:
                told = exc.headers.get("Retry-After") if exc.headers else None
                wait = step if told is None else float(told)
            except (TypeError, ValueError):
                wait = step
            if not math.isfinite(wait):  # Retry-After: nan or inf
                wait = step
            wait = min(max(wait, 0.0), RETRY_429_MAX_S)
            if _clock() + wait >= deadline:
                raise
            _sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover


def fetch_url(
    url: str, *, handlers: Sequence[urllib.request.BaseHandler] = ()
) -> bytes:
    """Fetch the raw body of an allowed URL with a timeout and a size cap.

    When flsenate.gov answers with its script check page, the fetch honors that
    one cookie and asks the same checked URL once more.
    """
    check_url(url)
    deadline = _clock() + FETCH_TOTAL_S
    try:
        data, final = _download_once_more_on_429(url, handlers, deadline)
        if (cookie := _site_check_cookie(data, url)) is not None:
            # final passed check_url inside _download.
            data, _ = _download(final, handlers, deadline, cookie)
            if _site_check_cookie(data, url) is not None:
                raise IngestError(
                    "fetch_failed",
                    f"{url} answered twice with its site check page "
                    "(Please enable JavaScript); try again later or paste the text",
                )
    except BadRedirect as exc:
        raise IngestError("url_not_allowed", "a redirect URL is malformed") from exc
    except (
        urllib.error.URLError,
        HTTPException,
        OSError,
        ValueError,
        DownloadError,
    ) as exc:
        status = getattr(exc, "code", None)
        why = f"HTTP {status}" if status else type(exc).__name__
        if status == 429:
            why += (
                ": the site is still limiting requests after "
                f"{len(RETRY_429_WAITS_S)} retries; wait a minute and fetch again, "
                "or upload the bill PDF"
            )
        raise IngestError("fetch_failed", f"could not fetch {url} ({why})") from exc
    check_size(len(data), url)
    return data


_MONTH = (
    r"((?:January|February|March|April|May|June|July|August|September|October"
    r"|November|December) \d{1,2}, \d{4})"
)
_EFFECTIVE = re.compile(r"(?:takes? effect|effective)(?: on)? " + _MONTH)
_ACT_EFFECTIVE = re.compile(
    r"This act (?:shall )?(?:takes? effect|is effective)(?: on)? " + _MONTH
)
_SUNSET = re.compile(
    r"(?:This (act|section|subsection|paragraph|subparagraph) "
    r"(?:expires|is repealed)|(?<!is )expires)(?: on| effective)? " + _MONTH
)
# Units from widest to narrowest; a bare "expires" names no unit and ranks last.
_UNIT_RANK = ("act", "section", "subsection", "paragraph", "subparagraph")
_BILL_UNITS = frozenset({"act", "section", "subsection"})
_PART_UNITS = frozenset({"subsection", "paragraph", "subparagraph"})
# Line-anchored patterns use [ \t]* so they cannot run across newlines and backtrack.
STATUTE_HEADER = re.compile(
    r"^[ \t]*(\d{1,3}\.\d{2,5})[ \t]+(.+?)\.\s*(?:-|\u2014)", re.MULTILINE
)
# Matched against a stripped line, so no leading or trailing \s run can backtrack.
PAGE_LINE = re.compile(
    r"ENROLLED|CODING:.*|Page \d+ of \d+|[a-z]{2}\d+ -\d+-\w+|F L O R I D A.*"
    r"|.*\d{4} Legislature|\d{4} Legislature (?:CS for )*[HS]B \d+.*"
    r"|Florida Senate - \d{4} .*|\d{1,3}-\d{5}[A-Z]?-\d{2} \d+_*|\d{8}er"
)
_SECTION_NUM = re.compile(r"\b\d{1,3}\.\d{2,5}\b")
_INSTRUCTION = r"Section \d+\.(?!\d)\s+((?:(?!Section \d+\.(?!\d)).){0,600}?)"
_BILL_MARK = re.compile(
    r"Be It Enacted|^[ \t]*(?:\d+[ \t]+)?Section \d+\.(?!\d)|\b(?:CS/)*(?:HB|SB) \d+\b"
    r"|A bill to be entitled|An act relating to",
    re.MULTILINE,
)
# Parentheses may hold a semicolon; an inner group cannot cross another parenthesis.
_TITLE = re.compile(r"(An act relating to (?:[^;(]|\([^()]*\))+);")
_TITLE_WINDOW = 2000
_BILL_NUMBER = re.compile(r"\b((?:CS/)*(?:HB|SB)) (\d+)\b")
# The House writes a committee substitute as "CS/CS/HB 1", the Senate as
# "CS for CS for SB 1"; the Senate prefix is read only just before the number
# found, so the whole-text scan stays the fast one above.
_SENATE_CS = re.compile(r"(?:CS for )+\Z")
_SENATE_CS_WINDOW = 64
# Header years, tried in this order: "2026 Legislature" (enrolled and engrossed),
# "Florida Senate - 2025" (Senate filed and CS), then the rest of the House header
# line after the bill number, as in "CS/HB 1389  2026". Separate searches keep the
# literal prefilters fast; the House check only reads the bill number's own line.
_LEGISLATURE_YEAR = re.compile(r"\b(\d{4}) Legislature\b")
_SENATE_YEAR = re.compile(r"Florida Senate - (\d{4})\b")
# [^\S\n] is \s without the newline, so a run of blank lines cannot backtrack.
_ENROLLED = re.compile(r"^[^\S\n]*ENROLLED[^\S\n]*$", re.MULTILINE)
_HOUSE_YEAR = re.compile(r"(?:, Engrossed \d+)?[ \t]+(\d{4})[ \t]*$", re.MULTILINE)
# Fix round 1 (HB 399, 2026-11-30). A bill section starts "Section 4." in the flat
# text; only numbers counting up from 1 count, so a cited "Section 5." inside statute
# words is not a new section.
_BILL_SECTION = re.compile(r"Section (\d{1,3})\.(?!\d)\s+")
# A section's own date opens it: "Section 1. Effective January 1, 2027, subsection".
_OWN_EFFECTIVE = re.compile(
    r"(?:Except as otherwise expressly provided in this act, )?Effective " + _MONTH
)
# The act's default date, for every section without its own: "Except as otherwise
# expressly provided in this act, this act shall take effect upon becoming a law."
_ACT_DEFAULT = re.compile(
    r"\b[Tt]his act (?:shall )?(?:takes? effect|is effective)(?: on)? "
    r"(?:(upon becoming (?:a )?law)|" + _MONTH + ")"
)
UPON_LAW = "upon becoming a law"
# A statute header in flat bill text, "163.31803 Large destination resorts.-".
_FLAT_HEADER = re.compile(
    r"(?<![\d.])(\d{1,3}\.\d{2,5}) [A-Z][^.\u2014]{0,200}?\.\s?(?:\u2014|-)"
)
_INSTRUCTION_WINDOW = 400


def number_column(lines: list[str]) -> str | None:
    """Say whether most lines carry a line number at their end, their start, or none."""
    if sum(bool(re.search(r"\s\d+\s*$", ln)) for ln in lines) > len(lines) / 2:
        return "trailing"
    if sum(bool(re.match(r"\s*\d+\s", ln)) for ln in lines) > len(lines) / 2:
        return "leading"
    return None


def _content_lines(text: str) -> list[str]:
    """Keep the non-blank lines that are not page headers or footers."""
    return [
        ln
        for ln in text.splitlines()
        if ln.strip() and not PAGE_LINE.fullmatch(ln.strip())
    ]


def detect_format(text: str) -> Format:
    """Call text a bill when it has a line-number column or any bill marker.

    A text whose first line is a statute header stays a statute even when its
    body or History cites a bill number.
    """
    lines = _content_lines(text)
    if number_column(lines):
        return "bill"
    if lines and STATUTE_HEADER.match(lines[0]):
        return "statute"
    return "bill" if _BILL_MARK.search(text) else "statute"


def _flat_bill(text: str) -> str:
    """Join bill text into one line without page headers or the line-number column."""
    lines = _content_lines(text)
    column = number_column(lines)
    if column == "trailing":
        lines = [re.sub(r"\s\d+\s*$", "", ln) for ln in lines]
    elif column == "leading":
        lines = [re.sub(r"^\s*\d+(\s|$)", "", ln) for ln in lines]
    return " ".join(" ".join(lines).split())


def _day(found: re.Match[str] | None) -> dt.date | None:
    """Turn the last group of a date match into a date, or None."""
    if found is None:
        return None
    try:
        day = dt.datetime.strptime(found.group(found.lastindex or 0), "%B %d, %Y")
    except ValueError:
        return None
    return day.date()


def _effective(flat: str) -> dt.date | None:
    """Prefer the last "This act takes effect" date, else the first effective date."""
    acts = list(_ACT_EFFECTIVE.finditer(flat))
    return _day(acts[-1] if acts else _EFFECTIVE.search(flat))


def _sunset_match(flat: str, fmt: Format) -> re.Match[str] | None:
    """Pick the sunset of the widest unit; a bill ignores paragraph-level expiries."""
    found = list(_SUNSET.finditer(flat))
    if fmt == "bill":
        found = [m for m in found if m.group(1) in _BILL_UNITS]
    return min(found, key=lambda m: _rank(m.group(1)), default=None)


def _rank(unit: str | None) -> int:
    """Rank a sunset unit from widest (0) to a bare expiry (last)."""
    return _UNIT_RANK.index(unit) if unit else len(_UNIT_RANK)


def _sunset_unit(flat: str, fmt: Format) -> str | None:
    """Name the unit the chosen sunset covers, such as subsection, or None."""
    found = _sunset_match(flat, fmt)
    return found.group(1) if found else None


def _sections(flat: str, verb: str) -> list[str]:
    """List section numbers named in instructions that use the given verb. The whole
    instruction is read, as "is added to section 163.3194, Florida Statutes, to read"
    names the section after the verb."""
    found: dict[str, None] = {}
    for match in re.finditer(_INSTRUCTION + rf"(?:is|are) {verb},? to read:", flat):
        found.update(dict.fromkeys(_SECTION_NUM.findall(match.group(0))))
    return list(found)


# HB 399 (2026) Sections 3 and 6: "paragraph (j) is added to subsection (2) of section
# 163.31777, Florida Statutes, to read:" adds to a section without "amended".
_AMENDED = (
    r"(?:(?:reenacted and )?amended|added to that section|added to "
    r"(?:(?:sub)?(?:section|paragraph) \([0-9A-Za-z]{1,4}\) of ){0,3}"
    r"section \d{1,3}\.\d{2,5}, Florida Statutes)"
)


def _bill_sections(flat: str) -> list[tuple[str, int, int, int]]:
    """Each bill section as (number, start, body start, end), numbered 1, 2, 3 in
    order; a number out of that order is statute text, not a new section."""
    starts: list[tuple[str, int, int]] = []
    for match in _BILL_SECTION.finditer(flat):
        at = match.start()
        # Checked here, not by a look-behind, so the scan keeps its literal prefix.
        if at and (flat[at - 1].isalnum() or flat[at - 1] in "._"):
            continue
        if int(match.group(1)) == len(starts) + 1:
            starts.append((match.group(1), match.start(), match.end()))
    ends = [s[1] for s in starts[1:]] + [len(flat)] if starts else []
    return [(n, a, b, e) for (n, a, b), e in zip(starts, ends, strict=True)]


def _section_effective(
    flat: str, sections: list[tuple[str, int, int, int]]
) -> dict[str, str]:
    """Each bill section's effective date, ISO or UPON_LAW: its own opening date,
    else the act's default. Empty when no section names its own date."""
    own: dict[str, str] = {}
    for number, _, body, _ in sections:
        day = _day(_OWN_EFFECTIVE.match(flat, body))
        if day is not None:
            own[number] = day.isoformat()
    if not own:
        return {}
    acts = list(_ACT_DEFAULT.finditer(flat))
    default: str | None = None
    if acts:
        last = acts[-1]
        if last.group(1):
            default = UPON_LAW
        elif (day := _day(last)) is not None:
            default = day.isoformat()
    out: dict[str, str] = {}
    for number, *_ in sections:
        found = own.get(number, default)
        if found is not None:
            out[number] = found
    return out


def _sunset_scope(
    flat: str, found: re.Match[str] | None, sections: list[tuple[str, int, int, int]]
) -> str | None:
    """The statute section a bill's "This section expires" sunset covers: the last
    statute header before it in its bill section, else the first section number in
    that bill section's instruction. None for an act sunset or when none is found."""
    if found is None or found.group(1) not in ("section", "subsection"):
        return None
    at = found.start()
    for _, start, body, end in sections:
        if not start <= at < end:
            continue
        heads = list(_FLAT_HEADER.finditer(flat, body, at))
        named = _SECTION_NUM.findall(flat, body, min(at, body + _INSTRUCTION_WINDOW))
        statute = heads[-1].group(1) if heads else (named[0] if named else None)
        if statute is None:
            return None
        if found.group(1) == "section":
            return f"s. {statute}"
        return f"a subsection of s. {statute}"
    return None


def _title(flat: str) -> str | None:
    """Read the first "An act relating to" title up to its semicolon, in a window.

    Only the first title is tried, inside a bounded window, so a hostile text of
    many unclosed titles or parentheses is still read in linear time.
    """
    first = re.search(r"\bAn act relating to ", flat)
    if first is None:
        return None
    found = _TITLE.match(flat, first.start(), first.start() + _TITLE_WINDOW)
    return found.group(1) if found else None


def detect_metadata(text: str, fmt: Format) -> BillMetadata:
    """Detect what the text says about itself; anything not found stays None."""
    flat = _flat_bill(text) if fmt == "bill" else " ".join(text.split())
    meta = BillMetadata(effective_date=_effective(flat))
    sunset = _sunset_match(flat, fmt)
    meta.sunset_date = _day(sunset)
    if fmt == "statute":
        header = STATUTE_HEADER.search(text)
        if header:
            # A statute lists its own section number here, the one the text changes.
            meta.title, meta.amended_sections = header.group(2), [header.group(1)]
            meta.applies_to = "state"
        return meta
    meta.title = _title(flat)
    number = _BILL_NUMBER.search(text)
    substitutes = 0
    if number:
        start = number.start()
        senate = _SENATE_CS.search(text[max(0, start - _SENATE_CS_WINDOW) : start])
        substitutes = number.group(1).count("CS/") + (
            senate.group(0).count("CS") if senate else 0
        )
        chamber = number.group(1)[-2:]
        meta.bill_number = f"{'CS/' * substitutes}{chamber} {number.group(2)}"
    year = _LEGISLATURE_YEAR.search(text)
    if year is None and number:
        # A Senate header year sits before the number; a House one after it.
        year = _SENATE_YEAR.search(text, 0, number.start()) or _HOUSE_YEAR.match(
            text, number.end()
        )
    meta.session_year = int(year.group(1)) if year else None
    if _ENROLLED.search(text):
        meta.version, meta.status = "er", "enrolled"
    elif number:
        meta.version = ("filed", "c1", "c2")[min(substitutes, 2)]
        meta.status = "filed" if meta.version == "filed" else None
    meta.amended_sections = _sections(flat, _AMENDED)
    meta.created_sections = _sections(flat, "created")
    if meta.amended_sections or meta.created_sections:
        meta.applies_to = "state"
    # Only a text with a section date or a dated sunset needs the bill sections.
    if "Effective " not in flat and meta.sunset_date is None:
        return meta
    sections = _bill_sections(flat)
    meta.section_effective = _section_effective(flat, sections)
    if meta.section_effective:
        # One date for every section is the act's; differing dates leave it None.
        days = set(meta.section_effective.values())
        one = days.pop() if len(days) == 1 else UPON_LAW
        meta.effective_date = None if one == UPON_LAW else dt.date.fromisoformat(one)
    if meta.sunset_date is not None:
        meta.sunset_scope = _sunset_scope(flat, sunset, sections)
    return meta
