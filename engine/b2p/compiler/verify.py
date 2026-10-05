"""This module decides mechanically whether a model proposal stands, and scores it.

A quote must be found in its clause after whitespace is collapsed, a known field must
carry the registry type and unit, and doubtful values are flagged with a lower score.
Session 07 made it, the verify stage of the bill compiler.
"""

import datetime as dt
import math
import re

from pydantic import BaseModel

from b2p.compiler.extract import Proposal
from b2p.compiler.split import Clause
from b2p.fields import REGISTRY
from b2p.rules import _fits

# A flag that caps the score at this value, because a person must look closer.
DOUBT_CAP = 0.5
UNCONSUMED_FACTOR = 0.9
_CAPPING = ("value_not_in_quote", "struck_text_possible")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")  # a lookup table or rules file name
SHORT_QUOTE_WORDS = 4  # fewer words is weak evidence, flagged for the reviewer
# A comma counts only as a thousands separator, so "1,5" reads as 1 and 5, never 15.
_DIGITS = r"(\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
_NUMBER = re.compile(r"\$?" + _DIGITS)
_PERCENT = re.compile(_DIGITS + r"\s*(?:percent\b|%)", re.IGNORECASE)
_WORDS = (  # noqa: SIM905 - one readable line beats twenty-one
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
_WORD = re.compile(r"\b(" + "|".join(_WORDS) + r")\b", re.IGNORECASE)
_MONTHS = (  # noqa: SIM905
    "January February March April May June July August September October November "
    "December"
).split()


class Verdict(BaseModel):
    """What the verifier decided about one proposal and why."""

    proposal: Proposal
    accepted: bool
    reasons: list[str]
    flags: list[str]
    confidence: float


def normalize_ws(text: str) -> str:
    """Collapse every run of Unicode whitespace to one space and trim; nothing else."""
    return " ".join(text.split())


def quote_in_clause(quote: str, clause_text: str) -> bool:
    """Return True when the non-empty quote is a substring of the clause text."""
    needle = normalize_ws(quote)
    return bool(needle) and needle in normalize_ws(clause_text)


def _numbers(text: str, pattern: re.Pattern[str]) -> list[float]:
    found = []
    for match in pattern.finditer(text):
        try:
            found.append(float(match.group(1).replace(",", "")))
        except ValueError:
            continue
    return found


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def _date_in(value: dt.date, quote: str) -> bool:
    phrase = f"{_MONTHS[value.month - 1]} {value.day}, {value.year}"
    return phrase in quote or value.isoformat() in quote


def value_in_quote(value: object, unit: str, quote: str) -> bool:
    """Return True when the quote states the value; booleans, text and None pass."""
    text = normalize_ws(quote)
    if isinstance(value, str):
        try:
            day = dt.date.fromisoformat(value)
        except ValueError:
            return True
        return _date_in(day, text)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return True
    try:
        number = float(value)
    except OverflowError:
        return False
    # A ratio is never the bare number of a percent: 40 in "40 percent" is 0.4.
    plain = _PERCENT.sub(" ", text) if unit == "ratio" else text
    candidates = _numbers(plain, _NUMBER)
    candidates += [float(_WORDS.index(w.lower())) for w in _WORD.findall(plain)]
    if any(_same(number, found) for found in candidates):
        return True
    if unit == "ratio":
        return any(_same(number * 100, found) for found in _numbers(text, _PERCENT))
    return False


def score(model_confidence: float, flags: list[str], accepted: bool) -> float:
    """Combine the model confidence with the checks; never above the model's own."""
    if not accepted:
        return 0.0
    result = min(max(model_confidence, 0.0), 1.0)
    if "not_consumed_by_engine" in flags:
        result *= UNCONSUMED_FACTOR
    if any(flag in flags for flag in _CAPPING):
        result = min(result, DOUBT_CAP)
    return round(result, 4)  # no float noise such as 0.7200000000000001


def _type_reasons(p: Proposal) -> list[str]:
    """Check the value shape and, for a known field, the registry type and unit."""
    value, spec = p.value, REGISTRY.get(p.field)
    if value is None:  # only a principle may take its value from a lookup table
        type_ok = p.kind == "principle" and bool(SLUG.fullmatch(p.lookup_table or ""))
    elif isinstance(value, float) and not math.isfinite(value):
        type_ok = False  # NaN or infinity would fail the rules file schema later
    elif isinstance(value, bool | int | float | str):
        type_ok = spec is None or _fits(value, spec.value_type)
    else:
        type_ok = False
    reasons = [] if type_ok else ["wrong_type"]
    if spec is not None and p.unit != spec.unit:
        reasons.append("wrong_unit")
    return reasons


def verify_proposal(
    p: Proposal, clauses: dict[str, Clause], *, struck_text_possible: bool = False
) -> Verdict:
    """Check one proposal against the text of the clause it names."""
    reasons: list[str] = []
    clause = clauses.get(p.clause_id)
    if not normalize_ws(p.evidence_quote):
        reasons.append("empty_quote")
    elif clause is None:
        reasons.append("clause_not_found")
    elif not quote_in_clause(p.evidence_quote, clause.text):
        reasons.append("quote_not_found")
    reasons += _type_reasons(p)
    flags: list[str] = []
    if not value_in_quote(p.value, p.unit, p.evidence_quote):
        flags.append("value_not_in_quote")
    if p.field not in REGISTRY:
        flags.append("not_consumed_by_engine")
    if 0 < len(p.evidence_quote.split()) < SHORT_QUOTE_WORDS:
        flags.append("short_quote")
    if p.kind == "scope" or p.threshold:
        flags.append("review_first")
    if struck_text_possible:
        flags.append("struck_text_possible")
    accepted = not reasons
    return Verdict(
        proposal=p,
        accepted=accepted,
        reasons=reasons,
        flags=flags,
        confidence=score(p.confidence, flags, accepted),
    )


def verify_all(
    proposals: list[Proposal],
    clauses: list[Clause],
    *,
    struck_clauses: set[str] | frozenset[str] = frozenset(),
) -> list[Verdict]:
    """Verify every proposal; ids in struck_clauses came from an input whose struck
    text could not be seen (a bill PDF that amends law)."""
    by_id = {clause.id: clause for clause in clauses}
    return [
        verify_proposal(p, by_id, struck_text_possible=p.clause_id in struck_clauses)
        for p in proposals
    ]
