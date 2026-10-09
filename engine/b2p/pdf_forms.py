"""This module bounds the work pypdf does on a PDF, for the millage-dor and
income-limits-fhfc readers. guarded_decoding checks every stream pypdf decodes (filter
count, deadline, decoded bytes in all), and page_cost measures a page's content, forms
and fonts before pypdf parses them. Session 03 made it, after reviews found PDF bombs.
"""

import re
import time
from collections.abc import Iterable, Iterator, Sequence, Sized
from contextlib import contextmanager
from itertools import islice
from typing import Any

import pypdf
import pypdf.filters
from pypdf.errors import LimitReachedError

# Chosen, above every real file: measured 2026-10-05 over every stream of the 2026
# FHFC PDF and the 58 2025 TACD PDFs (1,736 streams), at most 2 filters on one stream
# (one DeSoto image, [/FlateDecode /DCTDecode]); none had an indirect /Filter.
MAX_FILTERS = 4
# Chosen, above every real file: measured 2026-10-09 by summing every decode the
# readers made, 2,677,100 bytes for the 2026 FHFC PDF (largest one stream 224,660
# bytes) and 37,388 for the 2025 Alachua TACD PDF. It is also pypdf's limit for one
# Flate, LZW, run-length or page-content-array decode.
MAX_DECODED = 20_000_000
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


class Refused(ValueError):
    """A stream the reader will not decode; the message follows the file name."""


class TooManyFilters(Refused):
    """A stream lists more filters than the reader allows."""


class TooMuchDecoded(Refused):
    """The file's streams decode to more bytes than the reader allows."""


class TooSlow(ValueError):
    """Reading ran past the reader's deadline."""


class TooManyForms(ValueError):
    """A page reaches more form XObjects than the reader allows."""


class TooManyFonts(ValueError):
    """A page names more fonts than the reader allows."""


def check_stream(stream: Any, deadline: float | None) -> None:
    """Refuse a stream with more than MAX_FILTERS filters, or any stream past deadline
    (a time.monotonic() value, or None). A /Filter given by reference is followed."""
    if _past(deadline):
        raise TooSlow("took longer than the reading time cap")
    found = _resolved(stream.get("/Filter") if hasattr(stream, "get") else None)
    if isinstance(found, list) and len(found) > MAX_FILTERS:
        raise TooManyFilters(f"has a stream with more than {MAX_FILTERS} filters")


@contextmanager
def guarded_decoding(deadline: float | None) -> Iterator[None]:
    """Run check_stream before every stream decode pypdf makes while this is open.

    pypdf 6.19.0 decodes every stream through pypdf.filters.decode_stream_data, looked
    up at each decode, so that name is swapped here (not reentrant or thread-safe; the
    fetchers read one PDF at a time). Decoded bytes are summed against MAX_DECODED and
    pypdf's own output limits are lowered to it. pypdf swallows some errors itself, so
    after the first refusal every later decode is refused and it is raised at the end.
    """
    original = pypdf.filters.decode_stream_data
    refused: list[ValueError] = []
    decoded = 0

    def guarded(stream: Any) -> bytes:
        nonlocal decoded
        if refused:
            raise refused[0]
        try:
            check_stream(stream, deadline)
            try:
                data: bytes = original(stream)
            except LimitReachedError as exc:
                past = f"has a stream past the {MAX_DECODED} byte decode limit"
                raise TooMuchDecoded(past) from exc
            decoded += len(data)
            if decoded > MAX_DECODED:
                raise TooMuchDecoded(f"decodes more than {MAX_DECODED} stream bytes")
        except (Refused, TooSlow) as exc:
            refused.append(exc)
            raise
        return data

    pypdf.filters.decode_stream_data = guarded
    try:
        with pypdf.apply_configuration(
            zlib_maximum_output_length=MAX_DECODED,
            lzw_maximum_output_length=MAX_DECODED,
            run_length_maximum_output_length=MAX_DECODED,
            array_based_stream_maximum_output_length=MAX_DECODED,
        ):
            yield
    except Exception as exc:
        if refused and exc is not refused[0]:
            raise refused[0] from exc
        raise
    finally:
        pypdf.filters.decode_stream_data = original
    if refused:
        raise refused[0]


def _past(deadline: float | None) -> bool:
    return deadline is not None and time.monotonic() > deadline


def _resolved(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def _data(stream: Any, deadline: float | None) -> bytes:
    check_stream(stream, deadline)
    return stream.get_data()  # type: ignore[no-any-return]


def _key(ref: Any) -> Any:
    return (ref.idnum, ref.generation) if hasattr(ref, "idnum") else id(ref)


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
    """Return the codes a CMap's bfrange lines (<first> <last> target) expand to,
    capped at one past PYPDF_ENTRY_LIMIT."""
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
    """Return a stream's decoded length (plus its bfrange codes for a CMap), once per
    stream. limits is (cap, deadline); a stream longer than the cap is not scanned."""
    key, (limit, deadline) = _key(ref), limits
    if key not in sizes:
        stream = _resolved(ref)
        data = _data(stream, deadline) if hasattr(stream, "get_data") else b""
        scan = cmap and len(data) <= limit
        sizes[key] = len(data) + (_ranges(data) if scan else 0)
    return sizes[key]


def _expanded(w: Any) -> int:
    """Return the glyph widths one /W array expands to, reading at most WALK elements,
    by the steps of pypdf 6.19.0 Font._collect_cid_character_widths (a number then a
    sequence, or three numbers, is one entry; anything else is skipped)."""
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
    """Return a Type0 font's descendant count, /W lengths and the widths they expand
    to, each /DescendantFonts array and /W walked once."""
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
    """Return the /Encoding /Differences length plus a Type3 font's /CharProcs count
    (without /ToUnicode), both walked by pypdf 6.19.0 and taken here by len."""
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

    That is FONT_UNITS, the /ToUnicode stream's bytes and bfrange codes (or a Type1
    font's /FontFile or /FontFile3), _arrays and a Type0 font's _widths. pypdf builds
    a font again for every font name, so the caller charges this once per name.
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
    """Return the work pypdf does to read a page, in content-byte units, stopping once
    past limit: the decoded page content and forms it reaches (each once), font_units
    per font name, and one unit per /XObject entry listed (each dictionary walked once).
    It raises TooManyForms, TooManyFonts, TooSlow, or TooManyFilters via check_stream.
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
    """Add the decoded bytes of each new form in one /XObject dictionary to total
    (counts is total, limit, max_forms) and put its /Resources on todo; the deadline
    is checked before each form decode and every CHECK_EVERY entries."""
    total, limit, max_forms = counts
    for n, ref in enumerate(xobjects.values(), start=1):
        if n % CHECK_EVERY == 0 and _past(deadline):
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
