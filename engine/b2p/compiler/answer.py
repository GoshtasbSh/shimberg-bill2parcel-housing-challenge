"""This module asks the model about every piece of a bill, question by question.

Each piece is sent once with every question of the cited question file and the
catch-all; the answer must say, for each question, whether the piece holds a rule for
it. The result is a coverage table (piece by question: rules, none or not answered),
the rule proposals tied to their piece and question, and the conflicts a person must
approve where pieces give one field different values. The lead made it for step 4 of
the extraction proof plan (2026-11-23).
"""

import datetime as dt
import hashlib
import json
import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast, get_args

from pydantic import BaseModel

from b2p import states
from b2p.compiler.extract import Proposal, make_proposal
from b2p.compiler.pieces import FRONT, Ledger, Piece
from b2p.compiler.provider import (
    AnswerError,
    Ask,
    ChatRequest,
    ProviderError,
    Target,
    canonical_json,
    recording_key,
)
from b2p.compiler.questions import (
    CUSTOM_PREFIX,
    CatchAll,
    Condition,
    Op,
    Question,
    QuestionBook,
    QuestionsError,
)
from b2p.compiler.split import Clause
from b2p.compiler.verify import (
    normalize_ws,
    quote_in_clause,
    value_in_quote,
    verify_proposal,
)
from b2p.fields import REGISTRY
from b2p.rules import Narrowing, Rule

# Bump whenever the prompt text or answer format changes; recordings are keyed by it,
# and by the rendered question list, so an edited question never replays old answers.
# v7 (fix round 1, HB 399 live test 2026-11-30): each number and condition its own
# rule, no rule from the title summary, custom questions answer only their own rule
# and a yes or no as a JSON bool;
# v6: the parking question also offers adu_parking_spaces (lead walk 2026-11-25);
# v5: definitions and cited bill paragraphs sent.
PROMPT_VERSION = "pieces-v7"
CATCH_ALL = "no_question_fits"
Status = Literal["rules", "none", "not answered"]
_OPS = list(get_args(Op))
_SECTION = re.compile(r"\d+\.\d+")
_SNAKE = "^[a-z][a-z0-9_]*$"
_REF_OPS = ("reference", "scale_of_reference")

# Step 5 of the extraction proof plan (2026-11-23): the model never names a table. A
# reference op reads the local table of its field: the highest value the local code
# allows, per jurisdiction (b2p.reftables, rules/<table>.yaml). A field without a
# table cannot take a reference op. The names are the ones the hand-checked Live Local
# rules files use; a table without a file is listed as a lookup rule, not applied.
REFERENCE_TABLES: dict[str, str] = {
    "max_density_du_per_acre": "livelocal-max-density",
    "height_max_stories": "livelocal-max-height",
}
# A floor or cap (at_least, at_most) combines with a parcel's value today, so only a
# number field the engine holds a value today for may take one (b2p.scenario _today;
# a test pins this set to it). Any other number (a distance, share, term or fee in the
# bill) is the bill's own condition and is set.
LIMIT_FIELDS = frozenset(
    {
        "adu_parking_spaces",
        "height_max_stories",
        "lot_coverage_max",
        "max_density_du_per_acre",
        "min_lot_per_unit_sqft",
        "mm_max_stories",
        "mm_max_units",
        "parking_min_per_unit",
        "transit_max_stories",
        "transit_max_units",
    }
)
# Unit conversions done by code, never by the model: the international foot is
# exactly 0.3048 m and the mile 5,280 ft (NIST Special Publication 811, 2008, Appendix
# B.8, https://www.nist.gov/pml/special-publication-811); a percent is 0.01.
CONVERSIONS: dict[tuple[str, str], float] = {
    ("mi", "m"): 1609.344,
    ("ft", "m"): 0.3048,
    ("mi", "ft"): 5280.0,
    ("m", "ft"): 1 / 0.3048,
    ("percent", "ratio"): 0.01,
    # "120 percent of the median income" is the income cap's own unit (step 8).
    ("percent", "percent of AMI"): 1.0,
    ("ft", "mi"): 1 / 5280,
}
# The parking cut's distance names the parcel distance column it reads
# (b2p.transit_classes): a transit stop (s. 166.04151(7)(f)1.a.) or a major
# transportation hub ((7)(f)1.b.). "other" leaves the rule for a reviewer to place.
DISTANCE_TO: dict[str, str | None] = {
    "transit stop": "walk_dist_m",
    "major transportation hub": "hub_dist_m",
    "other": None,
}
_DISTANCE_FIELDS = ("parking_cut_transit_m",)

_TEMPLATE = """\
You read one piece of a {{STATE_NAME}} housing bill and answer a fixed list of \
questions about it. You only extract. You never interpret, summarize, compute, or \
fill gaps. The user message gives the piece id, its parent context, the text in force \
after the bill, the words the bill deletes, the bill's definitions for this part, the \
paragraphs of the bill the piece cites and any paragraphs it cites that the bill does \
not print. Rules must come from the text in force after the bill; everything else is \
context only.

Answer EVERY question below, in order, once each. For each question return \
{"question": id, "found": true or false, "rules": [...]}. found is true only when the \
piece text states a rule for that question; then list every such rule. found is \
false with an empty rules list when it states none. Never skip a question. Return \
exactly one JSON object and nothing else: {"answers": [ ... ]}.

Each rule is an object with these keys, all required:
- "kind": "parameter" (a number, limit or permission), "exemption" (parcels, uses or \
areas the rule does not apply to), "principle" (a value taken from what local code \
already allows), "scope" (who or where the rule applies) or "date".
- "field": a listed field of the question, written exactly, only when its meaning is \
exactly the fact the text states. Otherwise a clear snake_case name of your own \
(for example exempt_airport_impacted_area, historic_district_listed_before_date); \
never put a fact in the nearest listed field. An exempt_* field only for exactly \
that area or use. effective_date and sunset_date only for the date the law or \
subsection itself takes effect or ends, never a reference date, a cutoff date, a \
condition date or the end of one provision.
- "op": how the rule combines with today's local value. "set": the value replaces it. \
"at_least": the value is a floor. "at_most": the value is a cap. "reference": the \
highest value local code allows (optionally with a number floor, "or 3 stories, \
whichever is higher"). "scale_of_reference": a multiple of that local value ("150 \
percent of the highest allowed"). Only the ops listed for the field.
- "value": the stated value as a JSON bool, number, ISO date "YYYY-MM-DD" or short \
string; null only for a reference op with no number.
- "unit": the field's unit as listed, or the unit the text states when it is one of \
the stated units listed for the field (for example "mi" for "one-quarter mile", \
"percent" for "15 percent"); the value is then the number as stated, never \
converted. Code converts it.
- "distance_to" (parking_cut_transit_m only): "transit stop", "major \
transportation hub" or "other", whichever the distance is measured to.
- "threshold": true only for a numeric condition that decides whether the law \
applies to a project (a minimum share of units, a minimum site size).
- "narrowing": null, or {"use_codes": [...], "zoning_classes": [...]} when the piece \
limits the rule to named land uses or zoning classes, copied as written.
- "evidence_quote": one contiguous passage copied character for character from the \
text in force after the bill. Never from deleted words. The shortest passage that \
states the value.
- "confidence": 0 to 1; below 0.6 when the wording is ambiguous or partly stated.
- "note": null, or one short sentence on an ambiguity or condition.

Never invent, compute, convert or infer a number; never use outside knowledge. \
Number words become digits ("one-quarter" -> 0.25, "three" -> 3). A date needs \
year, month and day stated.

A definition or condition that states numbers (a site size, a count of rooms or \
units, a share, a number of years) gives one rule per number, under a listed field \
or condition when one fits, else a clear name of your own, with threshold true when \
the number decides whether the rule applies. A limit on who or what a rule covers \
(only existing structures, only uses already permitted, only one class of \
applicant) is its own rule, and the note of the main rule names that limit. The \
bill's title summary ("An act relating to ...; requiring ...") is not law: never a \
rule.

Questions (id, question; each field as name | type | unit | stated units | ops | \
meaning):
{{QUESTIONS}}\
"""


