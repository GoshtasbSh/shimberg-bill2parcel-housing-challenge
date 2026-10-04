"""This module splits a statute or a Florida bill into numbered clauses.

Each clause keeps its markers as printed, its own text, its lines and its parents' text.
Session 07 made it as the second stage of the bill compiler.
"""

import os
import re
import tempfile
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from b2p.compiler.ingest import (
    HTML_START,
    PAGE_LINE,
    STATUTE_HEADER,
    BillText,
    IngestError,
    fetch_url,
    html_to_text,
    number_column,
    read_file,
)

STATUTE_URL = "https://www.flsenate.gov/Laws/Statutes/{year}/{section}"
# Design bounds on the statute year, so no bogus value reaches a URL or a file name.
_YEARS = range(1900, 2101)


class Clause(BaseModel):
    """One numbered unit with its own text, marker removed."""

    id: str
    text: str
    line_start: int | None
    line_end: int | None
    parent_context: str
    section: str | None


class _Line(NamedTuple):
    number: int
    text: str
    can_start: bool = True
    glued: bool = False


# The statute section and the bill section a clause belongs to.
_Where = tuple[str | None, int | None]


class _Open(NamedTuple):
    level: int
    token: str
    clause: Clause | None


# Subsection (7), paragraph (a), subparagraph 1., sub-subparagraph a., then (I).
# Every pattern here is ASCII only, so \d never matches a non-ASCII digit.
_LEVELS = (
    r"\(\d{1,3}[A-Za-z]?\)",
    r"\([a-z]{1,2}\)",
    r"\d{1,3}\.",
    r"[a-z]\.",
    r"\([IVX]{1,5}\)",
)
_MARKER = re.compile("((?:" + ")?(?:".join(_LEVELS) + ")?)(?:\\s+|$)(.*)", re.A)
_TOKEN = re.compile("|".join(f"({level})" for level in _LEVELS), re.A)
_STATUTE_END = re.compile(r"(?:\[\d+\]\s*)?(?:History|Note)\.", re.A)
_FOOTNOTE = re.compile(r"\[\d+\]", re.A)
_LEADING = re.compile(r"[ \t]*(\d{1,5})(?:[ \t](.*))?", re.A)
# Searched on a line with trailing blanks removed; it cannot backtrack.
_LINE_NUMBER = re.compile(r"\d{1,5}$", re.A)
# A printed line number may skip ahead a little but never goes back.
_MAX_STEP = 10
_SECTION = re.compile(r"Section (\d{1,3})\.(?!\d)\s+(.*)", re.A)
_READ = re.compile(r"\b(?:is|are) (?:created|amended) to read:$")
_INSTRUCTION_LINES = 12
_CATCHLINE = re.compile(r"(\d{1,3}\.\d{2,5})\s", re.A)
_NAMED = re.compile(r"(\d{1,3}\.\d{2,5}),? Florida Statutes", re.A)
_SECTION_NUMBER = re.compile(r"\d{1,3}\.\d{2,5}", re.A)


def clause_id(
    section: str | None, path: list[str], bill_section: int | None = None
) -> str:
    """Name a clause in Florida citation style, markers kept as printed."""
    tail = (section or "") + "".join(path)
    if bill_section is None:
        return tail
    return f"Section {bill_section}{', ' if section else ''}{tail}"


def _tokens(marker: str) -> list[tuple[int, str]]:
    """Split a marker run like (7)(a)1. into (level, token) pairs."""
    return [
        (m.lastindex - 1, m.group()) for m in _TOKEN.finditer(marker) if m.lastindex
    ]


def _marker(line: _Line, stack: list[_Open]) -> tuple[list[tuple[int, str]], str]:
    """Read the marker run that opens a line, or none for a continuation line.

    A run whose first level skips a level below the deepest open one, such as
    s. under (2), is a wrapped citation, not a new unit.
    """
    found = _MARKER.fullmatch(line.text) if line.can_start else None
    if not found or not found.group(1):
        return [], ""
    tokens = _tokens(found.group(1))
    if stack and tokens[0][0] > stack[-1].level + 1:
        return [], ""
    return tokens, found.group(2)


