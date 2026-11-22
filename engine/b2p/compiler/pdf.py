"""This module reads the text of a PDF bill, falling back to OCR for a scanned one.

It enforces the page, content, pixel and time limits on every PDF it opens.
Session 07 made it by splitting the PDF code out of the ingest stage.
"""

import contextlib
import io
import logging
import math
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pypdf import PageObject, PdfReader
from pypdf.generic import RectangleObject

# Imported as a module so a test that patches ingest.read_file covers pdf.py too.
from b2p.compiler import ingest as _ingest
from b2p.compiler.ingest import IngestError, check_size
from b2p.io import spawn
from b2p.pdf_forms import Refused, TooSlow, guarded_decoding

MAX_PAGES = 400
# OCR limits are design limits chosen in Session 07, not sourced figures.
OCR_DPI = 300
OCR_MAX_PAGES = 50
OCR_PAGE_TIMEOUT_S = 60
OCR_BUDGET_S = 600
OCR_MAX_PIXELS = 40_000_000
MIN_TEXT_CHARS_PER_PAGE = 20
# PDF text limits are design limits too: a real bill page holds about 20 KB of content.
PDF_BUDGET_S = 60
PDF_MAX_PAGE_CONTENT = 512 * 1024
# PDF and OCR budgets use this clock, separate from ingest._clock, so a test that
# fakes time for PDF or OCR patches b2p.compiler.pdf._clock.
_clock = time.monotonic


@contextlib.contextmanager
def _quiet_pypdf() -> Iterator[None]:
    """Hide pypdf warnings such as "EOF marker not found"; our own error says it."""
    logger = logging.getLogger("pypdf")
    level = logger.level
    logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        logger.setLevel(level)


@contextlib.contextmanager
def _guarded(name: str) -> Iterator[None]:
    """Read under the layer readers' shared decoding guard (V32 F2, lead decision Q4):
    every stream pypdf decodes is checked for its filter count and the budget, and
    decoded bytes are summed against b2p.pdf_forms.MAX_DECODED before they are held.
    A refusal is too_large, a passed budget unreadable; the guard raises its own
    refusal on exit, so the mapping sits outside it."""
    try:
        # its own clock: _clock stays the page and OCR budgets' (tests count its calls)
        with guarded_decoding(time.monotonic() + PDF_BUDGET_S):
            yield
    except Refused as exc:
        raise IngestError("too_large", f"{name} {exc}") from None
    except TooSlow:
        raise IngestError("unreadable", f"{name} took over {PDF_BUDGET_S} s") from None


def _pdf_reader(data: bytes, name: str) -> tuple[PdfReader, int]:
    """Open PDF bytes after a size check, then check the page count before any page."""
    check_size(len(data), name)
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
    except Exception as exc:  # pypdf raises many types on damaged files
        raise IngestError("unreadable", f"{name} is not a readable PDF") from exc
    if pages > MAX_PAGES:
        raise IngestError("too_many_pages", f"{name} is over {MAX_PAGES} pages")
    return reader, pages


def pdf_text(path: Path) -> str:
    """Extract the text layer of a PDF after checking its size and page count."""
    with _quiet_pypdf(), _guarded(path.name):
        return _extract(_pdf_reader(_ingest.read_file(path), path.name)[0], path.name)


def _xobjects(owner: object) -> dict[Any, Any]:
    """The /XObject dictionary under an owner's /Resources, or {} if it has none."""
    resources = owner.get("/Resources") if isinstance(owner, dict) else None
    resources = resources.get_object() if resources is not None else None
    xobjects = resources.get("/XObject") if isinstance(resources, dict) else None
    xobjects = xobjects.get_object() if xobjects is not None else None
    return xobjects if isinstance(xobjects, dict) else {}


