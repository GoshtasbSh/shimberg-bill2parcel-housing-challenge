"""This module checks each bill piece against the official statute text, before and
after the bill.

A piece's before text (struck words kept, added words dropped) must equal the statute
in force before the bill, and its after text the statute the bill produced once it is
published. No AI takes part: a mismatch means the bill was read wrong, the wrong
edition was used, or another law also changed the text, and it is shown, never
hidden. It also reads, from the statute, the paragraphs a piece cites that the bill
does not print. The lead made it for step 2 of the extraction proof plan (2026-11-23).
"""

import re
from typing import Literal

from pydantic import BaseModel

from b2p.compiler.pieces import Ledger, Piece
from b2p.compiler.split import split_statute

Status = Literal[
    "match",
    "punctuation",
    "editorial",
    "restructured",
    "moved",
    "differs",
    "new",
    "deleted",
    "not a statute unit",
    "statute not given",
    "no enacted text yet",
]

_MARKERS = re.compile(r"^(?:\(\w{1,4}\)|\d{1,3}\.|[a-z]{1,2}\.)+\s*")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
# Whitespace and hyphens are ignored: a bill line that ends in a word-break hyphen
# is joined with or without it ("quasi judicial" against "quasi-judicial").
_LOOSE = re.compile(r"[\s\-‐‑–—]")
_ALNUM = re.compile(r"[^0-9a-z]")
# Florida's statute editors print some numbers as words ("3 stories" in a bill,
# "three stories" in the Florida Statutes); this difference alone is editorial.
_NUMBER_WORDS = {
    w: str(n)
    for n, w in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ]
    )
}
_WORD = re.compile(r"\b(" + "|".join(_NUMBER_WORDS) + r")\b", re.IGNORECASE)


class Row(BaseModel):
    """One piece against the statute: its unit path and the status of each side."""

    piece_id: str
    unit: str | None
    before: Status
    after: Status
    moved_from: str | None = None
    diff: list[str] = []
    statute_before: str = ""
    statute_after: str = ""


class Report(BaseModel):
    """Every piece's statute check, counts by status, and the cited outside text."""

    rows: list[Row]
    counts: dict[str, int]
    outside: dict[str, str]


def _strip(text: str) -> str:
    return _MARKERS.sub("", text.strip(), count=1)


def _key(text: str) -> str:
    return _LOOSE.sub("", _strip(text).translate(_QUOTES))


def _alnum(text: str) -> str:
    return _ALNUM.sub("", _strip(text).lower())


def _digits(text: str) -> str:
    return _WORD.sub(lambda m: _NUMBER_WORDS[m.group(1).lower()], text)


def _diff(text: str, official: str) -> list[str]:
    """The words that differ, as "- bill word" and "+ statute word"."""
    import difflib

    a = _strip(text).translate(_QUOTES).split()
    b = _strip(official).translate(_QUOTES).split()
    return [d[:1] + " " + d[2:] for d in difflib.ndiff(a, b) if d[:1] in "+-"]


def _units(law: dict[str, str] | None) -> dict[str, str]:
    if not law:
        return {}
    return {c.id: c.text for s, text in law.items() for c in split_statute(text, s)}


def _unit(piece: Piece) -> str | None:
    if ", " not in piece.id:
        return None
    return piece.id.split(", ", 1)[1]


def _compare(text: str, unit: str, units: dict[str, str]) -> tuple[Status, str | None]:
    """Compare one side of a piece with the statute unit of the same path; if that
    differs, look for the same text under another path (a relettered paragraph)."""
    official = units.get(unit)
    if official is not None:
        if _key(text) == _key(official):
            return "match", None
        if _alnum(text) == _alnum(official):
            return "punctuation", None
        if _key(_digits(text)) == _key(_digits(official)):
            return "editorial", None
    key = _key(text)
    for path, other in units.items():
        if (
            path != unit
            and path.split("(")[0] == unit.split("(")[0]
            and _key(other) == key
        ):
            return "moved", path
    return "differs", None


