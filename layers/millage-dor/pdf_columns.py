"""This helper names the parts of each DOR TACD PDF row for millage-dor's PDF reader.

pdf_text.py reads the pages, glyph runs and text pieces; this file splits each row line,
finds the column header and places every millage part under the header it sits below.
It checks every line's length before any pattern runs on it. Session 03 made it.
"""

import re

MAX_LINE = 300  # chosen; the 2025 Alachua TACD PDF has lines up to 139 (2026-10-04)
# The column headers of the 2025 Alachua TACD PDF (opened 2026-10-04) as group, label.
# Each group heading (County, Library, School, City, WMD) is centered over its labels
# to 0.3 points there; the name of a part is its group and label.
COLUMNS = [("County", label) for label in ("Operating", "Children's Trust")]
COLUMNS += [("County", f"MSTU-{label}") for label in ("Unincorp", "Law", "Fire")]
COLUMNS += [("Library", "Operating"), ("Library", "Debt")]
COLUMNS += [("School", label) for label in ("Required Local", "Discretionary", "Debt")]
COLUMNS += [("City", "Operating"), ("WMD", "Suwannee"), ("WMD", "Saint Johns")]
_START = re.compile(r"\d{3,4} [\d,]+ ")  # a line that looks like a TACD row
_LEAD = re.compile(r"(\d{4}) ([\d,]+) \S")
_PART = re.compile(r"\d+\.\d{4}")
_TITLE = re.compile(r"TAXING AUTHORITY CODE DESCRIPTION - (.+?) COUNTY")
_ROLL = re.compile(r"(\d{4}) (?:FINAL|PRELIMINARY) TAX ROLL")
Row = tuple[str, int, str, list[float], list[str]]
Run = tuple[float, float, float]  # y, left x, right x of glyphs drawn without a gap
Item = tuple[float, float, str]  # y, left x, text of one piece pypdf reads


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


def read_pages(
    pages: list[tuple[str, list[Run], list[Item]]], name: str
) -> tuple[str | None, int | None, list[Row]]:
    """Return the county named in the title, the roll year and every named row."""
    texts = [[ln.strip() for ln in page[0].splitlines()] for page in pages]
    if any(len(ln) > MAX_LINE for lines in texts for ln in lines):  # before any regex
        raise ValueError(f"{name}: a TACD line is longer than {MAX_LINE} characters")
    every = [ln for lines in texts for ln in lines]
    title = next((m for ln in every if (m := _TITLE.search(ln))), None)
    roll = next((m for ln in every if (m := _ROLL.search(ln))), None)
    out: list[Row] = []
    for (_, runs, items), lines in zip(pages, texts, strict=True):
        for ln in lines:  # a digit line that is not a row would drop a code silently
            if ln[:1].isdigit() and not _START.match(ln) and not _ROLL.fullmatch(ln):
                raise ValueError(f"{name}: cannot read the TACD line {ln[:80]!r}")
        rows = [split_row(ln, name) for ln in lines if _START.match(ln)]
        lines_at = _by_line(runs, items)
        header = _header(lines_at, name) if rows else []
        starts: dict[str, list[list[Run]]] = {}  # each line's runs by its first piece
        for line_runs, line_items in lines_at.values():
            if line_items:
                starts.setdefault(line_items[0][2], []).append(line_runs)
        out += [(*r, _names(r, starts, header, name)) for r in rows]
    return title and title[1], roll and int(roll[1]), out