def _forms_size(page: PageObject, allowance: int, start: float) -> int:
    """Sum the decoded size of every form XObject a page can draw, at any depth.

    Each form counts once however often it is drawn (the time budget bounds the
    repeats), so a cycle of forms ends. It stops once the sum passes the allowance
    or the PDF time budget runs out.
    """
    total, seen, todo = 0, set(), [_xobjects(page)]
    while todo:
        for ref in todo.pop().values():
            if _clock() - start > PDF_BUDGET_S:
                raise IngestError("unreadable", f"a PDF took over {PDF_BUDGET_S} s")
            form = ref.get_object()
            if id(form) in seen or form.get("/Subtype") != "/Form":
                continue
            seen.add(id(form))
            total += len(form.get_data())
            if total > allowance:
                return total
            todo.append(_xobjects(form))
    return total


class _Timer:
    """A pypdf visitor that stops reading a page once the PDF time budget is spent.

    pypdf calls it before every operator, inside forms too, so a page that draws a
    form many times stops near the budget. pypdf swallows an error raised inside a
    form, so once spent the timer raises again at every next operator.
    """

    def __init__(self, name: str, start: float) -> None:
        self.start, self.spent = start, False
        self.error = IngestError("unreadable", f"{name} took over {PDF_BUDGET_S} s")

    def __call__(self, *_: object) -> None:
        if self.spent or _clock() - self.start > PDF_BUDGET_S:
            self.spent = True
            raise self.error


def _page_text(page: PageObject, name: str, start: float) -> str:
    """Extract one page, refusing a page whose decoded content is over the cap.

    The cap counts the page content and every form it can draw, each once. On a
    page that lists XObjects the time budget is checked before every operator,
    inside forms too, so a page that draws forms many times is refused near it.
    """
    timer = _Timer(name, start)
    try:
        contents = page.get_contents()
        size = len(contents.get_data()) if contents is not None else 0
        allowance = PDF_MAX_PAGE_CONTENT - size
        if (
            size > PDF_MAX_PAGE_CONTENT
            or _forms_size(page, allowance, start) > allowance
        ):
            raise IngestError("too_large", f"a page of {name} holds too much content")
        # Only a page that lists XObjects can repeat work through forms; a bill page
        # lists none, so it reads without the per-operator check (about 1-2% slower).
        visit = timer if _xobjects(page) else None
        text = page.extract_text(visitor_operand_before=visit)
    except IngestError:
        raise
    except Exception as exc:  # pypdf raises many types on damaged files
        if timer.spent:
            raise timer.error from exc
        raise IngestError("unreadable", f"{name} is not a readable PDF") from exc
    if timer.spent:  # spent inside a form whose error pypdf swallowed at the end
        raise timer.error
    return text


def _extract(reader: PdfReader, name: str) -> str:
    """Extract page by page under a time budget and the byte size cap on the text."""
    start, total, texts = _clock(), 0, []
    for page in reader.pages:
        if _clock() - start > PDF_BUDGET_S:
            raise IngestError("unreadable", f"{name} took over {PDF_BUDGET_S} s")
        texts.append(_page_text(page, name, start))
        total += len(texts[-1].encode("utf-8"))
        check_size(total, f"the text of {name}")
    return "\n".join(texts)


# V32 F6: the OCR tools get only these variables (each when set), never the caller's
# model keys, tokens or proxies; a CLI compile otherwise passes its whole shell env.
OCR_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TESSDATA_PREFIX")


def _ocr_env() -> dict[str, str]:
    return {k: os.environ[k] for k in OCR_ENV if os.environ.get(k)}


def _run(args: list[str], timeout: float) -> bytes:
    """Run one OCR tool with list args and a timeout, mapping failures to unreadable.

    close_fds=False with an absolute path and no cwd makes subprocess use posix_spawn:
    fork in a process whose pyarrow or DuckDB threads run can crash the child on
    macOS. Python opens its own descriptors non-inheritable, so none leak.
    """
    try:
        done = spawn(args, timeout=timeout, check=True, env=_ocr_env())  # posix_spawn
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as exc:
        raise IngestError("unreadable", "OCR could not read this PDF") from exc
    return done.stdout