class PieceProposal(Proposal):
    """One rule proposed for one piece under one question; clause_id is the piece
    id. lookup_table mirrors reference, so the existing verifier reads both."""

    question: str
    op: Op = "set"
    reference: str | None = None
    distance_column: str | None = None
    # Step 6: the readers that found it, and whether they still disagree (a person
    # must decide; never approved by default).
    votes: list[str] = []
    disputed: bool = False
    # Reasons the verifier rejects it for (the rule stays in the draft, rejected).
    problems: list[str] = []
    # Fix round 1 (2026-11-30): plain reasons a person must decide the rule; the
    # draft note says NEEDS_REVIEW and rule_conflicts holds it from default approval.
    review: list[str] = []


class Value(BaseModel):
    piece: str
    question: str
    value: object
    op: str
    reference: str | None
    evidence_quote: str


class Conflict(BaseModel):
    """Pieces of one statute section give one field, under one narrowing, different
    values. Never approved by default: a person picks or edits on the review screen."""

    section: str | None
    field: str
    narrowing: Narrowing | None
    values: list[Value]
    approved: bool = False


class Answers(BaseModel):
    proposals: list[PieceProposal]
    coverage: dict[str, dict[str, Status]]
    counts: dict[str, int]
    errors: list[str]
    conflicts: list[Conflict]
    # Step 6: model-field rules both readers agreed on, kept by the tie-breaker's
    # vote, and still disputed (empty with one reader).
    readers: dict[str, int] = {}


class Reader(NamedTuple):
    """One AI role: a label for the log and review screen, its ask and its target."""

    label: str
    ask: Ask
    target: Target


def stated_units(unit: str) -> list[str]:
    """The units a text may state for a field of this unit; code converts them."""
    return [a for (a, b) in CONVERSIONS if b == unit]


def field_ops(name: str, allowed: Sequence[str]) -> list[str]:
    """The ops a registry field may take under a question: a field with a value
    today may be floored or capped, and read from its local table when it has one;
    anything else (a condition number, true or false, a date, text) is only set."""
    ops = ["set"]
    if name in LIMIT_FIELDS:
        ops += ["at_least", "at_most"]
        if name in REFERENCE_TABLES:
            ops += list(_REF_OPS)
    return [o for o in ops if o in allowed] or ["set"]


def _field_line(name: str, allowed: Sequence[str]) -> str:
    spec = REGISTRY[name]
    stated = ", ".join(stated_units(spec.unit)) or "none"
    ops = ", ".join(field_ops(name, allowed))
    return (
        f"  {name} | {spec.value_type} | {spec.unit} | stated: {stated} | ops: {ops} "
        f"| {spec.description}"
    )


def _condition_line(c: Condition) -> str:
    stated = ", ".join(stated_units(c.unit)) or "none"
    return (
        f"  {c.name} | {c.value_type} | {c.unit} | stated: {stated} | ops: set "
        f"| condition: {c.meaning}"
    )


# BUG-17 (2026-11-30): a user's own question matched 7 of 8 pieces that held a
# related rule, not the asked one, and one answer was the quote as text.
CUSTOM_RULE = (
    "  (your question) found is true only when the piece states the asked rule "
    "itself, not a related rule, a definition or a cross-reference; a yes or no "
    "question takes the value JSON true or false, never text."
)


def _question_block(q: Question) -> str:
    free = ", ".join(o for o in q.ops if o not in _REF_OPS) or "set"
    lines = [_field_line(f, q.ops) for f in q.fields]
    lines += [_condition_line(c) for c in q.conditions]
    lines.append(f"  otherwise any snake_case name | ops: {free}")
    if q.id.startswith(CUSTOM_PREFIX):
        lines.append(CUSTOM_RULE)
    return f"[{q.id}] {q.ask}\n" + "\n".join(lines)


def conditions_of(book: QuestionBook) -> dict[str, Condition]:
    """Every condition field of the question file by name."""
    return {c.name: c for q in book.questions for c in q.conditions}


def _catch_all(book: QuestionBook) -> CatchAll:
    if book.catch_all is None:  # questions.load refuses such a file
        raise QuestionsError("catch_all is missing: rules no question covers")
    return book.catch_all


def build_system_prompt(book: QuestionBook) -> str:
    """The prompt with every question and, last, the catch-all."""
    catch_all = _catch_all(book)
    blocks = [_question_block(q) for q in book.questions]
    free = ", ".join(o for o in catch_all.ops if o not in _REF_OPS)
    blocks.append(f"[{CATCH_ALL}] {catch_all.ask}\n  any snake_case name | ops: {free}")
    return _TEMPLATE.replace("{{STATE_NAME}}", states.active().name).replace(
        "{{QUESTIONS}}", "\n".join(blocks)
    )


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_NAMES: dict[str, Any] = {"type": "array", "items": {"type": "string"}}
_NARROWING: dict[str, Any] = {
    "anyOf": [
        {
            "type": "object",
            "properties": {"use_codes": _NAMES, "zoning_classes": _NAMES},
            "required": ["use_codes", "zoning_classes"],
            "additionalProperties": False,
        },
        {"type": "null"},
    ]
}
_KINDS = ["parameter", "exemption", "principle", "scope", "date"]
_JSON_TYPE = {"int": "integer", "number": "number", "bool": "boolean"}
_DATE = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"


def _shape(props: dict[str, Any]) -> dict[str, Any]:
    full = {
        "kind": {"type": "string", "enum": _KINDS},
        **props,
        "threshold": {"type": "boolean"},
        "narrowing": _NARROWING,
        "evidence_quote": {"type": "string"},
        "confidence": {"type": "number"},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    }
    return {
        "type": "object",
        "properties": full,
        "required": list(full),
        "additionalProperties": False,
    }


def _field_shape(name: str, allowed: Sequence[str]) -> dict[str, Any]:
    """One registry field's locked answer: its name, ops, value type and units."""
    spec = REGISTRY[name]
    ops = field_ops(name, allowed)
    if spec.value_type == "date":
        value: dict[str, Any] = {"type": "string", "pattern": _DATE}
    elif spec.value_type in _JSON_TYPE:
        kind = _JSON_TYPE[spec.value_type]
        refs = any(o in _REF_OPS for o in ops)
        value = {"type": [kind, "null"] if refs else kind}
    else:
        value = {"type": "string"}
    props: dict[str, Any] = {
        "field": {"type": "string", "const": name},
        "op": {"type": "string", "enum": ops},
        "value": value,
        "unit": {"type": "string", "enum": [spec.unit, *stated_units(spec.unit)]},
    }
    if name in _DISTANCE_FIELDS:
        props["distance_to"] = {"type": "string", "enum": list(DISTANCE_TO)}
    return _shape(props)


def _condition_shape(c: Condition) -> dict[str, Any]:
    """One condition field's locked answer: its name, set only, its type and units."""
    if c.value_type == "date":
        value: dict[str, Any] = {"type": "string", "pattern": _DATE}
    elif c.value_type == "text":
        value = {"type": "string"}
    else:
        value = {"type": _JSON_TYPE[c.value_type]}
    return _shape(
        {
            "field": {"type": "string", "const": c.name},
            "op": {"type": "string", "enum": ["set"]},
            "value": value,
            "unit": {"type": "string", "enum": [c.unit, *stated_units(c.unit)]},
        }
    )


