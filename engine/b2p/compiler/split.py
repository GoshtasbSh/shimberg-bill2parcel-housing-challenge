"""This module splits a statute or a Florida bill into numbered clauses.

Each clause keeps its markers as printed, its own text, its lines and its parents' text.
Session 07 made it as the second stage of the bill compiler.
"""

import os
import re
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
from b2p.io import atomic_write

# Florida statute-citation adapter (06-DESIGN D-2.7: a state adapter, not a state
# constant): the Florida Senate URL of a cited section. fetch_url gates it, like
# every fetch, by ingest.check_url against the active pack's bill_hosts, so under
# another pack this URL is refused, never fetched.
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
    """A bill line and its printed number; can_start says a marker may open a unit.

    glued says the line ends in a word broken by a hyphen.
    """

    number: int
    text: str
    can_start: bool = True
    glued: bool = False


# The statute section and the bill section a clause belongs to.
_Where = tuple[str | None, int | None]


class _Open(NamedTuple):
    """An open ancestor on the stack: its level, its printed token, its clause."""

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
# A level may print twice, as in (o)(k) or b.a.: a PDF keeps the struck old number.
_MARKER = re.compile("((?:" + "){0,2}(?:".join(_LEVELS) + "){0,2})(?:\\s+|$)(.*)", re.A)
_NOT_MARKERS = ("e.g.", "i.e.")
_TOKEN = re.compile("|".join(f"({level})" for level in _LEVELS), re.A)
_STATUTE_END = re.compile(r"(?:\[\d+\]\s*)?(?:History|Note)\.", re.A)
_FOOTNOTE = re.compile(r"\[\d+\]", re.A)
_LEADING = re.compile(r"[ \t]*(\d{1,5})(?:[ \t](.*))?", re.A)
# Searched on a line with trailing blanks removed; it cannot backtrack.
_LINE_NUMBER = re.compile(r"\d{1,5}$", re.A)
# A printed line number may skip ahead a little but never goes back.
_MAX_STEP = 10
_SECTION = re.compile(r"Section (\d{1,3})\.(?!\d)\s+(.*)", re.A)
# An instruction ends "to read:" and says what it does, as in "are added to".
_READ = re.compile(r"\b(?:created|amended|added|reenacted)\b", re.A)
_INSTRUCTION_LINES = 12
_CATCHLINE = re.compile(r"(\d{1,3}\.\d{2,5})\s", re.A)
_NAMED = re.compile(r"(\d{1,3}\.\d{2,5}),? Florida Statutes", re.A)
_SECTION_NUMBER = re.compile(r"\d{1,3}\.\d{2,5}", re.A)
# A clause whose text ends in one of these has finished its sentence.
_SENTENCE_END = ".:;?!"


def clause_id(
    section: str | None, path: list[str], bill_section: int | None = None
) -> str:
    """Name a clause in Florida citation style, markers kept as printed."""
    tail = (section or "") + "".join(path)
    if bill_section is None:
        return tail
    return f"Section {bill_section}{', ' if section else ''}{tail}"


def _tokens(marker: str) -> list[tuple[int, str]]:
    """Split a marker run like (7)(a)1. into (level, token) pairs.

    Of two tokens at one level the first is the new number; the struck one is dropped.
    """
    pairs = [
        (m.lastindex - 1, m.group()) for m in _TOKEN.finditer(marker) if m.lastindex
    ]
    return [p for k, p in enumerate(pairs) if k == 0 or pairs[k - 1][0] != p[0]]


def _marker(
    line: _Line, stack: list[_Open]
) -> tuple[list[tuple[int, str]], str] | None:
    """Read the marker run that opens a line, or none for a continuation line.

    A lone letter such as s. followed by a statute number, as in s. 420.0004, is
    a wrapped citation. A run whose first level skips a level below the deepest
    open one is folded into its parent too, but returns None so it is reported.
    """
    found = _MARKER.fullmatch(line.text) if line.can_start else None
    if not found or found.group(1) in ("", *_NOT_MARKERS):
        return [], ""
    tokens = _tokens(found.group(1))
    lone_letter = len(tokens) == 1 and tokens[0][0] == 3
    if lone_letter and _SECTION_NUMBER.match(found.group(2)):
        return [], ""
    if stack and tokens[0][0] > stack[-1].level + 1:
        return None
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


