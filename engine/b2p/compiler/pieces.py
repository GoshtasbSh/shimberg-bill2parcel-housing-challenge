"""This module cuts a bill into numbered pieces and keeps, for each, its text before and
after the bill.

It reads the bill's own coding (underlined words added, struck words deleted) from the
Senate HTML or from the PDF, places every printed line in exactly one piece cut along
the bill's legal numbering, and compares the HTML and the PDF line by line. The lead
made it for step 1 of the extraction proof plan (2026-11-23): code, not the AI, proves
that every part of the bill was read, and the AI never reads deleted words as current
law.
"""

import io
import re
from collections.abc import Iterable, Sequence
from html.parser import HTMLParser
from typing import Any, Literal

from pydantic import BaseModel

from b2p.compiler.split import split_bill

Kind = Literal["same", "ins", "del"]
Run = tuple[Kind, str]

# Senate HTML marks added words <u class="Insert"> and deleted words <s class="Remove">;
# the generic tags carry the same meaning in other bill HTML.
_INS_TAGS = {"u", "ins"}
_DEL_TAGS = {"s", "strike", "del"}
_SKIP_TAGS = {"script", "style", "head", "title", "sup"}
_LEADING_NUMBER = re.compile(r"\s*(\d{1,5})(?=\s|$)")
_REFERENCE = re.compile(
    r"\b(subsection|paragraph|subparagraph)\s+(\([0-9a-z]+\)|\d+\.)"
)
_STATUTE = re.compile(r"\d+\.\d+[a-z]?")
_MARKS = re.compile(r"\([0-9a-z]+\)|\d+\.")
_DEFINES = re.compile(r"\bthe terms?\b|\bAs used in\b", re.IGNORECASE)
_SECTION_HEAD = re.compile(r"Section (\d+)\.(?:\s|$)")
FRONT = "front matter"

# PDF coding marks are thin filled rectangles or lines. The position of a mark against
# the glyph box tells strike-through (through the letters) from underline (at the foot).
# Design bounds, calibrated on Senate PDFs and checked against the HTML by cross_check.
_MARK_MAX_HEIGHT = 2.0
_STRIKE_BAND = (0.25, 0.80)
_UNDERLINE_BAND = (0.80, 1.35)
_ROW_TOLERANCE = 2.0
_NUMBER_GAP = 4.0


class MarkedLine(BaseModel):
    """One printed bill line: its number, page and runs of unchanged, added or
    deleted text."""

    number: int
    page: int | None = None
    runs: list[Run]

    def _text(self, keep: set[str]) -> str:
        return " ".join("".join(t for k, t in self.runs if k in keep).split())

    @property
    def after(self) -> str:
        """The line as the law reads with the bill: deleted words dropped."""
        return self._text({"same", "ins"})

    @property
    def before(self) -> str:
        """The line as the law read before the bill: added words dropped."""
        return self._text({"same", "del"})

    @property
    def changed(self) -> bool:
        return any(k != "same" and t.strip() for k, t in self.runs)


class Piece(BaseModel):
    """One numbered unit of the bill with every printed line from its start to the
    next unit."""

    id: str
    section: str | None
    line_start: int
    line_end: int
    pages: list[int]
    text: str
    parent_context: str
    before: str
    after: str
    changed: bool
    inserted: list[str]
    deleted: list[str]
    refers_to: list[str] = []
    refers_outside: list[str] = []
    definitions: list[str] = []


class Ledger(BaseModel):
    """All pieces of one bill; uncovered lists printed lines no piece holds (must be
    empty)."""

    source: str
    pieces: list[Piece]
    uncovered: list[int]
    warnings: list[str]


def _merge(runs: Iterable[Run]) -> list[Run]:
    out: list[Run] = []
    for kind, text in runs:
        if not text:
            continue
        if out and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + text)
        else:
            out.append((kind, text))
    return out


def _drop_number(runs: list[Run]) -> tuple[int, list[Run]] | None:
    """Take the leading printed line number off a line's runs, or None if it has
    none."""
    full = "".join(t for _, t in runs)
    found = _LEADING_NUMBER.match(full)
    if not found:
        return None
    cut = found.end()
    rest: list[Run] = []
    for kind, text in runs:
        if cut >= len(text):
            cut -= len(text)
            continue
        rest.append((kind, text[cut:]))
        cut = 0
    return int(found.group(1)), _merge(rest)