def _free_shape(allowed: Sequence[str]) -> dict[str, Any]:
    """A fact no listed field means exactly: a name of the model's own, never a
    registry or condition name (that would bypass its lock), and no reference op (no
    local table is known for it)."""
    ops = [o for o in allowed if o not in _REF_OPS] or ["set"]
    return _shape(
        {
            # A registry or condition name given here is still checked by the parser
            # and verifier; listing them all in every slot made the schema 141 KB.
            "field": {"type": "string", "pattern": _SNAKE},
            "op": {"type": "string", "enum": ops},
            "value": {"type": ["boolean", "number", "string", "null"]},
            "unit": {"type": "string"},
        }
    )


def _question_shape(qid: str, rules: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "question": {"type": "string", "const": qid},
            "found": {"type": "boolean"},
            "rules": {"type": "array", "items": rules},
        },
        "required": ["question", "found", "rules"],
        "additionalProperties": False,
    }


def response_format(book: QuestionBook) -> dict[str, Any]:
    """The answer schema: one item per question, each locked to its own fields."""
    shapes = []
    for q in book.questions:
        locked = [
            *(_field_shape(f, q.ops) for f in q.fields),
            *(_condition_shape(c) for c in q.conditions),
        ]
        free = _free_shape(q.ops)
        rules = {"anyOf": [*locked, free]} if locked else free
        shapes.append(_question_shape(q.id, rules))
    catch = _free_shape(_catch_all(book).ops)
    shapes.append(_question_shape(CATCH_ALL, catch))
    count = len(shapes)
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "bill2parcel_piece_answers",
            "schema": {
                "type": "object",
                "properties": {
                    "answers": {
                        "type": "array",
                        "items": {"anyOf": shapes},
                        "minItems": count,
                        "maxItems": count,
                    }
                },
                "required": ["answers"],
                "additionalProperties": False,
            },
        },
    }


def _user(piece: Piece, outside: dict[str, str], inside: dict[str, str]) -> str:
    """The piece with its context, all found by code (plan step 1): parent lead-in,
    deleted words, the bill's definitions for this part, the bill paragraphs it cites
    and the cited paragraphs the bill does not print."""
    deleted = "\n".join(w.strip() for w in piece.deleted if w.strip()) or "(none)"
    cited = [f"{ref}: {outside[ref]}" for ref in piece.refers_outside if ref in outside]
    terms = [f"{ref}: {inside[ref]}" for ref in piece.definitions if ref in inside]
    points = [f"{ref}: {inside[ref]}" for ref in piece.refers_to if ref in inside]
    return (
        f"Piece id: {piece.id}\n"
        f"Parent context: {piece.parent_context or '(none)'}\n"
        f"Text in force after the bill:\n{piece.after}\n\n"
        f"Words the bill deletes (not law; context only):\n{deleted}\n\n"
        "Definitions in this part of the bill (context only):\n"
        + ("\n".join(terms) or "(none)")
        + "\n\nParagraphs of this bill the piece cites (context only):\n"
        + ("\n".join(points) or "(none)")
        + "\n\nParagraphs this piece cites that the bill does not print "
        "(context only):\n" + ("\n".join(cited) or "(none)")
    )


def build_request(
    piece: Piece,
    book: QuestionBook,
    target: Target,
    *,
    outside: dict[str, str] | None = None,
    inside: dict[str, str] | None = None,
    system: str | None = None,
    fmt: dict[str, Any] | None = None,
    repair: Sequence[str] = (),
) -> ChatRequest:
    """Build the request for one piece; system and fmt may be passed in, rendered
    once per bill."""
    system = build_system_prompt(book) if system is None else system
    fmt = response_format(book) if fmt is None else fmt
    user = _user(piece, outside or {}, inside or {})
    if repair:
        user += (
            "\n\nYour previous answer for this piece failed these code checks. Answer "
            "every question again; copy each quote word for word from the text in "
            "force after the bill and write each number exactly as the text states "
            "it:\n" + "\n".join(f"- {line}" for line in repair)
        )
    key = recording_key(
        target,
        PROMPT_VERSION,
        piece.id,
        piece.after,
        system,
        user,
        canonical_json(fmt),
    )
    return ChatRequest(
        key=key,
        prompt_version=PROMPT_VERSION,
        system=system,
        user=user,
        clause_id=piece.id,
        clause_sha256=hashlib.sha256(piece.after.encode("utf-8")).hexdigest(),
        response_format=fmt,
        host=target.host,
        model=target.model,
        sampling=dict(target.sampling),
    )


def _clause(piece: Piece) -> Clause:
    return Clause(
        id=piece.id,
        text=piece.after,
        line_start=piece.line_start,
        line_end=piece.line_end,
        parent_context=piece.parent_context,
        section=piece.section,
    )


def as_clauses(ledger: Ledger) -> list[Clause]:
    """Every piece as a clause holding only the text in force after the bill, so the
    verifier rejects a quote taken from deleted words."""
    return [_clause(p) for p in ledger.pieces]


def _op_problem(
    field: str, op: object, allowed: Sequence[str], value: object = 0
) -> str | None:
    """Check the op against the field: a reference op needs the field's local table,
    and a registry field takes only the ops its type allows."""
    if not isinstance(op, str) or op not in _OPS:
        return "op is not one of the five ops"
    if op in _REF_OPS and field not in REFERENCE_TABLES:
        return f"op {op}: no local reference table for {field}"
    ops = field_ops(field, allowed) if field in REGISTRY else list(allowed)
    if op not in ops:
        return f"op {op} is not allowed for {field} under this question"
    number = isinstance(value, int | float) and not isinstance(value, bool)
    if op in ("at_least", "at_most", "scale_of_reference") and not number:
        return f"op {op} needs a number value"
    return None


def _converted(
    rule: dict[str, object], conds: dict[str, Condition] | None = None
) -> tuple[dict[str, object], str | None]:
    """Convert a stated unit to the field's (or condition's) unit in code; say so in
    the note."""
    name = str(rule.get("field"))
    spec: Any = REGISTRY.get(name) or (conds or {}).get(name)
    unit, value = rule.get("unit"), rule.get("value")
    if spec is None or unit == spec.unit or not isinstance(unit, str):
        return rule, None
    factor = CONVERSIONS.get((unit, spec.unit))
    if factor is None or isinstance(value, bool) or not isinstance(value, int | float):
        return rule, None
    new = round(value * factor, 9)
    if spec.value_type == "int" and new == int(new):
        new = int(new)
    return {**rule, "value": new, "unit": spec.unit}, _conversion_note(
        rule, value, unit, new, spec.unit
    )


# Step 9 audit (SB 102 2023, s. 220.1878(1), 2026-11-24): the model said "1 percent"
# for "a credit of 100 percent" and the note "converted by code" let 0.01 pass unheld.
# Code vouches for a conversion only when the stated number is in the quote.
def _conversion_note(
    rule: dict[str, object], value: float, unit: str, new: float, to: str
) -> str:
    if value_in_quote(value, "none", str(rule.get("evidence_quote") or "")):
        return f"stated {value} {unit}; converted by code to {new} {to}"
    return f"stated {value} {unit}, a number not in the quote; code made it {new} {to}"