def _join(lines: Sequence[_Line]) -> str:
    """Join lines with one space, or none after a word broken by a hyphen."""
    pieces = [lines[0].text]
    for before, line in zip(lines, lines[1:], strict=False):
        pieces += ["" if before.glued else " ", line.text]
    return " ".join("".join(pieces).split())


_WRAPPED_REFERENCE = re.compile(
    r"\b(?:(?:sub-)*sub)?(?:paragraph|section)s?\s*$|\bss?\.\s*$", re.IGNORECASE
)


def _units(
    lines: list[_Line],
    section: str | None,
    bill_section: int | None,
    warnings: list[str] | None = None,
) -> tuple[list[_Line], list[Clause]]:
    """Turn marked lines into clauses; lines before the first marker are returned.

    A level-skipping marker line kept in its parent's text is named in warnings.
    A bare marker line that gets no text and no child, after a sentence left open,
    is a wrapped number such as the 1. of February 1., so it stays in that text.
    """
    preamble: list[_Line] = []
    clauses: list[Clause] = []
    # Levels rise strictly from the bottom of the stack; each entry is an open ancestor.
    stack: list[_Open] = []
    own: list[_Line] = []
    # The clause before the open one with its lines, and, when the open one began
    # as a bare marker, that marker line and the stack as it was before it.
    before: tuple[Clause, list[_Line]] | None = None
    bare: tuple[_Line, list[_Open]] | None = None
    # Deliberate: each clause is made empty, then its text and line_end are set
    # in place as its lines arrive, so the stack can hold it as a parent.
    prev = ""
    for line in lines:
        # A line that opens with a number right after "... sub-subparagraph" or
        # "... s." is a cross-reference wrapped to the line start, not a marker.
        found = (
            ([], line.text) if _WRAPPED_REFERENCE.search(prev) else _marker(line, stack)
        )
        prev = line.text
        if found is None and warnings is not None:
            warnings.append(f"skipped_level_marker {line.number}")
        tokens, rest = found or ([], "")
        if tokens:
            if clauses:
                before = _close(clauses, own, before, bare, stack, tokens[0][0])
            bare = None if rest else (line, stack[:])
            clauses.append(_open(stack, tokens, line, (section, bill_section)))
            own = [line._replace(text=rest)]
        elif clauses:
            own.append(line)
            clauses[-1].line_end = line.number
        else:
            preamble.append(line)
    if clauses:
        _close(clauses, own, before, bare, stack, None)
    return preamble, [c for c in clauses if c.text]


def _close(
    clauses: list[Clause],
    own: list[_Line],
    before: tuple[Clause, list[_Line]] | None,
    bare: tuple[_Line, list[_Open]] | None,
    stack: list[_Open],
    next_level: int | None,
) -> tuple[Clause, list[_Line]]:
    """Set the last clause's text, or fold a wrapped bare marker into the one before.

    A bare marker folds back when it got no text, the next marker (if any) is not
    its child, and the clause before ends without sentence punctuation, as in
    annually by February then 1. on the next line. The stack is put back as it was.
    Returns the clause now last, with its lines.
    """
    if bare is not None and before is not None and len(own) == 1:
        clause, lines = before
        line, saved = bare
        child = next_level is not None and next_level > stack[-1].level
        if clause.text and clause.text[-1] not in _SENTENCE_END and not child:
            clauses.pop()
            stack[:] = saved
            lines.append(line)
            clause.text = _join(lines)
            clause.line_end = line.number
            return before
    clauses[-1].text = _join(own)
    return clauses[-1], own


