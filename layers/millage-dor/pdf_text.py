"""This helper reads a DOR taxing authority code (TACD) PDF for millage-dor.

It reads each row's text, then places every millage part under the column header it
sits below, using glyph positions from the PDF, so each part gets its authority name.
It caps pages, content, characters, font widths, line length and time, and checks
every line's length before any pattern runs on it. Session 03 made it.
"""

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pypdf

# Chosen reading limits, far above the real file (2026-10-04): the 2025 Alachua TACD PDF
# has 1 page, 31,844 bytes of page content, 1,485 characters, lines up to 139.
MAX_LINE = 300
MAX_PAGES = 100
MAX_TEXT = 1_000_000
MAX_CONTENT = 5_000_000
MAX_SECONDS = 30.0
# Chosen cap on form XObject calls ('Do') per file, far above all 58 2025 TACD PDFs
# (measured 2026-10-05): 193 calls in all, at most 64 in one file (Flagler 26, Leon 18).
MAX_FORM_CALLS = 1_000
# Chosen font limits, far above all 58 2025 TACD PDFs (measured 2026-10-05): at most
# 2,284 /W items and 4,527 glyph widths in one font. 100,000 is pypdf 6.19.0's own
# MAX_WIDTH_ENTRY_COUNT; this reader checks it before it expands any range.
MAX_W_ITEMS = 20_000
MAX_WIDTHS = 100_000
# The column headers of the 2025 Alachua TACD PDF (opened 2026-10-04) as group, label.
# Each group heading (County, Library, School, City, WMD) is centered over its labels
# to 0.3 points there; the name of a part is its group and label.
COLUMNS = [("County", label) for label in ("Operating", "Children's Trust")]
COLUMNS += [("County", f"MSTU-{label}") for label in ("Unincorp", "Law", "Fire")]
COLUMNS += [("Library", "Operating"), ("Library", "Debt")]
COLUMNS += [("School", label) for label in ("Required Local", "Discretionary", "Debt")]
COLUMNS += [("City", "Operating"), ("WMD", "Suwannee"), ("WMD", "Saint Johns")]
GAP = 200  # a TJ gap this wide (1/1000 of the font size) ends a number; real: 554+
_START = re.compile(r"\d{3,4} [\d,]+ ")  # a line that looks like a TACD row
_LEAD = re.compile(r"(\d{4}) ([\d,]+) \S")
_PART = re.compile(r"\d+\.\d{4}")
_TITLE = re.compile(r"TAXING AUTHORITY CODE DESCRIPTION - (.+?) COUNTY")
_ROLL = re.compile(r"(\d{4}) (?:FINAL|PRELIMINARY) TAX ROLL")
_BROKEN = (pypdf.errors.PyPdfError, OSError, KeyError, TypeError, IndexError,
           AttributeError, RecursionError, ZeroDivisionError)  # fmt: skip
Row = tuple[str, int, str, list[float], list[str]]
Run = tuple[float, float, float]  # y, left x, right x of glyphs drawn without a gap
Item = tuple[float, float, str]  # y, left x, text of one piece pypdf reads


class _Late(ValueError):
    """Reading ran past the time cap; unlike a bad font, this stops the whole file."""


def _late() -> _Late:
    return _Late(f"reading took longer than {MAX_SECONDS} seconds")


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Return a dictionary entry with references followed (real TACD fonts use them)."""
    value = obj.get(key, default)  # pypdf's .get leaves a reference unresolved
    return value.get_object() if hasattr(value, "get_object") else value


def _widths(font: Any, deadline: float) -> tuple[dict[int, float], float, int]:
    """Return glyph widths by code, the default width and the bytes per code."""
    if _get(font, "/Subtype") != "/Type0":
        first, widths = int(_get(font, "/FirstChar", 0)), _get(font, "/Widths")
        if widths is None:
            raise ValueError("a font has no glyph widths")
        if len(widths) > MAX_WIDTHS:
            raise ValueError(f"a font has more than {MAX_WIDTHS} glyph widths")
        return {first + i: float(w.get_object()) for i, w in enumerate(widths)}, 0.0, 1
    if _get(font, "/Encoding") != "/Identity-H":
        raise ValueError("a font is not Identity-H encoded")
    desc = font["/DescendantFonts"][0].get_object()
    w = _get(desc, "/W", [])
    if len(w) > MAX_W_ITEMS:
        raise ValueError(f"a font has more than {MAX_W_ITEMS} /W items")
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


def _font(ref: Any, deadline: float, cache: dict[Any, Any]) -> Any:
    """Return a font's widths, read once per file when pages share a font reference.

    An inline font has no stable identity, so it is read each time, not cached.
    """
    key = (ref.idnum, ref.generation) if hasattr(ref, "idnum") else None
    if key is None or key not in cache:
        try:
            found = _widths(ref.get_object(), deadline)
        except _Late:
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

    used holds the file's name, its characters and form calls so far and a cap error.
    """
    fonts: dict[Any, Any] = {}
    for name, ref in (page.get("/Resources") or {}).get("/Font", {}).items():
        if (widths := _font(ref, deadline, cache)) is not None:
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
    try:
        reader = pypdf.PdfReader(path)
        if len(reader.pages) > MAX_PAGES:
            raise ValueError(f"{path.name} has more than {MAX_PAGES} pages")
        content = 0
        for page in reader.pages:
            stream = page.get_contents()
            content += len(stream.get_data()) if stream is not None else 0
            if content > MAX_CONTENT:
                raise ValueError(
                    f"{path.name} has more than {MAX_CONTENT} content bytes"
                )
        out, cache = [], dict[Any, Any]()
        used = {"name": path.name, "chars": 0, "forms": 0, "cap": None}
        for page in reader.pages:
            out.append(_page(page, deadline, cache, used))
    except _BROKEN as exc:
        raise ValueError(f"{path.name} is not a readable PDF: {exc}") from exc
    return out