def _open(
    stack: list[_Open], tokens: list[tuple[int, str]], line: _Line, where: _Where
) -> Clause:
    """Push one marker run on the stack; its last token names the new clause."""
    while stack and stack[-1].level >= tokens[0][0]:
        stack.pop()
    stack.extend(_Open(level, token, None) for level, token in tokens[:-1])
    clause = Clause(
        id=clause_id(where[0], [o.token for o in stack] + [tokens[-1][1]], where[1]),
        text="",
        line_start=line.number,
        line_end=line.number,
        parent_context=" | ".join(
            o.clause.text for o in stack if o.clause and o.clause.text
        ),
        section=where[0],
    )
    stack.append(_Open(tokens[-1][0], tokens[-1][1], clause))
    return clause


def _joined(pieces: list[str]) -> str:
    return " ".join("".join(pieces).split())


def _units(
    lines: list[_Line], section: str | None, bill_section: int | None
) -> tuple[list[_Line], list[Clause]]:
    """Turn marked lines into clauses; lines before the first marker are returned."""
    preamble: list[_Line] = []
    clauses: list[Clause] = []
    # Levels rise strictly from the bottom of the stack; each entry is an open ancestor.
    stack: list[_Open] = []
    pieces: list[str] = []
    glued = False
    for line in lines:
        tokens, rest = _marker(line, stack)
        if tokens:
            if clauses:
                clauses[-1].text = _joined(pieces)
            clauses.append(_open(stack, tokens, line, (section, bill_section)))
            pieces = [rest]
        elif clauses:
            pieces += ["" if glued else " ", line.text]
            clauses[-1].line_end = line.number
        else:
            preamble.append(line)
        glued = line.glued
    if clauses:
        clauses[-1].text = _joined(pieces)
    return preamble, [c for c in clauses if c.text]


def _whole(lines: list[_Line], section: str | None, bill_section: int) -> Clause:
    """Make one clause from unnumbered lines, such as a whole section."""
    pieces = [lines[0].text]
    for before, line in zip(lines, lines[1:], strict=False):
        pieces += ["" if before.glued else " ", line.text]
    return Clause(
        id=clause_id(section, [], bill_section),
        text=_joined(pieces),
        line_start=lines[0].number,
        line_end=lines[-1].number,
        parent_context="",
        section=section,
    )


def _hyphenated(text: str) -> bool:
    """Say whether a line ends inside a word broken by a hyphen, as in single-."""
    return (
        len(text) > 1 and text[-1] == "-" and text[-2].isascii() and text[-2].isalpha()
    )


def _bill_line(index: int, line: str, column: str | None) -> _Line | None:
    """Read one line, keeping the printed line number apart from the text."""
    if column is None:
        return _Line(index + 1, line.strip())
    if column == "leading":
        lead = _LEADING.fullmatch(line)
        if not lead:
            return None
        text = (lead.group(2) or "").strip()
        return _Line(int(lead.group(1)), text, True, _hyphenated(text))
    body = line.rstrip(" \t")
    number = _LINE_NUMBER.search(body)
    if not number:
        return None
    content = body[: number.start()].rstrip(" \t")
    # In the pdf layout a unit starts with one space; wrapped lines start flush.
    starts = content.startswith(" ") and not content.startswith("  ")
    return _Line(int(number.group()), content.strip(), starts, _hyphenated(content))


def _bill_lines(text: str) -> list[_Line]:
    """Drop page headers and keep each bill line with its printed number."""
    kept = [
        (i, line)
        for i, line in enumerate(text.splitlines())
        if line.strip() and not PAGE_LINE.fullmatch(line.strip())
    ]
    column = number_column([line for _, line in kept])
    lines: list[_Line] = []
    last: int | None = None
    for index, raw in kept:
        line = _bill_line(index, raw, column)
        if line is None or (
            last is not None
            and column is not None
            and not (last < line.number <= last + _MAX_STEP)
        ):
            continue
        last = line.number
        if line.text:
            lines.append(line._replace(text=" ".join(line.text.split())))
    return lines


def _instruction_end(lines: list[_Line]) -> int | None:
    """Find the line ending an is created or is amended to read: instruction."""
    for end in range(min(len(lines), _INSTRUCTION_LINES)):
        joined = " ".join(line.text for line in lines[: end + 1])
        if lines[end].text.endswith("read:") and _READ.search(joined):
            return end
    return None