def _whole(lines: list[_Line], section: str | None, bill_section: int) -> Clause:
    """Make one clause from unnumbered lines, such as a whole section."""
    return Clause(
        id=clause_id(section, [], bill_section),
        text=_join(lines),
        line_start=lines[0].number,
        line_end=lines[-1].number,
        parent_context="",
        section=section,
    )


def _hyphenated(text: str) -> bool:
    """Say whether a line ends inside a word broken by a hyphen, as in single-."""
    return text.endswith("-") and text[-2:-1].isascii() and text[-2:-1].isalpha()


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


def _in_step(last: int | None, number: int, after: int | None) -> bool:
    """Say whether a printed line number follows the last one kept.

    The first number is kept only when the next one follows it, so a stray
    numbered header cannot hide the bill below it.
    """
    if last is None:
        return after is None or number < after <= number + _MAX_STEP
    return last < number <= last + _MAX_STEP


def _bill_lines(text: str) -> tuple[list[_Line], int]:
    """Keep each bill line with its printed number; also count lines out of step."""
    kept = [
        (i, line)
        for i, line in enumerate(text.splitlines())
        if line.strip() and not PAGE_LINE.fullmatch(line.strip())
    ]
    column = number_column([line for _, line in kept])
    found = [ln for i, raw in kept if (ln := _bill_line(i, raw, column))]
    if column == "trailing" and not any(ln.can_start for ln in found):
        # Senate PDFs print every line flush, so the marker alone starts a unit.
        found = [ln._replace(can_start=True) for ln in found]
    lines: list[_Line] = []
    last: int | None = None
    dropped = 0
    for k, line in enumerate(found):
        after = found[k + 1].number if k + 1 < len(found) else None
        if column is not None and not _in_step(last, line.number, after):
            dropped += 1
            continue
        last = line.number
        if line.text:
            lines.append(line._replace(text=" ".join(line.text.split())))
    return lines, dropped


def _instruction_end(lines: list[_Line]) -> int | None:
    """Find the line ending an instruction such as is amended to read:."""
    for end in range(min(len(lines), _INSTRUCTION_LINES)):
        joined = " ".join(line.text for line in lines[: end + 1])
        if joined.endswith(" to read:") and _READ.search(joined):
            return end
    return None


def _named_section(instruction: list[_Line], body: list[_Line]) -> str | None:
    """Take the statute number from the catchline, else from the instruction."""
    if body and (found := _CATCHLINE.match(body[0].text)):
        return found.group(1)
    named = _NAMED.findall(" ".join(line.text for line in instruction))
    return named[-1] if named else None


def _bill_section(
    number: int, lines: list[_Line], warnings: list[str] | None
) -> list[Clause]:
    """Split one bill section into clauses, naming the statute from its instruction."""
    end = _instruction_end(lines)
    if end is None:
        intro, clauses = _units(lines, None, number, warnings)
        return ([_whole(intro, None, number)] if intro else []) + clauses
    body = lines[end + 1 :]
    section = _named_section(lines[: end + 1], body)
    catchline, clauses = _units(body, section, number, warnings)
    if clauses or not catchline:
        return clauses
    return [_whole(catchline, section, number)]


def numbered_lines(text: str) -> list[tuple[int, str]]:
    """Each kept bill line as (printed line number, text): the numbering that clause
    citations use, so the review page can show the whole bill and highlight a rule's
    lines (lead walk 2026-11-23)."""
    return [(ln.number, ln.text) for ln in _bill_lines(text)[0]]


def split_bill(text: str, warnings: list[str] | None = None) -> list[Clause]:
    """Split line-numbered Florida bill text into clauses, section by section.

    Lines whose printed number is out of step are dropped and counted in warnings;
    level-skipping marker lines kept in a parent's text are named there too.
    """
    bill_lines, dropped = _bill_lines(text)
    if dropped and warnings is not None:
        warnings.append(f"dropped_bill_lines_{dropped}")
    sections: list[tuple[int, list[_Line]]] = []
    for line in bill_lines:
        header = _SECTION.fullmatch(line.text) if line.can_start else None
        if header:
            rest = _Line(line.number, header.group(2), False, line.glued)
            sections.append((int(header.group(1)), [rest]))
        elif sections:
            sections[-1][1].append(line)
    return [
        c for number, lines in sections for c in _bill_section(number, lines, warnings)
    ]


