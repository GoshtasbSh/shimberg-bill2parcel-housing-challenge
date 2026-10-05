"""This helper reads a DOR taxing authority code (TACD) PDF for millage-dor.

It reads each page's text and the glyph positions of every text run, then hands them
to pdf_columns.py next to it, which names each millage part by its column. It caps
pages, content, characters, form calls, fonts and their widths per font and per file,
and time. Session 03 made it.
"""

import importlib.util
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pypdf
from b2p.pdf_decode import TooManyFilters, TooSlow, guarded_decoding
from b2p.pdf_forms import TooManyFonts, TooManyForms, page_cost

# Chosen reading limits, far above the real file (2026-10-04): the 2025 Alachua TACD PDF
# has 1 page, 31,844 bytes of page content and 1,485 characters.
MAX_PAGES = 100
MAX_TEXT = 1_000_000
# MAX_CONTENT counts decoded page and form bytes plus font work (b2p.pdf_forms
# font_units) and /XObject entries. Measured 2026-10-05 over the 58 2025 TACD PDFs: at
# most 1,335,912 units in one file (Collier, 64 pages, read in 0.56 s) and 6 font
# names on one page.
MAX_CONTENT = 5_000_000
MAX_PAGE_FONTS = 200  # chosen, far above the 6 font names on one real page
# Checked per operator, between pages, while page_cost walks /XObject entries and
# before every stream decode (b2p.pdf_decode), but not inside one decode, pypdf's
# parse of one content stream or its count of the page tree: a review (2026-10-05)
# parsed a 4.9 MB stream of '<<' in 22 s, so the worst case is about 30 s plus that.
MAX_SECONDS = 30.0
# Chosen cap on form XObject calls ('Do') per file, far above all 58 2025 TACD PDFs
# (measured 2026-10-05): 193 calls in all, at most 64 in one file (Flagler 26, Leon 18).
MAX_FORM_CALLS = 1_000
# Chosen font limits, far above all 58 2025 TACD PDFs (measured 2026-10-05): at most
# 2,284 /W items and 4,527 glyph widths in one font. 100,000 is pypdf 6.19.0's own
# MAX_WIDTH_ENTRY_COUNT; this reader checks it before it expands any range.
MAX_W_ITEMS = 20_000
MAX_WIDTHS = 100_000
# Chosen file-wide font limits, far above all 58 2025 TACD PDFs (measured 2026-10-05):
# at most 8 font reads and 7,833 width entries in one file (Flagler). A width entry
# is each /W or /Widths item read plus each glyph width kept, charged before expanding.
MAX_FONTS = 1_000
MAX_FONT_ENTRIES = 200_000
GAP = 200  # a TJ gap this wide (1/1000 of the font size) ends a number; real: 554+
_BROKEN = (pypdf.errors.PyPdfError, OSError, KeyError, TypeError, IndexError,
           AttributeError, RecursionError, ZeroDivisionError)  # fmt: skip
Run = tuple[float, float, float]  # y, left x, right x of glyphs drawn without a gap
Item = tuple[float, float, str]  # y, left x, text of one piece pypdf reads


def _helper(name: str) -> Any:
    """Load a helper file next to this one; layers are not packages, so load by path."""
    spec = importlib.util.spec_from_file_location(
        f"b2p_millage_{name}", Path(__file__).resolve().with_name(f"{name}.py")
    )
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


_COLUMNS = _helper("pdf_columns")


class _Stop(ValueError):
    """A file-wide cap was passed; unlike a bad font, this stops the whole file."""


class _Late(_Stop):
    """Reading ran past the time cap."""


def _late() -> _Late:
    return _Late(f"reading took longer than {MAX_SECONDS} seconds")


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Return a dictionary entry with references followed (real TACD fonts use them)."""
    value = obj.get(key, default)  # pypdf's .get leaves a reference unresolved
    return value.get_object() if hasattr(value, "get_object") else value


def usage(name: str) -> dict[str, Any]:
    """Return the file-wide counts the caps use, all zero, and no cap error yet."""
    return {"name": name, "chars": 0, "forms": 0, "fonts": 0, "entries": 0, "cap": None}


def _charge(used: dict[str, Any] | None, entries: int) -> None:
    """Add width entries to the file's count; refuse the file once past the budget."""
    if used is not None:
        used["entries"] += entries
        if used["entries"] > MAX_FONT_ENTRIES:
            many = f"more than {MAX_FONT_ENTRIES} glyph width entries"
            raise _Stop(f"{used['name']} has fonts with {many}")