def _box_area(box: RectangleObject) -> float:
    """Area of a box in square points; reversed or negative boxes count by size."""
    area = abs(float(box.width) * float(box.height))
    if not math.isfinite(area) or area == 0:
        raise ValueError("a page box has no area")
    return area


def _check_render_size(reader: PdfReader, name: str) -> None:
    """Refuse a page whose raster at OCR_DPI would pass OCR_MAX_PIXELS."""
    try:
        boxes = [box for p in reader.pages for box in (p.mediabox, p.cropbox)]
        pixels = max(_box_area(b) for b in boxes) / 72**2
    except Exception as exc:  # pypdf raises many types on damaged files
        raise IngestError("unreadable", f"{name} is not a readable PDF") from exc
    if pixels * OCR_DPI**2 > OCR_MAX_PIXELS:
        raise IngestError("too_large", f"a page of {name} is too large for OCR")


def _ocr_timeout(start: float) -> float:
    """Give one OCR call its own limit or what is left of the OCR budget, if less."""
    return max(0.0, min(OCR_PAGE_TIMEOUT_S, OCR_BUDGET_S - (_clock() - start)))


def ocr_pdf(path: Path) -> str:
    """Read a scanned PDF one page at a time with pdftoppm and tesseract."""
    with _guarded(path.name):
        reader, pages = _pdf_reader(_ingest.read_file(path), path.name)
        _ocr_checks(reader, pages, path.name)
    return _ocr_pages(path, pages)


def _ocr_checks(reader: PdfReader, pages: int, name: str) -> None:
    """Refuse a PDF OCR must not read: too many pages or a page too large."""
    if pages > OCR_MAX_PAGES:
        raise IngestError("too_many_pages", f"OCR reads at most {OCR_MAX_PAGES} pages")
    _check_render_size(reader, name)


def _ocr_pages(path: Path, pages: int) -> str:
    """OCR each page with pdftoppm and tesseract under the OCR budgets."""
    tools = [shutil.which("pdftoppm"), shutil.which("tesseract")]
    if not all(tools):
        raise IngestError("ocr_unavailable", "no text layer and no OCR tools")
    pdftoppm, tesseract = (str(Path(str(tool)).resolve()) for tool in tools)
    start = _clock()
    texts: list[str] = []
    with tempfile.TemporaryDirectory(prefix="b2p-ocr-") as name:
        # Resolve the folder: on macOS /tmp links to /private/tmp, and Leptonica in
        # tesseract cannot open a /tmp path (TMPDIR unset under launchd, cron, env -i).
        tmp = Path(name).resolve()
        prefix = tmp / "page"
        for n in range(1, pages + 1):
            if _clock() - start > OCR_BUDGET_S:
                raise IngestError("unreadable", f"OCR ran past {OCR_BUDGET_S} s")
            page = ["-f", str(n), "-l", str(n)]
            # An absolute path never starts with "-", so it cannot read as an option.
            source = str(path.resolve())
            args = [pdftoppm, "-r", str(OCR_DPI), "-png", *page, source, str(prefix)]
            _run(args, _ocr_timeout(start))
            for png in sorted(tmp.glob("page*.png")):
                text = _run([tesseract, str(png), "stdout"], _ocr_timeout(start))
                texts.append(text.decode("utf-8", "replace"))
                png.unlink()
            check_size(sum(len(t.encode("utf-8")) for t in texts), "the OCR text")
    return "\n".join(texts)


def pdf_bill_text(data: bytes, name: str) -> str:
    """Read PDF bytes through their text layer, or OCR a private copy of them."""
    with _quiet_pypdf():
        with _guarded(name):
            reader, pages = _pdf_reader(data, name)
            text = _extract(reader, name)
        if len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE * pages:
            with tempfile.TemporaryDirectory(prefix="b2p-pdf-") as tmp:
                copy = Path(tmp) / "input.pdf"
                copy.write_bytes(data)
                text = ocr_pdf(copy)
    return text