def split_row(line: str, where: str) -> tuple[str, int, str, list[float]]:
    """Split 'code count name parts... total' in linear time; raise when odd or long."""
    if len(line) > MAX_LINE:
        raise ValueError(f"{where}: a TACD line is longer than {MAX_LINE} characters")
    words = line.split(" ")
    end = len(words)
    while end > 3 and _PART.fullmatch(words[end - 1]):
        end -= 1
    name = words[2:end]
    if not _LEAD.match(line) or len(words) - end < 2 or not name or "" in name:
        raise ValueError(f"{where}: cannot read the TACD line {line[:80]!r}")
    numbers = [float(w) for w in words[end:]]
    return words[0], int(words[1].replace(",", "")), " ".join(name), numbers


def _by_line(runs: list[Run], items: list[Item]) -> dict[float, tuple[list, list]]:
    """Group runs and pieces by their line (y), each sorted left to right."""
    lines: dict[float, tuple[list, list]] = {}
    for run in runs:
        lines.setdefault(run[0], ([], []))[0].append(run)
    for item in items:
        lines.setdefault(item[0], ([], []))[1].append(item)
    return {
        y: (sorted(r, key=lambda r: r[1]), sorted(i)) for y, (r, i) in lines.items()
    }


def _header(
    lines: dict[float, tuple[list, list]], where: str
) -> list[tuple[float, float]]:
    """Return the left and right x of each column header label, in COLUMNS order."""
    want = [label for _, label in COLUMNS]
    for runs, items in lines.values():
        if [t.replace("\u2019", "'") for _, _, t in items] != want:
            continue
        spans = [[r[1:] for r in runs if abs(r[1] - i[1]) < 0.5] for i in items]
        if all(len(s) == 1 for s in spans):
            return [s[0] for s in spans]
    raise ValueError(f"{where}: the TACD column header changed or has no glyph widths")


def _names(row: tuple[str, int, str, list[float]], starts: dict[str, list[list[Run]]],
           header: list[tuple[float, float]], where: str) -> list[str]:  # fmt: skip
    """Return the column name of each part of a row from where its glyphs sit."""
    code, _, _, numbers = row
    found = starts.get(code, [])
    if len(found) != 1 or len(found[0]) != len(numbers) + 3:  # code, count, name
        raise ValueError(f"{where}: cannot place the parts of code {code} in columns")
    names = []
    for _, left, right in found[0][3:-1]:
        under = [i for i, (a, b) in enumerate(header) if left < b and a < right]
        if len(under) != 1:
            raise ValueError(
                f"{where}: a part of code {code} is under {len(under)} columns"
            )
        names.append(" ".join(COLUMNS[under[0]]))
    if len(set(names)) != len(names):
        raise ValueError(f"{where}: two parts of code {code} share a column")
    return names


def read(path: Path) -> tuple[str | None, int | None, list[Row]]:
    """Return the county named in the title, the roll year and every named row."""
    pages = pages_of(path)
    texts = [[ln.strip() for ln in page[0].splitlines()] for page in pages]
    if any(len(ln) > MAX_LINE for lines in texts for ln in lines):  # before any regex
        raise ValueError(
            f"{path.name}: a TACD line is longer than {MAX_LINE} characters"
        )
    every = [ln for lines in texts for ln in lines]
    title = next((m for ln in every if (m := _TITLE.search(ln))), None)
    roll = next((m for ln in every if (m := _ROLL.search(ln))), None)
    out: list[Row] = []
    for (_, runs, items), lines in zip(pages, texts, strict=True):
        for ln in lines:  # a digit line that is not a row would drop a code silently
            if ln[:1].isdigit() and not _START.match(ln) and not _ROLL.fullmatch(ln):
                raise ValueError(f"{path.name}: cannot read the TACD line {ln[:80]!r}")
        rows = [split_row(ln, path.name) for ln in lines if _START.match(ln)]
        lines_at = _by_line(runs, items)
        header = _header(lines_at, path.name) if rows else []
        starts: dict[str, list[list[Run]]] = {}  # each line's runs by its first piece
        for line_runs, line_items in lines_at.values():
            if line_items:
                starts.setdefault(line_items[0][2], []).append(line_runs)
        out += [(*r, _names(r, starts, header, path.name)) for r in rows]
    return title and title[1], roll and int(roll[1]), out