def _widths(
    font: Any, deadline: float, used: dict[str, Any] | None = None
) -> tuple[dict[int, float], float, int]:
    """Return glyph widths by code, the default width and the bytes per code.

    used, when given, holds the file's width entries so far and is charged here.
    """
    if _get(font, "/Subtype") != "/Type0":
        first, widths = int(_get(font, "/FirstChar", 0)), _get(font, "/Widths")
        if widths is None:
            raise ValueError("a font has no glyph widths")
        if len(widths) > MAX_WIDTHS:
            raise ValueError(f"a font has more than {MAX_WIDTHS} glyph widths")
        _charge(used, 2 * len(widths))  # each item read and each width kept
        simple: dict[int, float] = {}
        for i, width in enumerate(widths):
            if time.monotonic() > deadline:
                raise _late()
            simple[first + i] = float(width.get_object())
        return simple, 0.0, 1
    if _get(font, "/Encoding") != "/Identity-H":
        raise ValueError("a font is not Identity-H encoded")
    desc = font["/DescendantFonts"][0].get_object()
    w = _get(desc, "/W", [])
    if len(w) > MAX_W_ITEMS:
        raise ValueError(f"a font has more than {MAX_W_ITEMS} /W items")
    _charge(used, len(w))
    w, i, total = [x.get_object() for x in w], 0, 0
    out: dict[int, float] = {}
    while i + 1 < len(w):
        if time.monotonic() > deadline:
            raise _late()
        first, nxt = int(w[i]), w[i + 1]
        if isinstance(nxt, list):
            total, step = total + len(nxt), 2
        elif not 0 <= first <= int(nxt) < 65536 or i + 2 >= len(w):
            raise ValueError("a font has a glyph width range out of bounds")
        else:
            total, step = total + int(nxt) - first + 1, 3
        if total > MAX_WIDTHS:
            raise ValueError(f"a font has more than {MAX_WIDTHS} glyph widths")
        _charge(used, len(nxt) if step == 2 else int(nxt) - first + 1)
        if step == 2:
            out |= {first + j: float(v.get_object()) for j, v in enumerate(nxt)}
        else:
            out |= dict.fromkeys(range(first, int(nxt) + 1), float(w[i + 2]))
        i += step
    return out, float(_get(desc, "/DW", 1000)), 2


def _point(d: float, cm: list[float], tm: list[float]) -> tuple[float, float]:
    """Return the page position of text-space offset d along the text line."""
    x, y = tm[4] + d * tm[0], tm[5] + d * tm[1]
    return x * cm[0] + y * cm[2] + cm[4], x * cm[1] + y * cm[3] + cm[5]


def _show(
    state: dict[str, Any], parts: list[Any], cm: list[float], tm: list[float]
) -> None:
    """Add the runs of one text show to state['runs']; a wide gap starts a new run."""
    font = state["fonts"].get(state.get("font"))
    if font is None:
        return  # no widths: no positions, so the column header is not found later
    widths, default, step = font
    size, d, start = state["size"], 0.0, None
    for part in parts:
        if isinstance(part, (bytes, str)):
            raw = bytes(getattr(part, "original_bytes", part))
            for k in range(0, len(raw) - step + 1, step):
                start = d if start is None else start
                d += (
                    widths.get(int.from_bytes(raw[k : k + step]), default) / 1000 * size
                )
        elif float(part) <= -GAP and start is not None:
            state["runs"].append(_run(start, d, cm, tm))
            start, d = None, d - float(part) / 1000 * size
        else:
            d -= float(part) / 1000 * size
    if start is not None:
        state["runs"].append(_run(start, d, cm, tm))


def _run(start: float, end: float, cm: list[float], tm: list[float]) -> Run:
    (x0, y), (x1, _) = _point(start, cm, tm), _point(end, cm, tm)
    return round(y, 1), round(min(x0, x1), 1), round(max(x0, x1), 1)


