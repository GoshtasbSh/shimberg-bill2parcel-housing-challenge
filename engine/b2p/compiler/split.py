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
    _HEADER,
    _HTML_START,
    _PAGE_LINE,
    BillText,
    IngestError,
    _number_column,
    _read_file,
    fetch_url,
    html_to_text,
)

STATUTE_URL = "https://www.flsenate.gov/Laws/Statutes/{year}/{section}"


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


# Subsection (7), paragraph (a), subparagraph 1., sub-subparagraph a., then (I).
_LEVELS = (
    r"\(\d{1,3}[A-Za-z]?\)",
    r"\([a-z]{1,2}\)",
    r"\d{1,3}\.",
    r"[a-z]\.",
    r"\([IVX]{1,5}\)",
)
_MARKER = re.compile("((?:" + ")?(?:".join(_LEVELS) + ")?)(?:\\s+|$)(.*)")
_TOKEN = re.compile("|".join(f"({level})" for level in _LEVELS))
_STATUTE_END = re.compile(r"(?:\[\d+\]\s*)?(?:History|Note)\.")
_FOOTNOTE = re.compile(r"\[\d+\]")
_LEADING = re.compile(r"[ \t]*(\d{1,5})(?:[ \t](.*))?")
_TRAILING = re.compile(r"(.*?)[ \t]*(\d{1,5})[ \t]*")
# A printed line number may skip ahead a little but never goes back.
_MAX_STEP = 10
_SECTION = re.compile(r"Section (\d{1,3})\.(?!\d)\s+(.*)")
_READ = re.compile(r"\b(?:is|are) (?:created|amended) to read:$")
_INSTRUCTION_LINES = 12
_CATCHLINE = re.compile(r"(\d{1,3}\.\d{2,5})\s")
_NAMED = re.compile(r"(\d{1,3}\.\d{2,5}),? Florida Statutes")
_SECTION_NUMBER = re.compile(r"\d{1,3}\.\d{2,5}")


def clause_id(
    section: str | None, path: list[str], bill_section: int | None = None
) -> str:
    """Name a clause in Florida citation style, markers kept as printed."""
    tail = (section or "") + "".join(path)
    if bill_section is None:
        return tail
    return (
        f"Section {bill_section}, {tail}"
        if section
        else f"Section {bill_section}{tail}"
    )


def _tokens(marker: str) -> list[tuple[int, str]]:
    """Split a marker run like (7)(a)1. into (level, token) pairs."""
    return [
        (m.lastindex - 1, m.group()) for m in _TOKEN.finditer(marker) if m.lastindex
    ]


def _join(text: str, line: _Line, glued: bool) -> str:
    if not text:
        return line.text
    return text + line.text if glued else f"{text} {line.text}"


def _units(
    lines: list[_Line], section: str | None, bill_section: int | None
) -> tuple[list[_Line], list[Clause]]:
    """Turn marked lines into clauses; lines before the first marker are returned."""
    preamble: list[_Line] = []
    clauses: list[Clause] = []
    stack: list[tuple[int, str, Clause | None]] = []
    current: Clause | None = None
    glued = False
    for line in lines:
        found = _MARKER.fullmatch(line.text) if line.can_start else None
        if not found or not found.group(1):
            if current is None:
                preamble.append(line)
            else:
                current.text = _join(current.text, line, glued)
                current.line_end = line.number
            glued = line.glued
            continue
        tokens = _tokens(found.group(1))
        while stack and stack[-1][0] >= tokens[0][0]:
            stack.pop()
        for at, (level, token) in enumerate(tokens):
            path = [t for _, t, _ in stack] + [token]
            context = " | ".join(c.text for _, _, c in stack if c and c.text)
            current = None
            if at == len(tokens) - 1:
                current = Clause(
                    id=clause_id(section, path, bill_section),
                    text=found.group(2),
                    line_start=line.number,
                    line_end=line.number,
                    parent_context=context,
                    section=section,
                )
                clauses.append(current)
            stack.append((level, token, current))
        glued = line.glued
    for clause in clauses:
        clause.text = " ".join(clause.text.split())
    return preamble, [c for c in clauses if c.text]


def _text(lines: list[_Line]) -> str:
    text, glued = "", False
    for line in lines:
        text, glued = _join(text, line, glued), line.glued
    return " ".join(text.split())


def _whole(lines: list[_Line], section: str | None, bill_section: int) -> Clause:
    """Make one clause from unnumbered lines, such as a whole section."""
    return Clause(
        id=clause_id(section, [], bill_section),
        text=_text(lines),
        line_start=lines[0].number,
        line_end=lines[-1].number,
        parent_context="",
        section=section,
    )


def _bill_line(index: int, line: str, column: str | None) -> _Line | None:
    """Read one line, keeping the printed line number apart from the text."""
    if column is None:
        return _Line(index + 1, line.strip())
    if column == "leading":
        lead = _LEADING.fullmatch(line)
        return (
            _Line(int(lead.group(1)), (lead.group(2) or "").strip()) if lead else None
        )
    trail = _TRAILING.fullmatch(line)
    if not trail:
        return None
    content = trail.group(1)
    # In the pdf layout a unit starts with one space; wrapped lines start flush.
    starts = content.startswith(" ") and not content.startswith("  ")
    return _Line(int(trail.group(2)), content.strip(), starts, content.endswith("-"))


def _bill_lines(text: str) -> list[_Line]:
    """Drop page headers and keep each bill line with its printed number."""
    kept = [
        (i, line)
        for i, line in enumerate(text.splitlines())
        if line.strip() and not _PAGE_LINE.fullmatch(line.strip())
    ]
    column = _number_column([line for _, line in kept])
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
        if found := _HEADER.match(line):
            return found.group(1)
    if bill.metadata.amended_sections:
        return bill.metadata.amended_sections[0]
    raise IngestError("unreadable", "no statute section number was found")


def split(bill: BillText, *, subsection: str | None = None) -> list[Clause]:
    """Split ingested text by its detected format."""
    if bill.format == "bill":
        return _subsection_only(split_bill(bill.text), subsection)
    return split_statute(bill.text, _statute_section(bill), subsection=subsection)


def _cache_dir(cache_dir: Path | None) -> Path:
    if cache_dir is not None:
        return cache_dir
    return Path(os.environ.get("B2P_DATA_DIR", "data")) / "statutes"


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
    if not isinstance(year, int) or not _SECTION_NUMBER.fullmatch(section):
        raise IngestError("url_not_allowed", f"{section!r} is not a statute number")
    path = _cache_dir(cache_dir) / f"{section}-{year}.html"
    if path.exists():
        data = _read_file(path)
    elif offline:
        raise IngestError("fetch_failed", f"{path.name} is not cached (offline)")
    else:
        url = STATUTE_URL.format(year=year, section=section)
        data = fetch_url(url, handlers=handlers)
        _write_atomic(path, data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestError("unreadable", f"{path.name} is not UTF-8") from exc
    return html_to_text(text) if _HTML_START.match(text) else text