def _side(
    text: str, unit: str, units: dict[str, str], section: str, given: bool
) -> tuple[Status, str | None]:
    if not given:
        return "statute not given", None
    if not text.strip():
        return ("new" if text is not None else "deleted"), None
    if not any(p.startswith(section) for p in units):
        return "statute not given", None
    return _compare(text, unit, units)


def check(
    ledger: Ledger, *, before: dict[str, str], after: dict[str, str] | None
) -> Report:
    """Check every piece of a bill against statute text keyed by section number.

    before is the edition in force before the bill (for a 2025 bill, the 2024 Florida
    Statutes); after is the edition that includes the bill, or None while the bill is
    not yet law.
    """
    old, new = _units(before), _units(after)
    rows: list[Row] = []
    for piece in ledger.pieces:
        unit = _unit(piece)
        if unit is None:
            rows.append(
                Row(
                    piece_id=piece.id,
                    unit=None,
                    before="not a statute unit",
                    after="not a statute unit",
                )
            )
            continue
        section = unit.split("(")[0]
        b, moved = _side(piece.before, unit, old, section, bool(before))
        if after is None:
            a: Status = "no enacted text yet"
        elif not piece.after.strip():
            a = "deleted"
        else:
            a, _ = _side(piece.after, unit, new, section, True)
        rows.append(
            Row(
                piece_id=piece.id,
                unit=unit,
                before=b,
                after=a,
                moved_from=moved,
                statute_before=old.get(unit, ""),
                statute_after=new.get(unit, ""),
            )
        )
    _restructured(rows, ledger, old)
    for row in rows:
        official_by_side = {"before": row.statute_before, "after": row.statute_after}
        piece = next(p for p in ledger.pieces if p.id == row.piece_id)
        for side in ("before", "after"):
            if (
                getattr(row, side) in ("differs", "editorial")
                and official_by_side[side]
            ):
                row.diff = _diff(getattr(piece, side), official_by_side[side])
                break
    counts: dict[str, int] = {"checked": sum(r.unit is not None for r in rows)}
    for r in rows:
        for side in (r.before, r.after):
            counts[side] = counts.get(side, 0) + 1
    cited = {ref for p in ledger.pieces for ref in p.refers_outside}
    source = new or old
    outside = {
        ref: " ".join(t for path, t in source.items() if path.startswith(ref))
        for ref in sorted(cited)
        if any(path.startswith(ref) for path in source)
    }
    return Report(rows=rows, counts=counts, outside=outside)


_INNER_MARKER = re.compile(r"(?:^|(?<=\s))(?:\(\w{1,4}\)|\d{1,3}\.|[a-z]\.)+(?=\s)")


def _plain(text: str) -> str:
    """The loose key with every unit marker removed, wherever it sits."""
    return _LOOSE.sub("", _INNER_MARKER.sub(" ", text.translate(_QUOTES))).lower()


def _restructured(rows: list[Row], ledger: Ledger, old: dict[str, str]) -> None:
    """A bill may move text between units of one paragraph: SB 1730 turns old
    (7)(f)1. and 2. into new (7)(f)1.a., b. and c. When a piece's before text differs
    but all before texts under its paragraph, joined in order, equal the old
    paragraph's units joined in order (markers aside), those pieces are marked
    restructured."""
    texts = {p.id: p.before for p in ledger.pieces}
    for row in rows:
        if row.before != "differs" or row.unit is None:
            continue
        marks = re.findall(r"\(\w{1,4}\)", row.unit)
        if len(marks) < 2:
            continue
        prefix = row.unit.split("(")[0] + "".join(marks[:2])
        family = [r for r in rows if r.unit and r.unit.startswith(prefix)]
        mine = " ".join(texts[r.piece_id] for r in family if texts[r.piece_id])
        theirs = " ".join(t for path, t in old.items() if path.startswith(prefix))
        if _plain(mine) == _plain(theirs):
            for r in family:
                if r.before == "differs":
                    r.before = "restructured"