def _named_section(instruction: list[_Line], body: list[_Line]) -> str | None:
    """Take the statute number from the catchline, else from the instruction."""
    if body and (found := _CATCHLINE.match(body[0].text)):
        return found.group(1)
    named = _NAMED.findall(" ".join(line.text for line in instruction))
    return named[-1] if named else None


def _bill_section(number: int, lines: list[_Line]) -> list[Clause]:
    end = _instruction_end(lines)
    if end is None:
        intro, clauses = _units(lines, None, number)
        return ([_whole(intro, None, number)] if intro else []) + clauses
    body = lines[end + 1 :]
    section = _named_section(lines[: end + 1], body)
    catchline, clauses = _units(body, section, number)
    if clauses or not catchline:
        return clauses
    return [_whole(catchline, section, number)]


def split_bill(text: str) -> list[Clause]:
    """Split line-numbered Florida bill text into clauses, section by section."""
    sections: list[tuple[int, list[_Line]]] = []
    for line in _bill_lines(text):
        header = _SECTION.fullmatch(line.text) if line.can_start else None
        if header:
            rest = _Line(line.number, header.group(2), False, line.glued)
            sections.append((int(header.group(1)), [rest]))
        elif sections:
            sections[-1][1].append(line)
    return [c for number, lines in sections for c in _bill_section(number, lines)]


def _subsection_only(clauses: list[Clause], subsection: str | None) -> list[Clause]:
    if subsection is None:
        return clauses
    return [
        c
        for c in clauses
        if c.section and c.id.split(", ")[-1].startswith(f"{c.section}({subsection})")
    ]


def split_statute(
    text: str, section: str, *, subsection: str | None = None
) -> list[Clause]:
    """Split Florida Statutes section text, body only, from catchline to History."""
    raw = [" ".join(line.split()) for line in text.splitlines()]
    begin = next(
        (i + 1 for i, line in enumerate(raw) if line.startswith(f"{section} ")), 0
    )
    lines: list[_Line] = []
    for number, line in enumerate(raw[begin:], start=begin + 1):
        if _STATUTE_END.match(line):
            break
        if line and not _FOOTNOTE.fullmatch(line):
            lines.append(_Line(number, line))
    return _subsection_only(_units(lines, section, None)[1], subsection)


def _statute_section(bill: BillText) -> str:
    for line in bill.text.splitlines():
        if found := STATUTE_HEADER.match(line):
            return found.group(1)
    if bill.metadata.amended_sections:
        return bill.metadata.amended_sections[0]
    raise IngestError("unreadable", "no statute section number was found")


def split(bill: BillText, *, subsection: str | None = None) -> list[Clause]:
    """Split ingested text by its detected format."""
    if bill.format == "bill":
        clauses = _subsection_only(split_bill(bill.text), subsection)
    else:
        section = _statute_section(bill)
        clauses = split_statute(bill.text, section, subsection=subsection)
    if not clauses:
        raise IngestError("empty", "no numbered clause or bill section was found")
    return clauses


def _write_atomic(path: Path, data: bytes) -> None:
    """Write through a temp file in the same folder, renamed only on success."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=".b2p-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def fetch_statute(
    section: str,
    year: int,
    *,
    cache_dir: Path | None = None,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    offline: bool = False,
) -> str:
    """Return a statute section as plain text, from the cache or from flsenate.gov."""
    if type(year) is not int or year not in _YEARS:
        raise IngestError("url_not_allowed", f"{year!r} is not a statute year")
    if not isinstance(section, str) or not _SECTION_NUMBER.fullmatch(section):
        raise IngestError("url_not_allowed", f"{section!r} is not a statute number")
    if cache_dir is None:
        cache_dir = Path(os.environ.get("B2P_DATA_DIR", "data")) / "statutes"
    path = cache_dir / f"{section}-{year}.html"
    cached = path.exists()
    if not cached and offline:
        raise IngestError("fetch_failed", f"{path.name} is not cached (offline)")
    url = STATUTE_URL.format(year=year, section=section)
    data = read_file(path) if cached else fetch_url(url, handlers=handlers)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestError("unreadable", f"{path.name} is not UTF-8") from exc
    if not cached:
        _write_atomic(path, data)
    return html_to_text(text) if HTML_START.match(text) else text
