"""This helper reads the text of a DOR taxing authority code (TACD) PDF for millage-dor.

It caps pages, characters and line length, and splits each row line in linear time,
so a hostile PDF cannot hang or flood the fetch. Session 03 made it; fetch.py loads it.
"""

import re
from pathlib import Path

import pypdf

# Chosen reading limits, far above the real file (2026-10-04): the 2025 Alachua TACD PDF
# has 1 page, 1,485 characters and lines of at most 139 characters.
MAX_LINE = 300
MAX_PAGES = 100
MAX_TEXT = 1_000_000
_START = re.compile(r"\d{3,4} [\d,]+ ")  # a line that looks like a TACD row
_LEAD = re.compile(r"(\d{4}) ([\d,]+) \S")
_PART = re.compile(r"\d+\.\d{4}")
_TITLE = re.compile(r"TAXING AUTHORITY CODE DESCRIPTION - (.+?) COUNTY")
_ROLL = re.compile(r"(\d{4}) (?:FINAL|PRELIMINARY) TAX ROLL")
_BROKEN = (
    pypdf.errors.PyPdfError,
    OSError,
    KeyError,
    TypeError,
    IndexError,
    AttributeError,
    RecursionError,
    ZeroDivisionError,
)
Row = tuple[str, int, str, list[float]]


def text_of(path: Path) -> str:
    """Return the text of a PDF of at most MAX_PAGES pages and MAX_TEXT characters."""
    try:
        reader = pypdf.PdfReader(path)
        pages = reader.pages
        if len(pages) > MAX_PAGES:
            raise ValueError(f"{path.name} has more than {MAX_PAGES} pages")
        text = ""
        for page in pages:
            text += page.extract_text() + "\n"
            if len(text) > MAX_TEXT:
                raise ValueError(f"{path.name} holds more than {MAX_TEXT} characters")
    except _BROKEN as exc:
        raise ValueError(f"{path.name} is not a readable PDF: {exc}") from exc
    return text


def split_row(line: str, where: str) -> Row:
    """Split 'code count name parts... total' in linear time; raise when odd or long."""
    if len(line) > MAX_LINE:
        raise ValueError(f"{where}: a TACD line is longer than {MAX_LINE} characters")
    words = line.split(" ")
    end = len(words)
    while end > 3 and _PART.fullmatch(words[end - 1]):
        end -= 1
    name = words[2:end]
    if not _LEAD.match(line) or len(words) - end < 2 or not name or "" in name:
        raise ValueError(f"{where}: cannot read the TACD line {line!r}")
    numbers = [float(w) for w in words[end:]]
    return words[0], int(words[1].replace(",", "")), " ".join(name), numbers


def read(path: Path) -> tuple[str | None, int | None, list[Row]]:
    """Return the county named in the title, the roll year and every row line."""
    text = text_of(path)
    title, roll = _TITLE.search(text), _ROLL.search(text)
    lines = (ln.strip() for ln in text.splitlines())
    rows = [split_row(ln, path.name) for ln in lines if _START.match(ln)]
    return title and title[1], roll and int(roll[1]), rows
