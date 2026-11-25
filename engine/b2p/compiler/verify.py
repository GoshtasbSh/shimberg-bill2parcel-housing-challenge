"""This module decides mechanically whether a model proposal stands, and scores it.

A quote must be found in its clause after whitespace is collapsed, a known field must
carry the registry type and unit, and doubtful values are flagged with a lower score.
Session 07 made it, the verify stage of the bill compiler, and its gold evaluation.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from b2p.compiler.extract import Proposal
from b2p.compiler.ingest import BillText, ingest
from b2p.compiler.split import Clause, split
from b2p.fields import REGISTRY
from b2p.rules import Rule, RulesFile, Scalar, YamlError, read_yaml, value_fits

# A flag that caps the score at this value, because a person must look closer.
DOUBT_CAP = 0.5
UNCONSUMED_FACTOR = 0.9
_CAPPING = ("value_not_in_quote", "struck_text_possible")
# A zero stated in words (audit 2026-11-24): "no ... required", "none", "eliminate".
_ZERO_WORDS = re.compile(r"\b(?:no|none|zero|eliminat\w*)\b", re.IGNORECASE)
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
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_TENS |= {"sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNIT_WORD = "|".join(_WORDS[1:10])
# Cheap marker before the spelled-number pass (a hot path): a tens or scale word.
_SPELLED_HINT = re.compile(
    r"\b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
    r"million)\b",
    re.IGNORECASE,
)
# "forty-eight" is 48, never 8; it is read whole and removed before single words.
_COMPOUND = re.compile(
    r"\b(" + "|".join(_TENS) + r")-(" + _UNIT_WORD + r")\b", re.IGNORECASE
)
# A fraction is its value, never its numerator: "one-quarter mile" is 0.25, not 1,
# and "one and one-half" is 1.5. "one-third party" is no fraction ("-party" follows).
_DENOMS = {"half": 2, "halves": 2, "third": 3, "thirds": 3, "quarter": 4}
_DENOMS |= {"quarters": 4, "fourth": 4, "fourths": 4, "fifth": 5, "fifths": 5}
_NUMERATOR = r"(" + "|".join(_WORDS[1:11]) + r"|a)"
_FRACTION = re.compile(
    r"\b(?:("
    + "|".join(_WORDS[:21])
    + r"|\d+)\s+and\s+)?"
    + _NUMERATOR
    + r"[-\s]("
    + "|".join(_DENOMS)
    + r")\b(?!-)",
    re.IGNORECASE,
)
_DENOM_STEMS = ("half", "halves", "third", "quarter", "fourth", "fifth")
_DIGIT_FRACTION = re.compile(r"(?<![\d/.])(\d+)/([1-9]\d*)(?![\d/])")
# Citation markers are not values: "subsection (7)", "s. 166.04151(7)(a)", a leading
# "(4)" and "no one" are removed before numbers are read, so 7, 166.04151, 4 and 1
# cannot be grounded by them. A restated number such as "forty-eight (48)" is kept.
_MARK = r"(?:\([0-9A-Za-z]{1,4}\))+(?:\d+\.)?(?:[a-z]\.)?"
_SECTION = r"\d{1,4}\.\d{2,6}[A-Za-z]?"
_CITATION = re.compile(
    rf"\b{_SECTION}(?:{_MARK})+"
    rf"|\b(?:ss?\.|sections?|chapter)\s+{_SECTION}(?:{_MARK})?"
    rf"|\b(?:sub)?(?:section|paragraph|subparagraph)s?\s+(?:{_MARK}|\d+\.)"
    rf"(?:\s*(?:,|and|or|through|to)\s*(?:{_MARK}|\d+\.))*"
    rf"|^\s*{_MARK}",
    re.IGNORECASE,
)
_PRONOUN_ONE = re.compile(r"\b(?:no|any|every|each|some)\s+one\b", re.IGNORECASE)
_MONTHS = (  # noqa: SIM905
    "January February March April May June July August September October November "
    "December"
).split()
# The day and year of a date are not values: "July 1, 2023" grounds neither 1 nor
# 2023. A date value itself is checked by _date_in on the untouched quote.
_DATE = re.compile(
    r"\b(?:" + "|".join(_MONTHS) + r")\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"  # case kept, so the verb "may 2" is no date
)
_HAS_DATE = re.compile(r"\d{4}-\d\d-|" + "|".join(_MONTHS))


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


def _near(value: float, fraction: float) -> bool:
    """Equal, or equal once the fraction is rounded to the value's own decimals
    (two or more), so 0.33 and 0.333 both state one-third but 0.3 does not."""
    if _same(value, fraction):
        return True
    text = repr(value)
    places = len(text) - text.index(".") - 1 if "." in text and "e" not in text else 0
    return places >= 2 and _same(round(fraction, places), value)


def _word_value(word: str) -> float:
    lower = word.lower()
    return 1.0 if lower == "a" else float(_WORDS.index(lower))


def _take_fraction(match: re.Match[str], out: list[float]) -> str:
    whole, top, bottom = match.groups()
    value = _word_value(top) / _DENOMS[bottom.lower()]
    if whole:
        value += float(whole) if whole.isdigit() else _word_value(whole)
    out.append(value)
    return " "


def _take_digit_fraction(match: re.Match[str], out: list[float]) -> str:
    out.append(int(match.group(1)) / int(match.group(2)))
    return " "


_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_SPELLED_WORD = "|".join([*_WORDS, *_TENS, *_SCALES])
# A run of number words read as one number (audit 2026-11-24): "thirty", "one hundred
# twenty", "two thousand five hundred", "one hundred and eighty".
_SPELLED = re.compile(
    r"\b(?:"
    + _SPELLED_WORD
    + r")(?:(?:[\s-]+|\s+and\s+)(?:"
    + _SPELLED_WORD
    + r"))*\b",
    re.IGNORECASE,
)


def _spelled(text: str) -> list[float]:
    """Every run of number words in text, each read as one number."""
    out: list[float] = []
    for run in _SPELLED.findall(text):
        total = current = 0
        for word in re.split(r"[\s-]+", run.lower()):
            if word == "and":
                continue
            if word in _SCALES:
                scale = _SCALES[word]
                if scale == 100:
                    current = (current or 1) * 100
                else:
                    total += (current or 1) * scale
                    current = 0
            elif word in _TENS:
                current += _TENS[word]
            else:
                current += _WORDS.index(word)
        out.append(float(total + current))
    return out


def _take_compound(match: re.Match[str], out: list[float]) -> str:
    tens, ones = match.groups()
    out.append(float(_TENS[tens.lower()] + _WORDS.index(ones.lower())))
    return " "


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
    if number == 0 and _ZERO_WORDS.search(text):
        return True  # "no additional parking is required" states 0
    # A ratio is never the bare number of a percent: 40 in "40 percent" is 0.4.
    text = _PRONOUN_ONE.sub(" ", _CITATION.sub(" ", text))
    # Each pass below runs only when its cheap marker is in the text (a hot path).
    lower = text.lower()
    if _HAS_DATE.search(text):
        text = _DATE.sub(" ", text)
    fractions: list[float] = []
    if any(word in lower for word in _DENOM_STEMS):
        text = _FRACTION.sub(lambda m: _take_fraction(m, fractions), text)
    if "/" in text:
        text = _DIGIT_FRACTION.sub(lambda m: _take_digit_fraction(m, fractions), text)
    if any(_near(number, found) for found in fractions):
        return True
    words: list[float] = []
    if "-" in text:
        text = _COMPOUND.sub(lambda m: _take_compound(m, words), text)
    plain = _PERCENT.sub(" ", text) if unit == "ratio" else text
    candidates = _numbers(plain, _NUMBER) + words
    candidates += [float(_WORDS.index(w.lower())) for w in _WORD.findall(plain)]
    if _SPELLED_HINT.search(plain):
        candidates += _spelled(plain)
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
        # Pieces mode (step 4): a reference op reads its number from a local table,
        # whatever kind the model chose.
        by_op = getattr(p, "op", None) == "reference"
        type_ok = (p.kind == "principle" or by_op) and bool(
            SLUG.fullmatch(p.lookup_table or "")
        )
    elif isinstance(value, float) and not math.isfinite(value):
        type_ok = False  # NaN or infinity would fail the rules file schema later
    elif isinstance(value, bool | int | float | str):
        type_ok = spec is None or value_fits(value, spec.value_type)
    else:
        type_ok = False
    reasons = [] if type_ok else ["wrong_type"]
    if spec is not None and p.unit != spec.unit:
        reasons.append("wrong_unit")
    return reasons


def _in_lead_in(quote: str, clause: Clause) -> bool:
    """The quote is in the paragraph above the piece, or runs from its lead-in into
    the piece ("... associated with: a. Providing proof of licensure"; step 9 audit,
    SB 1080 2025, 2026-11-24)."""
    lead = clause.parent_context
    return bool(lead) and (
        quote_in_clause(quote, lead) or quote_in_clause(quote, f"{lead} {clause.text}")
    )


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
    elif not quote_in_clause(p.evidence_quote, clause.text) and not _in_lead_in(
        p.evidence_quote, clause
    ):
        # Step 9 (2026-11-24): a list item's rule may quote its parent's lead-in
        # ("... may not require ... associated with:"), sent with the piece and
        # holding only text in force after the bill; the reviewer sees the flag.
        reasons.append("quote_not_found")
    reasons += _type_reasons(p)
    # Pieces mode: fixed checks on what the model's words mean (answer._problems).
    reasons += [r for r in getattr(p, "problems", []) if r not in reasons]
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
    if (
        clause is not None
        and normalize_ws(p.evidence_quote)
        and not quote_in_clause(p.evidence_quote, clause.text)
        and _in_lead_in(p.evidence_quote, clause)
    ):
        flags.append("quote_from_parent")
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


# Gold evaluation (WP5): a draft rule matches a gold rule by field and clause, and
# counts as correct only when the values are equal after type normalization.
HALLUCINATION_CODES = frozenset({"quote_not_found", "empty_quote"})
_GOLD = ConfigDict(extra="forbid")


class GoldError(ValueError):
    """A gold file that cannot be loaded or whose quote is not in its clause."""


class GoldRule(BaseModel):
    """One labeled rule: the field, value and quote a correct draft would hold."""

    model_config = _GOLD

    clause: str
    kind: Literal["parameter", "exemption", "principle", "scope", "date"]
    field: str
    value: Scalar | None
    unit: str
    evidence_quote: str
    lookup_table: str | None = None


class GoldSet(BaseModel):
    """One gold file: its source fixtures, who labeled it, and its rules."""

    model_config = _GOLD

    id: str
    source_fixture: str = Field(min_length=1)
    also_source_fixture: str | None = None
    labeler: str
    notes: str
    rules: list[GoldRule]


class FieldScore(BaseModel):
    """Counts and scores for one field; a score is None when its divisor is zero."""

    field: str
    proposed: int
    gold: int
    matched: int
    precision: float | None
    recall: float | None


class EvalResult(BaseModel):
    """The whole evaluation: per-field rows, totals and the extra measures."""

    per_field: list[FieldScore]
    proposed: int
    gold: int
    matched: int
    precision: float | None
    recall: float | None
    citation_accuracy: float | None
    rejected_hallucinations: int
    # Gold rules ("<field> at <clause>") in clauses with no proposal at all: no draft
    # rule of any status and no log rejection cites the clause (AMENDMENT-A2 A2-1).
    gold_without_proposal: list[str] = []
    # (confidence, matched) for every kept proposal, in draft order: the input of the
    # compiler-eval confidence-vs-match table (AMENDMENT-A2 A2-11 Y7b, Session V34).
    confidence_matched: list[tuple[float, bool]] = []


def load_gold(path: Path) -> GoldSet:
    """Read one gold label file; unknown keys and wrong types are refused."""
    try:
        return GoldSet.model_validate(read_yaml(path))
    except (YamlError, ValidationError, OSError) as exc:
        raise GoldError(f"{path.name}: {exc}") from exc


def gold_sources(gold: GoldSet, fixtures_dir: Path) -> list[BillText]:
    """Ingest the gold's source fixtures; a path outside fixtures_dir is refused."""
    root, texts = fixtures_dir.resolve(), []
    for name in filter(None, (gold.source_fixture, gold.also_source_fixture)):
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise GoldError(f"{name} is outside the fixtures folder")
        texts.append(ingest(path))
    return texts