# Step 8 (2026-11-24): 48 rules quoted two passages joined with "...". When every
# part appears in the piece in order, code keeps the one contiguous passage they span
# (real bill text, so the verifier still checks it); a long span is left to fail.
_ELLIPSIS = re.compile(r"\s*(?:\.\s?\.\s?\.|\u2026)\s*")
_MAX_SPAN_WORDS = 120


def _unelided(
    rule: dict[str, object], text: str
) -> tuple[dict[str, object], str | None]:
    quote = str(rule.get("evidence_quote") or "")
    if not _ELLIPSIS.search(quote) or quote_in_clause(quote, text):
        return rule, None
    parts = [p for p in (normalize_ws(x) for x in _ELLIPSIS.split(quote)) if p]
    hay = normalize_ws(text)
    start, pos = -1, 0
    for part in parts:
        i = hay.find(part, pos)
        if i < 0:
            return rule, None
        start = i if start < 0 else start
        pos = i + len(part)
    span = hay[start:pos]
    if not parts or len(span.split()) > _MAX_SPAN_WORDS:
        return rule, None
    note = "quote elided with '...'; code kept the passage it spans"
    return {**rule, "evidence_quote": span}, note


# A name of the model's own has no unit spec: a percent is kept as a ratio and a
# "_m" name's miles or feet as meters, the units every listed share and distance use.
def _free_unit(
    rule: dict[str, object], conds: dict[str, Condition]
) -> tuple[dict[str, object], str | None]:
    name, unit, value = str(rule.get("field")), rule.get("unit"), rule.get("value")
    if name in REGISTRY or name in conds or not isinstance(unit, str):
        return rule, None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return rule, None
    to = "ratio" if unit in ("percent", "%") else "m" if name.endswith("_m") else None
    factor = CONVERSIONS.get(("percent" if unit == "%" else unit, to or ""))
    if to is None or factor is None:
        return rule, None
    new = round(value * factor, 9)
    return {**rule, "value": new, "unit": to}, _conversion_note(
        rule, value, unit, new, to
    )


# Held-out test (HB 1389, 2026-11-24): fixed checks on what the model's words mean.
_PROVISION = re.compile(r"\bthis\s+(?:sub)?paragraph\b", re.IGNORECASE)
_LAW_DATES = ("effective_date", "sunset_date")
# "may restrict" (never "may not restrict"): the bill lets the local government apply
# the limit in a named case; the model does not apply it to every parcel.
_LOCAL_OPTION = re.compile(r"\bmay\s+(?:restrict|limit)\b", re.IGNORECASE)
# Step 8b (HB 1339 and SB 1080, 2026-11-24): silent wrong model rules on unseen bills.
_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)"
)
# "submission due by October 15", "By October 1, 2023, each county shall": a deadline.
_DEADLINE = re.compile(
    rf"\b(?:by|before|no later than|not later than)\s+{_MONTH}\b", re.IGNORECASE
)
# "Effective October 1, 2020, the committee must ..." inside a statute paragraph dates
# that provision; the bill's own section lines ("Effective January 1, 2026,
# paragraphs ... are amended") are pieces without a statute number.
_STATUTE_EFFECTIVE = re.compile(rf"\s*Effective\s+{_MONTH}\b", re.IGNORECASE)
# "may adopt an ordinance to allow": the local government may grant it (never "may
# not", and never with "must" or "shall" in the same quote).
_MAY_GRANT = re.compile(
    r"\bmay\s+(?!not\b)(?:adopt|allow|approve|authorize|permit|grant|establish|"
    r"create|provide)\b",
    re.IGNORECASE,
)
_MANDATE = re.compile(r"\b(?:must|shall|may\s+not)\b", re.IGNORECASE)
# Every reference table holds the highest level allowed in the jurisdiction.
_HIGHEST = re.compile(r"\bhighest\b", re.IGNORECASE)
_EXCLUDES = re.compile(
    r"does not apply|do not apply|not apply|exempt|excluded|exclud|except\b|"
    r"may not be|is not subject|are not subject",
    re.IGNORECASE,
)

# Step 9 audit (SB 102 2023, SB 328 2024, 2026-11-24): "must consider reducing
# parking ... within one-half mile" was written as a binding cut and transit distance.
_CONSIDER = re.compile(r"\b(?:must|shall)\s+consider\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.;])\s+(?=[A-Z(])")
# approval_by_right is "approved administratively without a public hearing"; every
# key rule of it quotes "administratively approved" (step 9 audit, 2026-11-24).
_BY_RIGHT = re.compile(
    r"administrativ\w*\s+approv|approv\w*\s+administrativ|without\s+(?:a\s+)?"
    r"(?:public\s+)?hearing|\bby\s+right\b|no\s+further\s+action",
    re.IGNORECASE,
)


_THIS_SECTION = re.compile(r"\bthis section\b", re.IGNORECASE)


def _sentence_of(quote: str, text: str) -> str:
    """The sentence of the piece that holds the quote, else the quote itself."""
    needle = normalize_ws(quote)
    for sentence in _SENTENCE_END.split(normalize_ws(text)):
        if needle and needle in sentence:
            return sentence
    return needle


def _normalized(
    raw: dict[str, object], piece: Piece, conds: dict[str, Condition] | None = None
) -> tuple[dict[str, object], list[str]]:
    """Fixed readings, each noted: a floor or cap on a condition number (a share,
    term or distance the bill sets, no value today) is that number, set; a law date
    whose quote ends or starts one paragraph is that provision's date, not the law's."""
    rule, notes = dict(raw), []
    field, op, value = str(rule.get("field")), rule.get("op"), rule.get("value")
    number = isinstance(value, int | float) and not isinstance(value, bool)
    condition = field in (conds or {})
    if (
        (field in REGISTRY or condition)
        and field not in LIMIT_FIELDS
        and op in ("at_least", "at_most")
        and number
    ):
        rule["op"] = "set"
        notes.append(f"op {op} read as the condition's number (set)")
    if field in LIMIT_FIELDS and _LOCAL_OPTION.search(piece.after):
        rule["field"] = f"{field}_local_option"
        notes.append(
            f"the local government may apply this limit in a named case: {field} "
            "not used"
        )
        if rule.get("op") in _REF_OPS:
            rule["op"] = "set"
    quote = str(rule.get("evidence_quote", ""))
    if field in _LAW_DATES and _PROVISION.search(quote):
        rule["field"] = f"provision_{field}"
        notes.append(f"the quote dates one provision, not the law: {field} not used")
    elif field == "effective_date" and _DEADLINE.search(quote):
        rule["field"] = "deadline_date"
        notes.append("a deadline the bill sets, not the law's effective date")
    elif (
        field == "effective_date"
        and _section(piece.id) is not None
        and _STATUTE_EFFECTIVE.match(quote)
    ):
        rule["field"] = "provision_effective_date"
        notes.append(
            "a date inside statute text dates one provision, not the law: "
            "effective_date not used"
        )
    if (
        field in REGISTRY
        and value is True
        and _MAY_GRANT.search(quote)
        and not _MANDATE.search(quote)
    ):
        rule["field"] = f"{field}_local_option"
        notes.append(
            f"the local government may grant this; it is not a right on every "
            f"parcel: {field} not used"
        )
    if (
        field in REGISTRY
        and str(rule.get("field")) == field
        and _CONSIDER.search(_sentence_of(quote, piece.after))
    ):
        rule["field"] = f"{field}_local_option"
        notes.append(
            f"the bill asks the local government to consider this, not to do it: "
            f"{field} not used"
        )
    if field == "approval_by_right" and not _BY_RIGHT.search(quote):
        rule["field"] = "approval_by_right_unconfirmed"
        notes.append(
            "the quote has no words of administrative approval (approved "
            "administratively, no hearing): approval_by_right not used"
        )
    section = _section(piece.id)
    if field == "sunset_date" and section and _THIS_SECTION.search(quote):
        # BUG-21 (HB 399 s. 163.31803(4), 2026-11-30): not the whole act's sunset.
        notes.append(f"this sunset covers s. {section} only, not the whole act")
    if (
        op in _REF_OPS
        and field in REFERENCE_TABLES
        and not _HIGHEST.search(f"{quote} {piece.after}")
    ):
        rule["field"], rule["op"] = f"{field}_other_reference", "set"
        # No table holds this level: the bill's own words are the value, so the
        # reviewer sees the rule instead of a type rejection of a null value.
        rule["value"], rule["unit"] = quote, "none"
        notes.append(
            "the bill names no highest level allowed in the jurisdiction: the "
            f"reference table and {field} not used"
        )
    return rule, notes


