"""This module checks that a text read for drafting is a bill (or a statute), and names
the state it comes from, before the tool stores it (team lead 2026-11-28: accept any
PDF, check it is a bill, then read it; other states are named, not yet run).

A bill needs two or more of its own marks (a line-number column, a bill title, an
enacting clause, a bill number, numbered sections, an effective-date clause, a session
law chapter); a statute needs a section header (163.3162 Title.--). The state is the
one the text names most often in a legislative phrase ("Legislature of the State of
X", "X Statutes", "Laws of X", "X Senate"; F.S. counts for Florida). Nothing is
fetched. Step 2 session E made it.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel

Kind = Literal["bill", "statute", "not_a_bill"]

US_STATES = (
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois",
    "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland",
    "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana",
    "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York",
    "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
    "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah",
    "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
)  # fmt: skip
_STATE = "|".join(sorted((re.escape(s) for s in US_STATES), key=len, reverse=True))
# Legislative phrases naming a state; each match counts one for that state.
_NAMED = re.compile(
    rf"Legislature of the State of ({_STATE})\b"
    rf"|General Assembly of (?:the State of |the Commonwealth of )?({_STATE})\b"
    rf"|\b({_STATE}) (?:Statutes|Legislature|Senate|House of Representatives"
    rf"|Administrative Code|Constitution)\b"
    rf"|\bLaws of ({_STATE})\b",
    re.I,
)
_CANON = {s.lower(): s for s in US_STATES}
_FS = re.compile(r"\bF\.\s?S\.(?=\W)")  # Florida Statutes citation: s. 163.3162, F.S.

# The marks of a bill, each named in the result.
MARKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bill title", re.compile(r"A bill to be entitled|\bAn act relating to\b", re.I)),
    ("enacting clause", re.compile(r"\bBe It Enacted\b", re.I)),
    (
        "bill number",
        re.compile(
            r"\b(?:CS/)*(?:HB|SB|HJR|SJR|AB|LB|HF|SF)\s?\d+\b"
            r"|\b[HS]\.\s?B\.\s?(?:No\.\s?)?\d+"
        ),
    ),
    (
        "numbered sections",
        re.compile(r"^[ \t]*(?:\d+[ \t]+)?Section \d+\.(?!\d)", re.M | re.I),
    ),  # fmt: skip
    (
        "effective-date clause",
        re.compile(r"\bThis act (?:shall )?(?:take|takes|is) effect", re.I),
    ),  # fmt: skip
    ("session law chapter", re.compile(r"\bCHAPTER \d{4}-\d+\b")),
)
_STATUTE = re.compile(r"^[ \t]*\d{1,3}\.\d{2,5}[ \t]+\S.*?\.\s*(?:-|—)", re.M)
MIN_MARKS = 2


class BillCheck(BaseModel):
    """Whether a text is a bill, a statute or neither, the marks found, and the state
    it names (None: none or a tie)."""

    kind: Kind
    marks: list[str]
    state: str | None
    reason: str
    pack: str | None = None  # the active state pack's name when checked

    @property
    def other_state(self) -> bool:
        """True when the text names a state that is not the active pack's."""
        return (
            self.state is not None and self.pack is not None and self.state != self.pack
        )


def named_state(text: str) -> str | None:
    """The state the text names most often in a legislative phrase; None for none or
    a tie."""
    votes: Counter[str] = Counter()
    for m in _NAMED.finditer(text):
        name = " ".join(next(g for g in m.groups() if g).split()).lower()
        votes[_CANON[name]] += 1
    votes["Florida"] += len(_FS.findall(text))
    top = votes.most_common(2)
    if not top or top[0][1] == 0 or (len(top) > 1 and top[1][1] == top[0][1]):
        return None
    return top[0][0]


def check(text: str, line_numbers: bool = False, pack: str | None = None) -> BillCheck:
    """Check a read text; line_numbers is the reader's line-number column finding,
    pack the active state pack's name (recorded in the result)."""
    return _check(text, line_numbers).model_copy(update={"pack": pack})


def _check(text: str, line_numbers: bool) -> BillCheck:
    marks = [name for name, pat in MARKS if pat.search(text)]
    if line_numbers:
        marks.insert(0, "line-number column")
    state = named_state(text)
    if len(marks) >= MIN_MARKS:
        return BillCheck(kind="bill", marks=marks, state=state,
                         reason=f"a bill: {', '.join(marks)}")  # fmt: skip
    if _STATUTE.search(text):
        why = "a statute: it has a statute section header"
        return BillCheck(kind="statute", marks=marks, state=state, reason=why)
    found = f"found only {marks[0]}" if marks else "found none"
    return BillCheck(
        kind="not_a_bill", marks=marks, state=state,
        reason=(
            f"this does not read as a bill or a statute ({found}; a bill has two or "
            "more of: a line-number column, a bill title such as \"A bill to be "
            "entitled\" or \"An act relating to\", an enacting clause, a bill number, "
            "numbered sections, an effective-date clause, a session law chapter)"
        ),
    )  # fmt: skip