def gold_clause_texts(gold: GoldSet, fixtures_dir: Path) -> dict[str, str]:
    """Re-split the gold's source fixtures and map each clause id to its text."""
    texts: dict[str, str] = {}
    for source in gold_sources(gold, fixtures_dir):
        for clause in split(source):
            if clause.id in texts:
                raise GoldError(f"clause {clause.id} is in both source fixtures")
            texts[clause.id] = clause.text
    return texts


def _norm(value: object) -> tuple[str, object]:
    """Ints and floats share one tag and compare as Python numbers (600 equals
    600.0) with no float() call, so a huge int cannot overflow; a bool is no number."""
    number = isinstance(value, int | float) and not isinstance(value, bool)
    return ("number" if number else type(value).__name__), value


def _ratio(top: int, bottom: int) -> float | None:
    return round(top / bottom, 4) if bottom else None


def _check_gold(gold: GoldSet, clause_texts: dict[str, str]) -> None:
    for g in gold.rules:
        if g.clause not in clause_texts:
            raise GoldError(f"gold {gold.id}: clause {g.clause} not found")
        if not quote_in_clause(g.evidence_quote, clause_texts[g.clause]):
            raise GoldError(f"gold {gold.id}: quote not in clause {g.clause}")


def _split_codes(codes: str) -> set[str]:
    """The codes of a comma separated list such as 'wrong_type, quote_not_found'."""
    return {code.strip() for code in codes.split(",")}