class _Marked(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.runs: list[Run] = []
        self.stack: list[str] = []

    def _kind(self) -> Kind | None:
        if any(t in _SKIP_TAGS for t in self.stack):
            return None
        for tag in reversed(self.stack):
            if tag in _DEL_TAGS:
                return "del"
            if tag in _INS_TAGS:
                return "ins"
        return "same"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        cls = dict(attrs).get("class") or ""
        if tag == "u" or cls == "Insert":
            tag = "u"
        elif cls == "Remove":
            tag = "s"
        if tag not in ("br", "meta", "link", "img", "hr", "input"):
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == tag or (tag == "span" and self.stack[i] in ("u", "s")):
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        kind = self._kind()
        if kind is not None:
            self.runs.append((kind, data))


def _lines_from_runs(runs: Sequence[Run]) -> list[list[Run]]:
    lines: list[list[Run]] = [[]]
    for kind, text in runs:
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                lines.append([])
            if part:
                lines[-1].append((kind, part))
    return lines


_MAX_STEP = 50


def _in_step(lines: list[MarkedLine]) -> list[MarkedLine]:
    """Keep the lines whose printed numbers follow each other; a stray numbered header
    (a year) is dropped because the next number does not follow it."""
    kept: list[MarkedLine] = []
    for k, line in enumerate(lines):
        nxt = lines[k + 1].number if k + 1 < len(lines) else None
        if not kept:
            ok = nxt is None or line.number < nxt <= line.number + _MAX_STEP
        else:
            ok = kept[-1].number < line.number <= kept[-1].number + _MAX_STEP
        if ok:
            kept.append(line)
    return kept


def html_marked_lines(html: str) -> list[MarkedLine]:
    """Every printed line of a bill's HTML with its added and deleted words."""
    parser = _Marked()
    parser.feed(html)
    parser.close()
    out: list[MarkedLine] = []
    for raw in _lines_from_runs(parser.runs):
        found = _drop_number(_merge(raw))
        if found:
            out.append(MarkedLine(number=found[0], runs=found[1]))
    return _in_step(out)


def _char_kind(char: dict[str, Any], marks: list[tuple[float, float, float]]) -> Kind:
    top, bottom = float(char["top"]), float(char["bottom"])
    height = bottom - top or 1.0
    centre = (float(char["x0"]) + float(char["x1"])) / 2
    for x0, x1, y in marks:
        if x0 - 0.5 <= centre <= x1 + 0.5:
            rel = (y - top) / height
            if _STRIKE_BAND[0] <= rel < _STRIKE_BAND[1]:
                return "del"
            if _UNDERLINE_BAND[0] <= rel <= _UNDERLINE_BAND[1]:
                return "ins"
    return "same"


def _page_marks(page: object) -> list[tuple[float, float, float]]:
    shapes = list(getattr(page, "rects", [])) + list(getattr(page, "lines", []))
    return [
        (float(s["x0"]), float(s["x1"]), (float(s["top"]) + float(s["bottom"])) / 2)
        for s in shapes
        if abs(float(s["bottom"]) - float(s["top"])) <= _MARK_MAX_HEIGHT
        and float(s["x1"]) - float(s["x0"]) > 1.0
    ]


def _rows(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (round(float(w["top"])), float(w["x0"]))):
        if (
            rows
            and abs(float(rows[-1][0]["top"]) - float(word["top"])) <= _ROW_TOLERANCE
        ):
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(r, key=lambda w: float(w["x0"])) for r in rows]


def _word_runs(
    word: dict[str, Any], marks: list[tuple[float, float, float]]
) -> list[Run]:
    return _merge((_char_kind(c, marks), str(c["text"])) for c in word["chars"])


def pdf_marked_lines(data: bytes) -> list[MarkedLine]:
    """Every printed line of a bill PDF with its added (underlined) and deleted
    (struck) words.

    A row counts as a bill line when its leftmost word is a number standing apart
    from the text, as the Senate prints line numbers; headers, footers and the
    coding legend are not.
    """
    import pdfplumber

    out: list[MarkedLine] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            marks = _page_marks(page)
            words = page.extract_words(return_chars=True, keep_blank_chars=False)
            for row in _rows(words):
                first = row[0]
                if not str(first["text"]).isdigit():
                    continue
                if (
                    len(row) > 1
                    and float(row[1]["x0"]) - float(first["x1"]) < _NUMBER_GAP
                ):
                    continue
                number = int(first["text"])
                runs: list[Run] = []
                for k, word in enumerate(row[1:]):
                    parts = _word_runs(word, marks)
                    if k:
                        prev, nxt = runs[-1][0], parts[0][0]
                        runs.append((prev if prev == nxt else "same", " "))
                    runs.extend(parts)
                out.append(MarkedLine(number=number, page=page_no, runs=_merge(runs)))
    return _in_step(out)


def cross_check(a: Sequence[MarkedLine], b: Sequence[MarkedLine]) -> list[str]:
    """Name every line where two readings of one bill (HTML and PDF) differ, before
    or after."""
    left = {ln.number: ln for ln in a}
    right = {ln.number: ln for ln in b}
    found: list[str] = []
    for number in sorted(set(left) | set(right)):
        x, y = left.get(number), right.get(number)
        if x is None or y is None:
            found.append(
                f"line {number} missing from {'first' if x is None else 'second'}"
            )
            continue
        for side in ("before", "after"):
            # The Senate HTML drops a word-break hyphen at a line end that
            # the PDF prints.
            if getattr(x, side).rstrip("-") != getattr(y, side).rstrip("-"):
                found.append(
                    f"line {number} {side}: {getattr(x, side)!r} != "
                    f"{getattr(y, side)!r}"
                )
                break
    return found