# Fix round 1 (HB 399 live test, 2026-11-30). A rule the engine reads, a yes/no rule,
# a rule of a narrow class of applicant, a ban whose value reads against its words, or
# an exempt_ field without exemption words in its sentence is never approved by
# default: the draft note says NEEDS_REVIEW with the reasons (BUG-18, -20, -24).
NEEDS_REVIEW = "NEEDS REVIEW"
YES_NO_REVIEW = "yes/no rule: check the value against the bill words"
_NARROW = re.compile(
    r"\blarge destination resorts?\b|\b(?:minor )?special exceptions?\b|\bvariances?\b",
    re.IGNORECASE,
)
_BAN_FIELD = re.compile(
    r"(?:^|_)(?:prohibit\w*|bans?|banned|may_not|shall_not|must_not|not_allowed|"
    r"forbid\w*)(?:_|$)"
)
_NEGATION = re.compile(
    r"\b(?:may|shall|must|can)\s+not\b|\bcannot\b|\bprohibit\w*|\bforbid\w*",
    re.IGNORECASE,
)


def bool_review(field: str, value: object, quote: str) -> list[str]:
    """The review reasons of a yes/no value: every one waits for a person, and a ban
    field whose value reads against its quote's may not or shall not wording is named
    (also run on a yes/no read from words, J10 final round)."""
    if not isinstance(value, bool):
        return []
    out = [YES_NO_REVIEW]
    if _BAN_FIELD.search(field) and value != bool(_NEGATION.search(quote)):
        words = "says" if _NEGATION.search(quote) else "has no"
        out.append(
            f"polarity: {field} is {value} but the quote {words} may not or "
            "shall not wording"
        )
    return out


def _review(
    field: str, value: object, quote: str, note: str | None, piece: Piece
) -> list[str]:
    """The plain reasons a person must decide this rule; empty when none holds."""
    out: list[str] = []
    if field in REGISTRY:
        out.append(f"the engine reads {field}: a person must approve it")
    sentence = _sentence_of(quote, piece.after)
    found = {
        m.group(0).lower().removesuffix("s")
        for m in _NARROW.finditer(f"{quote} {note or ''} {sentence}")
    }
    # "special exception" inside "minor special exception" is named once.
    narrow = sorted(n for n in found if not any(n != o and n in o for o in found))
    if narrow:
        out.append(f"narrow scope: check before approve ({' and '.join(narrow)})")
    out += bool_review(field, value, quote)
    if field.startswith("exempt_") and not _EXCLUDES.search(
        f"{sentence} {piece.parent_context}"
    ):
        out.append(f"{field}: no exemption words in the quote's sentence")
    return out


def _problems(field: str, quote: str, piece: Piece) -> list[str]:
    """An exemption field needs exclusion words in its quote, its piece or the
    paragraph above it ("This subsection does not apply to: ... 6.")."""
    words = " ".join((quote, piece.after, piece.parent_context))
    if (
        field.startswith("exempt_")
        and field in REGISTRY
        and not _EXCLUDES.search(words)
    ):
        return ["exemption_without_exclusion_words"]
    return []


def _rules(
    item: dict[str, object],
    q: Question | None,
    piece: Piece,
    book: QuestionBook,
) -> tuple[list[PieceProposal], list[str]]:
    qid = str(item["question"])
    allowed: list[str] = list(q.ops if q else _catch_all(book).ops)
    conds = conditions_of(book)
    found: list[PieceProposal] = []
    errors: list[str] = []
    clause = _clause(piece)
    rules = item.get("rules")
    for n, raw in enumerate(rules if isinstance(rules, list) else [], start=1):
        where = f"{piece.id}: {qid} rule {n} skipped"
        if not isinstance(raw, dict):
            errors.append(f"{where}: rule is not an object")
            continue
        raw, fixes = _normalized(raw, piece, conds)
        field = str(raw.get("field"))
        ops = ["set"] if field in conds else allowed
        problem = _op_problem(field, raw.get("op"), ops, raw.get("value"))
        if problem is not None:
            errors.append(f"{where}: {problem}")
            continue
        op = cast(Op, raw["op"])
        ref = REFERENCE_TABLES.get(field) if op in _REF_OPS else None
        rule, converted = _converted(raw, conds)
        rule, freed = _free_unit(rule, conds)
        rule, unelided = _unelided(rule, piece.after)
        base, error = make_proposal({**rule, "lookup_table": ref}, clause)
        if base is None:
            errors.append(f"{where}: {error}")
            continue
        notes = [x for x in (base.note, *fixes, converted, freed, unelided) if x]
        if (
            q is not None
            and q.fields
            and base.field in REGISTRY
            and base.field not in q.fields
        ):
            notes.append(f"{base.field} is not a field of question {qid}")
        column = None
        if field in _DISTANCE_FIELDS:
            column = DISTANCE_TO.get(str(raw.get("distance_to")))
        note = "; ".join(notes) or None
        found.append(
            PieceProposal(
                **{**base.model_dump(), "note": note},
                question=qid,
                op=op,
                reference=ref,
                distance_column=column,
                problems=_problems(field, base.evidence_quote, piece),
                review=_review(
                    base.field, base.value, base.evidence_quote, note, piece
                ),
            )
        )
    return found, errors


def parse_answer(
    answer: dict[str, object], piece: Piece, book: QuestionBook
) -> tuple[list[PieceProposal], dict[str, Status], list[str]]:
    """Parse one piece's answer into proposals, its coverage row and errors. A
    question without a usable answer is "not answered", never "none"."""
    by_id: dict[str, Question | None] = {q.id: q for q in book.questions}
    by_id[CATCH_ALL] = None
    row: dict[str, Status] = dict.fromkeys(by_id, "not answered")
    seen: set[str] = set()
    proposals: list[PieceProposal] = []
    errors: list[str] = []
    items = answer.get("answers") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        return [], row, [f"{piece.id}: answer has no answers list"]
    for item in items:
        if not isinstance(item, dict) or item.get("question") not in by_id:
            errors.append(f"{piece.id}: answer item names no known question")
            continue
        qid = str(item["question"])
        if qid in seen:
            errors.append(f"{piece.id}: {qid} answered twice; first answer kept")
            continue
        seen.add(qid)
        found, problems = _rules(item, by_id[qid], piece, book)
        proposals += found
        errors += problems
        if found:
            row[qid] = "rules"
            if item.get("found") is not True:
                errors.append(f"{piece.id}: {qid} found is false but rules given")
        elif item.get("found") is False and not item.get("rules"):
            row[qid] = "none"
        else:
            errors.append(f"{piece.id}: {qid} found but no usable rule")
    missing = [qid for qid, s in row.items() if s == "not answered" and qid not in seen]
    if missing:
        errors.append(f"{piece.id}: not answered: {', '.join(missing)}")
    return proposals, row, errors