def _subsection_only(clauses: list[Clause], subsection: str | None) -> list[Clause]:
    """Keep only clauses whose id path starts with section(subsection)."""
    if subsection is None:
        return clauses
    return [
        c
        for c in clauses
        if c.section and c.id.split(", ")[-1].startswith(f"{c.section}({subsection})")
    ]


def split_statute(
    text: str,
    section: str,
    *,
    subsection: str | None = None,
    warnings: list[str] | None = None,
) -> list[Clause]:
    """Split Florida Statutes section text, body only, from catchline to History.

    Level-skipping marker lines kept in a parent's text are named in warnings.
    """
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
    return _subsection_only(_units(lines, section, None, warnings)[1], subsection)


def split(bill: BillText, *, subsection: str | None = None) -> list[Clause]:
    """Split ingested text by its detected format.

    Lost bill lines and repeated clause ids are added to the bill's warnings.
    """
    warnings: list[str] = []
    if bill.format == "bill":
        clauses = _subsection_only(split_bill(bill.text, warnings), subsection)
    else:
        heads = [h.group(1) for h in STATUTE_HEADER.finditer(bill.text)]
        if not (heads or bill.metadata.amended_sections):
            raise IngestError("unreadable", "no statute section number was found")
        section = (heads or bill.metadata.amended_sections)[0]
        clauses = split_statute(
            bill.text, section, subsection=subsection, warnings=warnings
        )
    if not clauses:
        raise IngestError("empty", "no numbered clause or bill section was found")
    seen: set[str] = set()
    for c in clauses:
        if c.id in seen:
            warnings.append(f"duplicate_clause_id {c.id}")
        seen.add(c.id)
    bill.warnings += [w for w in dict.fromkeys(warnings) if w not in bill.warnings]
    return clauses


def _write_atomic(path: Path, data: bytes) -> None:
    """Write data to path whole, making its folder (b2p.io.atomic_write)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, data)


def _statute_text(data: bytes, name: str, section: str) -> str:
    """Decode a statute page and check that it holds the section's heading."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestError("unreadable", f"{name} is not UTF-8") from exc
    if HTML_START.match(text):
        text = html_to_text(text)
    if not any(h.group(1) == section for h in STATUTE_HEADER.finditer(text)):
        # A soft error page from the site must never reach the cache.
        raise IngestError("fetch_failed", f"{name} holds no {section} heading")
    return text


def fetch_statute(
    section: str,
    year: int,
    *,
    cache_dir: Path | None = None,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    offline: bool = False,
) -> str:
    """Return a statute section as plain text, from the cache or from flsenate.gov.

    A cached copy that fails its checks is fetched again and replaced when online.
    """
    if type(year) is not int or year not in _YEARS:
        raise IngestError("url_not_allowed", f"{year!r} is not a statute year")
    if not isinstance(section, str) or not _SECTION_NUMBER.fullmatch(section):
        raise IngestError("url_not_allowed", f"{section!r} is not a statute number")
    if cache_dir is None:
        cache_dir = Path(os.environ.get("B2P_DATA_DIR", "data")) / "statutes"
    path = cache_dir / f"{section}-{year}.html"
    if path.exists():
        try:
            return _statute_text(read_file(path), path.name, section)
        except IngestError:
            if offline:
                raise
    elif offline:
        raise IngestError("fetch_failed", f"{path.name} is not cached (offline)")
    data = fetch_url(STATUTE_URL.format(year=year, section=section), handlers=handlers)
    text = _statute_text(data, path.name, section)
    try:
        _write_atomic(path, data)
    except OSError as exc:
        raise IngestError("fetch_failed", f"could not cache {path.name}") from exc
    return text
