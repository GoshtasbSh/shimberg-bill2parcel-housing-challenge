"""This module measures the decoded content and fonts pypdf will parse for one PDF page.

page_cost adds the page content stream, every form XObject the page can reach through
its resources (nested forms too, each form once) and every font those resources name.
The millage-dor and income-limits-fhfc readers count it against their content and font
caps, so a small file whose forms or fonts unpack to millions of bytes is refused
before pypdf parses any of them. Session 03 made it after reviews found form streams,
then font /ToUnicode streams, then the /Differences, /CharProcs and /W arrays pypdf
walks for every font name, outside the content cap. A later review found many forms
sharing one long /XObject dictionary walked it once per form, so each dictionary is
now walked once per page, every visit is charged and the walk checks a deadline.
Every stream is checked by b2p.pdf_decode.check_stream (filter count and deadline)
before it is decoded.
"""

import re
import time
from collections.abc import Iterable, Iterator, Sequence, Sized
from itertools import islice
from typing import Any

from b2p.pdf_decode import TooSlow, check_stream


class TooManyForms(ValueError):
    """A page reaches more form XObjects than the reader allows."""


class TooManyFonts(ValueError):
    """A page names more fonts than the reader allows."""


def _resolved(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _data(stream: Any, deadline: float | None) -> bytes:
    """Return a stream's decoded bytes once check_stream lets it be decoded."""
    check_stream(stream, deadline)
    return stream.get_data()  # type: ignore[no-any-return]


def _key(ref: Any) -> Any:
    return (ref.idnum, ref.generation) if hasattr(ref, "idnum") else id(ref)


# pypdf 6.19.0 refuses a font whose character map or glyph widths pass 100,000 entries
# (_cmap.MAPPING_DICTIONARY_SIZE_LIMIT, _font MAX_WIDTH_ENTRY_COUNT); a range is
# charged up to one past that. One unit is about one content byte: pypdf read the
# 2026 FHFC file's 2,440,089 content bytes in 5.9 s (2026-10-04, about 2.4 us a byte),
# and here (2026-10-05) built a one-line bfrange of 65,536 codes in 0.15 to 0.23 s
# (2 to 3.5 us a code) and a plain Helvetica font in about 146 us, so FONT_UNITS is
# charged per font name.
PYPDF_ENTRY_LIMIT = 100_000
WALK = 3 * (PYPDF_ENTRY_LIMIT + 1)
FONT_UNITS = 100
CHECK_EVERY = 4096  # chosen: /XObject entries read between deadline checks
_NUMBER = (int, float)
_TOKEN = re.compile(rb"<([0-9A-Fa-f]{0,16})>|\[|\]")


def _codes(section: bytes) -> Iterator[bytes]:
    """Yield a bfrange section's hex strings, with each top-level array as b''."""
    depth = 0
    for token in _TOKEN.finditer(section):
        if token[0] == b"[":
            depth += 1
            if depth == 1:
                yield b""
        elif token[0] == b"]":
            depth = max(depth - 1, 0)
        elif depth == 0:
            yield token[1]


def _ranges(cmap: bytes) -> int:
    """Return the character codes a CMap's bfrange lines expand to, capped per font.

    Each bfrange entry is <first> <last> and a target, a hex string or an array.
    """
    total, at = 0, 0
    while (start := cmap.find(b"beginbfrange", at)) >= 0:
        end = cmap.find(b"endbfrange", start)
        at = len(cmap) if end < 0 else end  # pypdf reads an open section to the end
        codes = _codes(cmap[start + 12 : at])
        for low, high, _ in zip(codes, codes, codes, strict=False):
            total += max(int(high or b"0", 16) - int(low or b"0", 16), 0) + 1
            if total > PYPDF_ENTRY_LIMIT:
                return PYPDF_ENTRY_LIMIT + 1
    return total


def _stream_units(
    ref: Any, sizes: dict[Any, int], cmap: bool, limits: tuple[int, float | None]
) -> int:
    """Return a stream's decoded length (plus its bfrange codes for a CMap), once.

    limits is the caller's (cap, deadline). A stream longer than the cap is over it
    already, so it is not scanned.
    """
    key, (limit, deadline) = _key(ref), limits
    if key not in sizes:
        stream = _resolved(ref)
        data = _data(stream, deadline) if hasattr(stream, "get_data") else b""
        scan = cmap and len(data) <= limit
        sizes[key] = len(data) + (_ranges(data) if scan else 0)
    return sizes[key]


def _expanded(w: Any) -> int:
    """Return the glyph widths one /W array expands to, reading at most WALK elements.

    The steps follow pypdf 6.19.0 Font._collect_cid_character_widths: a number then a
    sequence, or three numbers, is one entry, and anything else is skipped. pypdf
    stops once it passes PYPDF_ENTRY_LIMIT widths, after at most three elements a
    width, so this walk stops there too and never copies the array.
    """
    total, held = 0, list[Any]()
    for item in islice(w, WALK):
        held.append(_resolved(item))
        while held and total <= PYPDF_ENTRY_LIMIT:
            if not isinstance(held[0], _NUMBER):
                del held[0]
            elif len(held) < 2:
                break
            elif isinstance(held[1], Sequence):
                total, held = total + len(held[1]), held[2:]
            elif not isinstance(held[1], _NUMBER):
                del held[0]
            elif len(held) < 3:
                break
            elif isinstance(held[2], _NUMBER):
                span = max(int(held[1]) - int(held[0]), 0) + 1
                total, held = total + span, held[3:]
            else:
                del held[0]
        if total > PYPDF_ENTRY_LIMIT:
            break
    return min(total, PYPDF_ENTRY_LIMIT + 1)


def _widths(font: Any, sizes: dict[Any, int]) -> int:
    """Return a Type0 font's descendant count, /W lengths and the widths they expand to.

    pypdf visits every descendant and every /W element (it only warns on a stray
    one), so each is one unit, and each width a /W expands to is one more. The count
    is kept per /DescendantFonts array and per /W, so each is walked once.
    """
    descendants = _resolved(font.get("/DescendantFonts"))
    if not isinstance(descendants, list):
        return 0
    key = ("/DescendantFonts", id(descendants))
    if key not in sizes:
        total = len(descendants)
        for descendant in descendants:
            found = _resolved(descendant)
            w = _resolved(found.get("/W")) if hasattr(found, "get") else None
            if isinstance(w, Sized) and isinstance(w, Iterable):
                if ("/W", id(w)) not in sizes:  # descendants may share one /W
                    sizes["/W", id(w)] = len(w) + _expanded(w)
                total += sizes["/W", id(w)]
        sizes[key] = total
    return sizes[key]


def _arrays(font: Any) -> int:
    """Return the /Encoding /Differences length plus a Type3 font's /CharProcs count.

    pypdf 6.19.0 _cmap._parse_encoding walks the whole /Differences array, and a
    Type3 font without /ToUnicode has every /CharProcs name looked up, each time it
    builds the font; both are taken by len, so nothing is walked here.
    """
    total = 0
    encoding = _resolved(font.get("/Encoding"))
    if hasattr(encoding, "get"):
        differences = _resolved(encoding.get("/Differences"))
        total += len(differences) if isinstance(differences, list) else 0
    if font.get("/Subtype") == "/Type3" and "/ToUnicode" not in font:
        procs = _resolved(font.get("/CharProcs"))
        total += len(procs) if hasattr(procs, "keys") else 0
    return total


def font_units(
    font_ref: Any, sizes: dict[Any, int], limit: int, deadline: float | None = None
) -> int:
    """Return the work pypdf does to build one font, in content-byte units.

    That is FONT_UNITS, the /ToUnicode stream's decoded bytes and bfrange codes (or,
    for a Type1 font without one, its embedded /FontFile or /FontFile3, which pypdf
    6.19.0 _cmap.build_char_map then reads), the /Differences and /CharProcs entries
    (_arrays) and a Type0 font's /W elements and the glyph widths they expand to.
    pypdf builds a font again for every font name a page or form lists, even
    when names share one stream, so the caller charges this once per name. limit is
    the caller's cap: a stream longer than it is counted but not scanned. A stream
    is decoded only once check_stream allows it under deadline.
    """
    font = _resolved(font_ref)
    if not hasattr(font, "get"):
        return FONT_UNITS
    units, limits = FONT_UNITS + _arrays(font), (limit, deadline)
    units += _widths(font, sizes) if font.get("/Subtype") == "/Type0" else 0
    if "/ToUnicode" in font:
        return units + _stream_units(font.get("/ToUnicode"), sizes, True, limits)
    descriptor = _resolved(font.get("/FontDescriptor"))
    if font.get("/Subtype") != "/Type1" or not hasattr(descriptor, "get"):
        return units
    for name in ("/FontFile", "/FontFile3"):
        if name in descriptor:
            return units + _stream_units(descriptor.get(name), sizes, False, limits)
    return units


def page_cost(
    page: Any, limit: int, max_forms: int, max_fonts: int, deadline: float | None = None
) -> int:
    """Return the work pypdf does to read a page, in content-byte units.

    That is the decoded bytes of the page content and of every form it reaches, plus
    font_units of every font name in the page's or a form's resources, plus one unit
    for each /XObject entry each time a resources dictionary lists it. The count stops
    once it passes limit, so the caller sees a number over its cap without every
    stream being decoded. A form reached twice (or in a cycle) is counted once, and an
    /XObject dictionary shared by many resources is walked once; its later visits are
    only charged. A page reaching more than max_forms forms raises TooManyForms,
    naming more than max_fonts fonts TooManyFonts, and running past deadline (a
    time.monotonic() value) TooSlow. Every stream, the page content too, is checked
    by check_stream before it is decoded, so one listing more than MAX_FILTERS
    filters raises TooManyFilters.
    """
    contents = _resolved(page.get("/Contents"))
    parts = [] if contents is None else [contents]
    for part in contents if isinstance(contents, list) else parts:
        check_stream(_resolved(part), deadline)
    stream = page.get_contents()
    total = len(stream.get_data()) if stream is not None else 0
    seen: set[Any] = set()
    walked: set[Any] = set()
    sizes: dict[Any, int] = {}
    fonts = 0
    todo = [page.get("/Resources")]
    while todo and total <= limit:
        resources = _resolved(todo.pop())
        if not hasattr(resources, "get"):
            continue
        named = _resolved(resources.get("/Font"))
        for ref in named.values() if hasattr(named, "values") else []:
            fonts += 1
            if fonts > max_fonts:
                raise TooManyFonts(f"names more than {max_fonts} fonts on one page")
            total += font_units(ref, sizes, limit, deadline)
            if total > limit:
                return total
        raw = resources.get("/XObject")
        xobjects = _resolved(raw)
        if not hasattr(xobjects, "values") or _key(raw) in walked:
            total += len(xobjects) if hasattr(xobjects, "values") else 0
            continue
        walked.add(_key(raw))
        total += len(xobjects)
        if total > limit:
            break
        total = _walk(xobjects, seen, todo, (total, limit, max_forms), deadline)
    return total


def _walk(
    xobjects: Any,
    seen: set[Any],
    todo: list[Any],
    counts: tuple[int, int, int],
    deadline: float | None,
) -> int:
    """Add the decoded bytes of each new form in one /XObject dictionary to total.

    counts is (total, limit, max_forms). Each new form's /Resources goes on todo, so
    every dictionary after the page's own is reached through a form decode. The
    deadline is checked before each form is decoded and every CHECK_EVERY entries.
    """
    total, limit, max_forms = counts
    for n, ref in enumerate(xobjects.values(), start=1):
        if (
            n % CHECK_EVERY == 0
            and deadline is not None
            and time.monotonic() > deadline
        ):
            raise TooSlow("took longer than the reading time cap")
        key, form = _key(ref), _resolved(ref)
        if key in seen or not hasattr(form, "get") or form.get("/Subtype") != "/Form":
            continue
        seen.add(key)
        if len(seen) > max_forms:
            raise TooManyForms(f"reaches more than {max_forms} form XObjects")
        total += len(_data(form, deadline))
        if total > limit:
            break
        todo.append(form.get("/Resources"))
    return total