def _section(piece_id: str) -> str | None:
    unit = piece_id.split(", ", 1)[1] if ", " in piece_id else piece_id
    match = _SECTION.match(unit)
    return match.group(0) if match else None


def _same(a: PieceProposal, b: PieceProposal) -> bool:
    return (json.dumps(a.value), a.op, a.reference) == (
        json.dumps(b.value),
        b.op,
        b.reference,
    )


def conflicts(proposals: list[PieceProposal]) -> list[Conflict]:
    """Group proposals by statute section, field and narrowing; a group whose
    values, ops or reference tables differ is a conflict needing approval."""
    groups: dict[tuple[str | None, str, str], list[PieceProposal]] = {}
    for p in proposals:
        narrow = p.narrowing.model_dump_json() if p.narrowing else ""
        narrow += f"|{p.distance_column or ''}"
        groups.setdefault((_section(p.clause_id), p.field, narrow), []).append(p)
    out: list[Conflict] = []
    for (section, field, _), group in groups.items():
        if all(_same(group[0], p) for p in group[1:]):
            continue
        out.append(
            Conflict(
                section=section,
                field=field,
                narrowing=group[0].narrowing,
                values=[
                    Value(
                        piece=p.clause_id,
                        question=p.question,
                        value=p.value,
                        op=p.op,
                        reference=p.reference,
                        evidence_quote=p.evidence_quote,
                    )
                    for p in group
                ],
            )
        )
    return out


_Read = tuple[list[PieceProposal], dict[str, Status], list[str]]
# Step 6: a server error (HTTP 5xx) or a timeout on one piece is retried after these
# waits; a host
# that keeps failing still stops the job with its ProviderError.
RETRY_WAIT_S = (3.0, 10.0)
# A larger model reading a long piece against the locked schema can take over a
# minute (gpt-oss-120b and llama-3.3-70b on SB 1730, 2026-11-24); roles get this.
ROLE_TIMEOUT_S = 180.0
_SERVER_ERROR = re.compile(r"HTTP 5\d\d|timed out")


# Plan step 5: a rule failing a code check is asked again with its failures named, up
# to REPAIR_TRIES times; the answer with the fewest failures is kept for the person.
REPAIR_TRIES = 3
_CONVERTED = ("converted by code", "read as")


def _failures(found: list[PieceProposal], piece: Piece) -> list[str]:
    """The code-check failures of one reader's rules for one piece, one line each. A
    number code converted from the stated unit is not a failure."""
    clause = _clause(piece)
    out: list[str] = []
    for p in found:
        verdict = verify_proposal(p, {clause.id: clause})
        bad = list(verdict.reasons)
        note = p.note or ""
        if "value_not_in_quote" in verdict.flags and not any(
            c in note for c in _CONVERTED
        ):
            bad.append("value_not_in_quote")
        if bad:
            out.append(
                f"field {p.field}, value {json.dumps(p.value, default=str)}, quote "
                f"{json.dumps(p.evidence_quote)}: {', '.join(bad)}"
            )
    return out


def _read(
    piece: Piece,
    book: QuestionBook,
    reader: Reader,
    outside: dict[str, str] | None,
    shapes: tuple[str, dict[str, Any]],
    inside: dict[str, str] | None = None,
) -> _Read:
    """One reader's answer for one piece; a bad answer leaves it not answered. Rules
    that fail a code check are asked again (REPAIR_TRIES at most)."""
    best: _Read | None = None
    failed: list[str] = []
    tries = 0
    for tries in range(REPAIR_TRIES + 1):
        request = build_request(
            piece,
            book,
            reader.target,
            outside=outside,
            inside=inside,
            system=shapes[0],
            fmt=shapes[1],
            repair=failed,
        )
        try:
            reply = _ask_with_retry(reader.ask, request)
        except AnswerError as bad:
            if best is not None:
                break
            ids = [q.id for q in book.questions] + [CATCH_ALL]
            return (
                [],
                dict.fromkeys(ids, "not answered"),
                [f"{piece.id}: {str(bad)[:200]}"],
            )
        got = parse_answer(reply, piece, book)
        now = _failures(got[0], piece)
        if best is None or len(now) < len(failed) or tries == 0:
            best, failed = got, now
        if not failed:
            break
    if best is None:  # pragma: no cover - the loop runs at least once
        raise AssertionError("unreachable")
    if tries:
        left = len(failed)
        times = "time" if tries == 1 else "times"
        checks = "check still fails" if left == 1 else "checks still fail"
        note = f"{piece.id}: re-asked {tries} {times}; {left} {checks}"
        best = (best[0], best[1], [*best[2], note])
    return best


def _ask_with_retry(ask: Ask, request: ChatRequest) -> dict[str, object]:
    for wait in (*RETRY_WAIT_S, None):
        try:
            return ask(request)
        except ProviderError as exc:
            if wait is None or not _SERVER_ERROR.search(str(exc)):
                raise
            time.sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover


def _vote_key(p: PieceProposal) -> tuple[object, ...]:
    """What two readers must agree on: field, op, value, table and distance."""
    value: object = p.value
    if isinstance(value, float):
        value = round(value, 6)
    elif isinstance(value, str):
        value = " ".join(value.lower().split())
    return (
        p.field,
        p.op,
        json.dumps(value, default=str),
        p.reference,
        p.distance_column,
    )


def _model(found: list[PieceProposal]) -> dict[tuple[object, ...], PieceProposal]:
    out: dict[tuple[object, ...], PieceProposal] = {}
    for p in found:
        if p.field in REGISTRY:
            out.setdefault(_vote_key(p), p)
    return out


def _with_votes(p: PieceProposal, votes: list[str], disputed: bool) -> PieceProposal:
    return p.model_copy(update={"votes": votes, "disputed": disputed})


# Plan step 1 (audit 2026-11-24): only a very long piece is asked in parts, cut at
# sentence ends; the answers come back to the one piece (its lines and citations).
LONG_PIECE_WORDS = 1000
PART_WORDS = 400
_SENTENCE_GAP = re.compile(r"(?<=[.;:])\s+")


def _parts(piece: Piece) -> list[Piece]:
    """The piece, or its parts of at most PART_WORDS words each when it is longer
    than LONG_PIECE_WORDS; a sentence longer than a part is cut by words."""
    words = piece.after.split()
    if len(words) <= LONG_PIECE_WORDS:
        return [piece]
    chunks: list[list[str]] = [[]]
    for sentence in _SENTENCE_GAP.split(piece.after.strip()):
        said = sentence.split()
        while len(said) > PART_WORDS:  # one sentence longer than a part
            if chunks[-1]:
                chunks.append([])
            chunks[-1] += said[:PART_WORDS]
            chunks.append([])
            said = said[PART_WORDS:]
        if chunks[-1] and len(chunks[-1]) + len(said) > PART_WORDS:
            chunks.append([])
        chunks[-1] += said
    texts = [" ".join(c) for c in chunks if c]
    n = len(texts)
    return [
        piece.model_copy(
            update={
                "id": f"{piece.id} (part {k} of {n})",
                "text": text,
                "after": text,
                "deleted": piece.deleted if k == 1 else [],
            }
        )
        for k, text in enumerate(texts, start=1)
    ]


def _merged(rows: list[dict[str, Status]]) -> dict[str, Status]:
    """One piece's coverage row from its parts: rules in any part, else not answered
    in any part, else none."""
    out: dict[str, Status] = {}
    for q in rows[0]:
        states = {row[q] for row in rows}
        out[q] = (
            "rules"
            if "rules" in states
            else "not answered"
            if "not answered" in states
            else "none"
        )
    return out