def _visitors(state: dict[str, Any]) -> tuple[Callable[..., None], Callable[..., None]]:
    """Return the pypdf visitors that record runs and pieces and keep the time cap."""

    used = state["used"]  # characters and form calls so far in the file

    def stop(error: ValueError) -> None:
        used["cap"] = error
        raise error

    def before(op: bytes, args: list[Any], cm: list[float], tm: list[float]) -> None:
        if used["cap"] is not None:  # pypdf may swallow the error inside a form
            raise used["cap"]
        if time.monotonic() > state["deadline"]:
            stop(_late())
        used["forms"] += op == b"Do"
        if used["forms"] > MAX_FORM_CALLS:
            many = f"draws forms more than {MAX_FORM_CALLS} times"
            stop(ValueError(f"{used['name']} {many}"))
        if op == b"Tf" and len(args) == 2:
            state["font"], state["size"] = args[0], float(args[1])
        elif op in (b"Tc", b"Tw") and args and float(args[0]) != 0:
            state["fonts"] = {}  # spacing this reader does not model: no positions
        elif op == b"Tz" and args and float(args[0]) != 100:
            state["fonts"] = {}
        elif op in (b"Tj", b"'") and args:
            _show(state, [args[0]], cm, tm)
        elif op == b"TJ" and args:
            _show(state, list(args[0]), cm, tm)

    def text(content: str, cm: list[float], tm: list[float], *_: Any) -> None:
        used["chars"] += len(content)  # a form's text counts twice: a safe overcount
        if used["chars"] > MAX_TEXT:
            stop(ValueError(f"{used['name']} holds more than {MAX_TEXT} characters"))
        if content.strip():
            x, y = _point(0.0, cm, tm)
            state["items"].append((round(y, 1), round(x, 1), content.strip()))

    return before, text


def _font(
    ref: Any, deadline: float, cache: dict[Any, Any], used: dict[str, Any] | None = None
) -> Any:
    """Return a font's widths, read once per file when pages share a font reference.

    An inline font has no stable identity, so it is read each time, not cached. used,
    when given, counts the file's font reads and width entries against their caps.
    """
    key = (ref.idnum, ref.generation) if hasattr(ref, "idnum") else None
    if key is None or key not in cache:
        if used is not None:
            used["fonts"] += 1
            if used["fonts"] > MAX_FONTS:
                raise _Stop(f"{used['name']} reads more than {MAX_FONTS} fonts")
        try:
            found = _widths(ref.get_object(), deadline, used)
        except _Stop:
            raise
        except ValueError:
            found = None  # this font's text gets no positions
        if key is None:
            return found
        cache[key] = found
    return cache[key]


def _page(
    page: Any, deadline: float, cache: dict[Any, Any], used: dict[str, Any]
) -> tuple[str, list[Run], list[Item]]:
    """Return a page's text, its glyph runs and the pieces pypdf read.

    used holds the file's name, its counts so far (see usage) and a cap error.
    """
    fonts: dict[Any, Any] = {}
    for name, ref in (page.get("/Resources") or {}).get("/Font", {}).items():
        if time.monotonic() > deadline:
            raise _late()
        if (widths := _font(ref, deadline, cache, used)) is not None:
            fonts[name] = widths
    state: dict[str, Any] = {"fonts": fonts, "runs": [], "items": [], "size": 0.0}
    state["deadline"], state["used"] = deadline, used
    before, text = _visitors(state)
    out = page.extract_text(visitor_operand_before=before, visitor_text=text)
    if used["cap"] is not None:  # pypdf may swallow the error inside a form XObject
        raise used["cap"]
    return out, state["runs"], state["items"]


def pages_of(path: Path) -> list[tuple[str, list[Run], list[Item]]]:
    """Return every page of a PDF within the page, content, text and time caps."""
    deadline = time.monotonic() + MAX_SECONDS
    try:  # every stream pypdf decodes is checked first (b2p.pdf_decode)
        with guarded_decoding(deadline):
            return _pages(pypdf.PdfReader(path), path.name, deadline)
    except (TooManyForms, TooManyFonts, TooManyFilters) as exc:
        raise ValueError(f"{path.name} {exc}") from exc
    except TooSlow as exc:
        raise _late() from exc
    except _BROKEN as exc:
        raise ValueError(f"{path.name} is not a readable PDF: {exc}") from exc


def _pages(
    reader: pypdf.PdfReader, name: str, deadline: float
) -> list[tuple[str, list[Run], list[Item]]]:
    if len(reader.pages) > MAX_PAGES:
        raise ValueError(f"{name} has more than {MAX_PAGES} pages")
    content = 0
    for page in reader.pages:  # forms and fonts too: pypdf builds them first
        left = MAX_CONTENT - content
        args = (page, left, MAX_FORM_CALLS, MAX_PAGE_FONTS)
        content += page_cost(*args, deadline=deadline)
        if content > MAX_CONTENT:
            many = f"more than {MAX_CONTENT} content bytes, fonts included"
            raise ValueError(f"{name} has {many}")
    out, cache = [], dict[Any, Any]()
    used = usage(name)
    for page in reader.pages:
        out.append(_page(page, deadline, cache, used))
    return out


def read(path: Path) -> tuple[str | None, int | None, list[Any]]:
    """Return the county named in the title, the roll year and every named row."""
    return _COLUMNS.read_pages(pages_of(path), path.name)  # type: ignore[no-any-return]