def _codes(note: str | None) -> set[str]:
    """Codes from the fixed note format 'rejected: <code>[, <code>]' only."""
    if not note or not note.startswith("rejected: "):
        return set()
    return _split_codes(note.removeprefix("rejected: "))


def _hallucinations(rules: list[Rule], rejected: list[dict[str, str]]) -> int:
    """Rejected draft rules with a quote code, plus log entries not in the draft."""
    in_draft = sum(
        1
        for r in rules
        if r.status == "rejected" and _codes(r.note) & HALLUCINATION_CODES
    )
    log_only = sum(
        1
        for e in rejected
        if e.get("in_draft") == "no"
        and _split_codes(e.get("codes", "")) & HALLUCINATION_CODES
    )
    return in_draft + log_only


def _match(r: Rule, open_gold: list[GoldRule]) -> GoldRule | None:
    """The first unmatched gold rule with the same field, clause and value."""
    for g in open_gold:
        same_place = (g.field, g.clause) == (r.field, r.citation.clause)
        if same_place and _norm(g.value) == _norm(r.value):
            return g
    return None


def _field_rows(
    proposed: Counter[str], gold_n: Counter[str], matched: Counter[str]
) -> list[FieldScore]:
    return [
        FieldScore(
            field=f,
            proposed=proposed[f],
            gold=gold_n[f],
            matched=matched[f],
            precision=_ratio(matched[f], proposed[f]),
            recall=_ratio(matched[f], gold_n[f]),
        )
        for f in sorted(proposed.keys() | gold_n.keys())
    ]