# Step 9 audit (2026-11-24): fixed wording code reads itself. "This act shall take
# effect upon becoming a law" states no calendar date, so the AI wrote no rule.
_UPON_LAW = re.compile(
    r"(?:this act|this section|this subsection)[^.]{0,80}?take[s]? effect upon "
    r"becoming (?:a )?law",
    re.IGNORECASE,
)
_UPON_LAW_NOTE = (
    "written by code: the law takes effect the day it becomes law (the Governor's "
    "approval, or without signature); that date is NOT FOUND in the bill text and "
    "comes from the chapter law in the Laws of Florida"
)


# Fix round 1 (HB 399, 2026-11-30): a bill section that opens "Effective January 1,
# 2027," dates that section; code writes it when no reader did. A section without its
# own date takes the act's "upon becoming a law" (BUG-11, BUG-22 item 4).
_BILL_PIECE = re.compile(r"Section (\d{1,3})")
_OWN_DATE = re.compile(
    r"(?:Section \d{1,3}\.\s+)?"
    rf"(?:Except as otherwise expressly provided in this act, )?(Effective "
    rf"({_MONTH} \d{{1,2}}, \d{{4}}))"
)


def _and(numbers: list[str]) -> str:
    return (
        numbers[0]
        if len(numbers) == 1
        else f"{', '.join(numbers[:-1])} and {numbers[-1]}"
    )


def _code_rule(
    piece: Piece, book: QuestionBook, field: str, value: object, quote: str, note: str
) -> list[PieceProposal]:
    raw: dict[str, object] = {
        "kind": "date",
        "field": field,
        "op": "set",
        "value": value,
        "unit": "none",
        "reference": None,
        "threshold": False,
        "narrowing": None,
        "evidence_quote": quote,
        "confidence": 1.0,
        "note": note,
    }
    rules, _ = _rules({"question": CATCH_ALL, "rules": [raw]}, None, piece, book)
    return [_with_votes(p, ["code"], False) for p in rules]


def _code_rules(
    ledger: Ledger, found: list[PieceProposal], book: QuestionBook
) -> list[PieceProposal]:
    """Rules code writes from fixed wording, on a piece where no rule gives the law
    a date; each is voted "code" and goes through the same checks as the AI's."""
    dated = {p.clause_id for p in found if p.field in _LAW_DATES}
    heads = [
        (m.group(1), p) for p in ledger.pieces if (m := _BILL_PIECE.fullmatch(p.id))
    ]
    undated = [n for n, p in heads if not _OWN_DATE.match(p.after.lstrip())]
    out: list[PieceProposal] = []
    for number, piece in heads:
        own = _OWN_DATE.match(piece.after.lstrip())
        if own is None or piece.id in dated:
            continue
        try:
            day = dt.datetime.strptime(own.group(2), "%B %d, %Y").date()
        except ValueError:
            continue
        note = f"written by code: Section {number} of the bill opens with its own date"
        out += _code_rule(
            piece, book, "effective_date", day.isoformat(), own.group(1), note
        )
    for piece in ledger.pieces:
        hit = _UPON_LAW.search(piece.after)
        if hit is None or piece.id in dated:
            continue
        note = _UPON_LAW_NOTE
        if len(undated) > 1 and _BILL_PIECE.fullmatch(piece.id):
            note += (
                f"; it covers Sections {_and(undated)}, which name no date of their own"
            )
        out += _code_rule(
            piece, book, "effective_upon_becoming_law", True, hit.group(0), note
        )
    return out


# Live test 2026-11-30 BUG-14: progress(stage, done, total) after each piece is read
# by every reader ("reading") and after each disputed piece the tie-breaker read
# ("tie-break"). It runs under a lock, so calls come in order; it must be cheap.
Progress = Callable[[str, int, int], None]


def _progressed(
    read: Callable[[Piece, Reader], _Read],
    stage: str,
    pieces: list[Piece],
    per_piece: int,
    progress: Progress | None,
    owner: dict[str, str] | None = None,
) -> Callable[[tuple[Piece, Reader]], _Read]:
    """Wrap one read so a piece counts as done once all its reads ended; a piece
    asked in parts (owner maps a part to its piece) counts once, when all its parts
    are read (J10 round 2)."""
    if progress is None:
        return lambda job: read(job[0], job[1])
    whose = owner or {}
    left: dict[str, int] = {}
    for p in pieces:
        key = whose.get(p.id, p.id)
        left[key] = left.get(key, 0) + per_piece
    total = len(left)
    done = 0
    guard = threading.Lock()
    progress(stage, 0, total)

    def one(job: tuple[Piece, Reader]) -> _Read:
        nonlocal done
        got = read(job[0], job[1])
        key = whose.get(job[0].id, job[0].id)
        with guard:
            left[key] -= 1
            if left[key] == 0:
                done += 1
                progress(stage, done, total)
        return got

    return one