def _layout(lines: Sequence[MarkedLine]) -> str:
    return "\n".join(f"{ln.number:>5}  {ln.after}" for ln in lines)


def build_pieces(lines: Sequence[MarkedLine], *, source: str) -> Ledger:
    """Cut the bill along its legal numbering; every printed line goes to exactly
    one piece.

    The pieces are the clauses split_bill finds in the after text. Each runs from
    its first line to the line before the next piece, so a fully deleted line still
    has an owner, and the lines before Section 1 (title and enacting clause) form
    the front matter piece.
    """
    warnings: list[str] = []
    clauses = sorted(
        (c for c in split_bill(_layout(lines), warnings) if c.line_start is not None),
        key=lambda c: (c.line_start or 0, c.line_end or 0),
    )
    by_number = {ln.number: ln for ln in lines}
    last = max(by_number) if by_number else 0
    # A bill section opens with its instruction ("Section 2. ... is amended to read:"),
    # which split_bill keeps out of the clauses; it is a piece of its own.
    heads = [
        (ln.number, f"Section {m.group(1)}", None, "", "")
        for ln in lines
        if (m := _SECTION_HEAD.match(ln.after))
    ]
    found = sorted(
        heads
        + [
            (c.line_start or 1, c.id, c.section, c.text, c.parent_context)
            for c in clauses
        ],
        key=lambda s: s[0],
    )
    starts: list[tuple[int, str, str | None, str, str]] = []
    if found and found[0][0] > 1:
        starts.append((1, FRONT, None, "", ""))
    for head in found:
        if starts and starts[-1][0] == head[0]:
            if not starts[-1][1].startswith("Section ") or starts[-1][3]:
                warnings.append(f"same_start_line {head[0]} {head[1]}")
                continue
            starts.pop()  # a clause opening on the section's own line names the piece
        starts.append(head)
    out: list[Piece] = []
    for i, (start, pid, section, text, context) in enumerate(starts):
        end = starts[i + 1][0] - 1 if i + 1 < len(starts) else last
        held = [by_number[n] for n in range(start, end + 1) if n in by_number]
        out.append(
            Piece(
                id=pid,
                section=section,
                line_start=start,
                line_end=end,
                pages=sorted({ln.page for ln in held if ln.page is not None}),
                text=text or " ".join(ln.after for ln in held if ln.after),
                parent_context=context,
                before=" ".join(ln.before for ln in held if ln.before),
                after=" ".join(ln.after for ln in held if ln.after),
                changed=any(ln.changed for ln in held),
                inserted=[
                    t.strip()
                    for ln in held
                    for k, t in ln.runs
                    if k == "ins" and t.strip()
                ],
                deleted=[
                    t.strip()
                    for ln in held
                    for k, t in ln.runs
                    if k == "del" and t.strip()
                ],
            )
        )
    _add_context(out)
    covered = {n for p in out for n in range(p.line_start, p.line_end + 1)}
    uncovered = [n for n in range(1, last + 1) if n not in covered]
    return Ledger(source=source, pieces=out, uncovered=uncovered, warnings=warnings)


def _path(pid: str) -> tuple[str, list[str]] | None:
    """A piece id's statute section and its markers: "Section 1, 125.01055(7)(d)1."
    gives ("125.01055", ["(7)", "(d)", "1."])."""
    if ", " not in pid:
        return None
    path = pid.split(", ", 1)[1]
    section = _STATUTE.match(path)
    if not section:
        return None
    return section.group(), _MARKS.findall(path[section.end() :])


def _add_context(out: list[Piece]) -> None:
    """Fill refers_to (pieces a piece cites by subsection, paragraph or subparagraph,
    resolved inside its own statute section), refers_outside (cited units the bill does
    not contain, to be read from the current statute) and definitions (pieces of the
    same subsection that define a term, since Florida defines terms "for purposes of
    this subsection")."""
    paths = {p.id: _path(p.id) for p in out}

    def under(section: str, marks: list[str]) -> list[str]:
        prefix = section + "".join(marks)
        return [
            pid
            for pid, found in paths.items()
            if found and (found[0] + "".join(found[1])).startswith(prefix)
        ]

    depth = {"subsection": 0, "paragraph": 1, "subparagraph": 2}
    for piece in out:
        found = paths[piece.id]
        if not found:
            continue
        section, marks = found
        refs: list[str] = []
        outside: list[str] = []
        for m in _REFERENCE.finditer(piece.after):
            level = depth[m.group(1)]
            if len(marks) >= level:
                target = marks[:level] + [m.group(2)]
                hits = under(section, target)
                if hits:
                    refs += hits
                else:
                    outside.append(section + "".join(target))
        piece.refers_to = [r for r in dict.fromkeys(refs) if r != piece.id]
        piece.refers_outside = list(dict.fromkeys(outside))
        if marks:
            piece.definitions = [
                pid
                for pid in under(section, marks[:1])
                if pid != piece.id
                and _DEFINES.search(next(p.after for p in out if p.id == pid))
            ]