def evaluate(
    gold: GoldSet,
    draft: RulesFile | None,
    clause_texts: dict[str, str],
    *,
    rejected: list[dict[str, str]] | None = None,
) -> EvalResult:
    """Score a draft against gold: per-field precision and recall, citation
    accuracy, and rejected hallucinations (rejected holds a compile log's entries).
    No draft (a no_rules job) proposes nothing. A rule matches by field, clause and
    value only; its kind and unit are not scored. Citation accuracy is near 1.0 by
    construction, since a match needs the gold clause and kept quotes are verified.
    It takes the log's rejected entries rather than a CompileLog so that verify.py
    does not import assemble.py, which already imports verify.py."""
    _check_gold(gold, clause_texts)
    rules = draft.rules if draft else []
    kept = [r for r in rules if r.status != "rejected"]
    open_gold = list(gold.rules)
    matched: Counter[str] = Counter()
    cited = 0
    pairs: list[tuple[float, bool]] = []
    for r in kept:
        hit = _match(r, open_gold)
        pairs.append((r.confidence, hit is not None))
        if hit is not None:
            open_gold.remove(hit)
            matched[r.field] += 1
            quoted = quote_in_clause(r.evidence_quote or "", clause_texts[hit.clause])
            cited += 1 if quoted else 0
    proposed = Counter(r.field for r in kept)
    hits = matched.total()
    return EvalResult(
        per_field=_field_rows(proposed, Counter(g.field for g in gold.rules), matched),
        proposed=len(kept),
        gold=len(gold.rules),
        matched=hits,
        precision=_ratio(hits, len(kept)),
        recall=_ratio(hits, len(gold.rules)),
        citation_accuracy=_ratio(cited, hits),
        rejected_hallucinations=_hallucinations(rules, rejected or []),
        gold_without_proposal=_unproposed(gold, rules, rejected or []),
        confidence_matched=pairs,
    )


def _unproposed(
    gold: GoldSet, rules: list[Rule], rejected: list[dict[str, str]]
) -> list[str]:
    """Gold rules whose clause got no proposal, in gold order."""
    seen = {r.citation.clause for r in rules} | {e.get("clause") for e in rejected}
    return [f"{g.field} at {g.clause}" for g in gold.rules if g.clause not in seen]


def _cell(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def format_eval_table(result: EvalResult) -> str:
    """One row per field plus a total row, then citation accuracy and hallucinations."""
    width = max([len("field"), len("TOTAL")] + [len(r.field) for r in result.per_field])
    head = f"{'field':<{width}}  proposed  gold  matched  precision  recall"
    rows = [
        (r.field, r.proposed, r.gold, r.matched, r.precision, r.recall)
        for r in result.per_field
    ]
    rows.append(
        ("TOTAL", result.proposed, result.gold, result.matched)
        + (result.precision, result.recall)
    )
    lines = [head, "-" * len(head)]
    lines += [
        f"{f:<{width}}  {p:>8}  {g:>4}  {m:>7}  {_cell(pr):>9}  {_cell(rc):>6}"
        for f, p, g, m, pr, rc in rows
    ]
    lines.append(f"citation accuracy: {_cell(result.citation_accuracy)}")
    lines.append(f"rejected hallucinations: {result.rejected_hallucinations}")
    missed = result.gold_without_proposal
    lines.append(f"gold rules in clauses with no proposal: {len(missed)}")
    lines += [f"  {item}" for item in missed]
    return "\n".join(lines)