def answer_all(
    ledger: Ledger,
    book: QuestionBook,
    ask: Ask,
    target: Target,
    *,
    outside: dict[str, str] | None = None,
    second: Reader | None = None,
    tiebreak: Reader | None = None,
    first_label: str = "first reader",
    workers: int = 4,
    inside: dict[str, str] | None = None,
    progress: Progress | None = None,
    part_of: dict[str, str] | None = None,
) -> Answers:
    """Ask every piece. With a second reader, both read every piece in parallel and
    vote on each model-field rule (field, op, value, table, distance): a rule both
    give is kept; where they differ, the tie-breaker reads that piece and a rule two
    of three give is kept; any other is kept, disputed, for a person to decide.
    Rules the model does not read come from the first reader. A bad answer leaves
    that reader's questions not answered and the job goes on; a ProviderError stops
    it."""
    shapes = (build_system_prompt(book), response_format(book))
    inside = inside or {p.id: p.after for p in ledger.pieces}
    if any(p.id == FRONT for p in ledger.pieces):
        # BUG-18 (2026-11-30): the title summary is not law (r079 came from it), so
        # the front matter is not asked; its row is "none" for every question.
        rest = ledger.model_copy(
            update={"pieces": [p for p in ledger.pieces if p.id != FRONT]}
        )
        got = answer_all(
            rest,
            book,
            ask,
            target,
            outside=outside,
            second=second,
            tiebreak=tiebreak,
            first_label=first_label,
            workers=workers,
            inside=inside,
            progress=progress,
        )
        front: dict[str, Status] = dict.fromkeys(
            [q.id for q in book.questions] + [CATCH_ALL], "none"
        )
        counts = dict(got.counts)
        counts["none"] = counts.get("none", 0) + len(front)
        return got.model_copy(
            update={"coverage": {FRONT: front, **got.coverage}, "counts": counts}
        )
    owner = {part.id: p.id for p in ledger.pieces for part in _parts(p)}
    if len(owner) != len(ledger.pieces):
        asked = ledger.model_copy(
            update={"pieces": [part for p in ledger.pieces for part in _parts(p)]}
        )
        got = answer_all(
            asked,
            book,
            ask,
            target,
            outside=outside,
            second=second,
            tiebreak=tiebreak,
            first_label=first_label,
            workers=workers,
            inside=inside,
            progress=progress,
            part_of=owner,
        )
        whole = [
            p.model_copy(update={"clause_id": owner[p.clause_id]})
            for p in got.proposals
        ]
        rows: dict[str, list[dict[str, Status]]] = {}
        for pid, row in got.coverage.items():
            rows.setdefault(owner[pid], []).append(row)
        merged = {pid: _merged(r) for pid, r in rows.items()}
        tally = Counter(s for row in merged.values() for s in row.values())
        return Answers(
            proposals=whole,
            coverage=merged,
            counts={s: tally.get(s, 0) for s in get_args(Status)},
            errors=got.errors,
            conflicts=conflicts(whole),
            readers=got.readers,
        )
    first = Reader(first_label, ask, target)
    readers = [first] + ([second] if second else [])
    jobs = [(piece, r) for piece in ledger.pieces for r in readers]

    def read(piece: Piece, reader: Reader) -> _Read:
        return _read(piece, book, reader, outside, shapes, inside)

    reading = _progressed(
        read, "reading", ledger.pieces, len(readers), progress, part_of
    )
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        reads = list(pool.map(reading, jobs))
    by_piece: dict[str, list[_Read]] = {}
    for (piece, _), one in zip(jobs, reads, strict=True):
        by_piece.setdefault(piece.id, []).append(one)
    proposals: list[PieceProposal] = []
    coverage: dict[str, dict[str, Status]] = {}
    errors: list[str] = []
    stats = {"agreed": 0, "tie-broken": 0, "disputed": 0}
    disputed_pieces: list[Piece] = []
    pending: dict[str, tuple[dict[Any, PieceProposal], dict[Any, PieceProposal]]] = {}
    for piece in ledger.pieces:
        both = by_piece[piece.id]
        found_a, row, errs = both[0]
        errors += [f"{first.label}: {e}" for e in errs]
        if second is None:
            proposals += [_with_votes(p, [first.label], False) for p in found_a]
            coverage[piece.id] = row
            continue
        found_b, row_b, errs_b = both[1]
        errors += [f"{second.label}: {e}" for e in errs_b]
        coverage[piece.id] = {
            q: (row_b[q] if s == "not answered" else s) for q, s in row.items()
        }
        proposals += [
            _with_votes(p, [first.label], False)
            for p in found_a
            if p.field not in REGISTRY
        ]
        ma, mb = _model(found_a), _model(found_b)
        for k in ma.keys() & mb.keys():
            proposals.append(_with_votes(ma[k], [first.label, second.label], False))
            stats["agreed"] += 1
        only_a = {k: v for k, v in ma.items() if k not in mb}
        only_b = {k: v for k, v in mb.items() if k not in ma}
        if only_a or only_b:
            pending[piece.id] = (only_a, only_b)
            disputed_pieces.append(piece)
    if pending:
        votes_c: dict[str, set[tuple[object, ...]]] = {}
        if tiebreak is not None:
            breaking = _progressed(
                read, "tie-break", disputed_pieces, 1, progress, part_of
            )
            with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                tie = list(pool.map(breaking, [(p, tiebreak) for p in disputed_pieces]))
            for piece, (found_c, _, errs_c) in zip(disputed_pieces, tie, strict=True):
                votes_c[piece.id] = set(_model(found_c))
                errors += [f"{tiebreak.label}: {e}" for e in errs_c]
        for piece in disputed_pieces:
            only_a, only_b = pending[piece.id]
            seen = votes_c.get(piece.id, set())
            for label, side in (
                (first.label, only_a),
                (second.label if second else "", only_b),
            ):
                for k, p in side.items():
                    if tiebreak is not None and k in seen:
                        proposals.append(_with_votes(p, [label, tiebreak.label], False))
                        stats["tie-broken"] += 1
                    else:
                        proposals.append(_with_votes(p, [label], True))
                        stats["disputed"] += 1
    proposals += _code_rules(ledger, proposals, book)
    counts = Counter(s for row in coverage.values() for s in row.values())
    return Answers(
        proposals=proposals,
        coverage=coverage,
        counts={s: counts.get(s, 0) for s in get_args(Status)},
        errors=errors,
        conflicts=conflicts(proposals),
        readers=stats if second is not None else {},
    )


READER_SCORES = Path(__file__).with_name("reader_scores.json")


class ReaderScore(BaseModel):
    """One model's measured score as a reader (step 6): over the answer-key bills,
    model-field rules found exactly and model-field rules written wrong."""

    host: str
    model: str
    bills: list[str]
    model_rules: int
    exact: int
    wrong: int
    measured_on: str
    note: str = ""


def reader_scores(path: Path = READER_SCORES) -> list[ReaderScore]:
    """The committed reader scores, best first (most exact, then fewest wrong); an
    empty list when none are measured yet."""
    if not path.is_file():
        return []
    rows = [ReaderScore.model_validate(r) for r in json.loads(path.read_text("utf-8"))]
    return sorted(rows, key=lambda r: (-r.exact, r.wrong, r.model))


class RuleConflict(BaseModel):
    """Draft rules of one statute section giving one field, under one narrowing,
    different values, ops or tables. resolved: a person approved or edited every one
    of them (keep both); rejecting a side or editing the values to agree removes the
    conflict. An unresolved conflict is never approved by default at commit."""

    section: str | None
    field: str
    narrowing: Narrowing | None
    rule_ids: list[str]
    resolved: bool
    # "values": rules give one field different values. "readers" (step 6): one rule
    # only one AI reader gave and the tie-breaker did not confirm.
    # "review" (fix round 1, 2026-11-30): a rule the compiler flagged NEEDS_REVIEW
    # (the engine reads it, a yes/no value, a narrow scope, a ban's polarity).
    kind: Literal["values", "readers", "review"] = "values"


def rule_conflicts(
    rules: Sequence[Rule], disputed: Sequence[str] = ()
) -> list[RuleConflict]:
    """The conflicts among a draft's rules that are not rejected, in rule order, and
    one "readers" conflict per disputed rule id (the compile log's), resolved once a
    person approved or edited it; rejecting it removes it."""
    groups: dict[tuple[str | None, str, str], list[Rule]] = {}
    for r in rules:
        if r.status == "rejected":
            continue
        narrow = r.narrowing.model_dump_json() if r.narrowing else ""
        narrow += f"|{r.distance_column or ''}"  # a stop and a hub distance differ
        groups.setdefault((_section(r.citation.clause), r.field, narrow), []).append(r)
    out: list[RuleConflict] = []
    for (section, field, _), group in groups.items():
        shapes = {(json.dumps(r.value, default=str), r.op, r.reference) for r in group}
        if len(shapes) < 2:
            continue
        out.append(
            RuleConflict(
                section=section,
                field=field,
                narrowing=group[0].narrowing,
                rule_ids=[r.id for r in group],
                resolved=all(r.status in ("approved", "edited") for r in group),
            )
        )
    by_id = {r.id: r for r in rules}
    for rid in disputed:
        one = by_id.get(rid)
        if one is None or one.status == "rejected":
            continue
        out.append(
            RuleConflict(
                section=_section(one.citation.clause),
                field=one.field,
                narrowing=one.narrowing,
                rule_ids=[rid],
                resolved=one.status in ("approved", "edited"),
                kind="readers",
            )
        )
    held = {i for c in out for i in c.rule_ids}
    for r in rules:
        # Fix round 1 (2026-11-30): a rule the compiler flagged NEEDS_REVIEW waits for
        # a person (approve, edit or reject); never approved by default at commit.
        if r.status == "rejected" or r.id in held or NEEDS_REVIEW not in (r.note or ""):
            continue
        out.append(
            RuleConflict(
                section=_section(r.citation.clause),
                field=r.field,
                narrowing=r.narrowing,
                rule_ids=[r.id],
                resolved=r.status in ("approved", "edited"),
                kind="review",
            )
        )
        held.add(r.id)
    return out
