"""This module holds the extraction prompt and turns one clause into a model request.

It also parses the model answer into rule proposals tied to the clause asked about.
Session 07 made it, the extract stage of the bill compiler.
"""

import hashlib
import json
import math
from typing import Literal, cast, get_args

from pydantic import BaseModel

from b2p.compiler.provider import AnswerError, Ask, ChatRequest, recording_key
from b2p.compiler.split import Clause
from b2p.fields import REGISTRY
from b2p.rules import Narrowing

# Bump this whenever the prompt text changes; recordings are keyed by it.
PROMPT_VERSION = "extract-v1"

Kind = Literal["parameter", "exemption", "principle", "scope", "date"]

_TEMPLATE = (
    "You extract housing-related land use rules from one clause of a "
    "Florida statute or bill. You only extract. You never interpret, "
    "summarize, compute, or fill gaps. The user message gives a "
    "clause id, parent context, and the clause text. Rules must come "
    "from the clause text; the parent context is for understanding "
    "only.\n"
    "\n"
    "Return exactly one JSON object and nothing else (no prose, no "
    'code fence): {"rules": [ ... ]}\n'
    'If the clause carries no rule, return {"rules": []}. One clause '
    "may yield several rules.\n"
    "\n"
    "Each rule is an object with these keys, all required:\n"
    '- "kind": one of "parameter" (a number, limit or permission), '
    '"exemption" (a parcel, use or area the rule does not apply to), '
    '"principle" (see below), "scope" (who or where the rule '
    "applies: jurisdiction level, land use, zoning, use type), "
    '"date" (effective, sunset, expiry or retroactivity date).\n'
    '- "field": a registry name from the list below when one fits. '
    "Otherwise a clear snake_case name of your own. Never alter a "
    "registry name.\n"
    '- "value": the stated value as a JSON bool, number, ISO date '
    'string "YYYY-MM-DD", or short string. Never an object or list.\n'
    '- "unit": the exact registry unit string when the field is in '
    "the registry. Otherwise a short plain unit (for example "
    '"percent", "feet", "days"), or "none" for bool, date and text '
    "values.\n"
    '- "threshold": true or false. True only for a numeric condition '
    "that decides whether the law applies to a project (for example "
    "a minimum share of units, a minimum site size, a distance "
    "test). False for the limits, allowances and requirements the "
    "law then grants or imposes.\n"
    '- "narrowing": null, or {"use_codes": [...], "zoning_classes": '
    "[...]} when the clause limits the rule to named land uses or "
    "zoning classes, copied as written. Use empty lists for the part "
    "not stated.\n"
    '- "lookup_table": null, or a short lowercase hyphenated name '
    '(for example "max-density") for a principle.\n'
    '- "evidence_quote": one contiguous passage copied from the '
    "clause text, character for character. Keep curly quotes and "
    "apostrophes, en and em dashes, section marks, odd spacing, line "
    "breaks, capitalization and punctuation exactly as given. Never "
    "straighten quotes, fix typos, add or drop words, or use "
    "ellipses. Choose the shortest passage that states the value.\n"
    '- "confidence": 0 to 1. Use below 0.6 when the wording is '
    "ambiguous, conditional on something outside the clause, or only "
    "partly stated.\n"
    '- "note": null, or one short sentence on an ambiguity or '
    "condition. Never a computation.\n"
    "\n"
    "Number rules:\n"
    "- The value must be stated in your quote. Never invent, compute,"
    " convert, round, sum or infer a number, and never use outside "
    "knowledge.\n"
    "- Percentages and shares: use a decimal ratio only when the "
    'field unit is "ratio" (40 percent -> 0.4). For "percent of AMI" '
    "keep the percent number (80 percent of area median income -> "
    '80). Number words become digits ("two" -> 2). Only convert what '
    "the text states.\n"
    "- If the clause refers to a number it does not state (for "
    'example "the density of the comparable zone"), do not produce a '
    "number.\n"
    "\n"
    'Principles: a principle is a rule whose value is "the highest '
    "currently allowed (density, height, floor area ratio) in the "
    'jurisdiction" or similar, a reference to what local code '
    'already permits. Use kind "principle", value null, a '
    '"lookup_table" name, the registry field name that fits (for '
    "example max_density_du_per_acre or height_max_stories), with no "
    "suffix, and that field's registry unit. A principle that states "
    "a number (a multiplier such as 1.5 times) keeps that number as "
    "value and also names a lookup_table. Never use null for any "
    "other kind.\n"
    "\n"
    "Exemptions: when the clause says the rule does not apply to, or "
    'excludes, some parcels, uses or areas, emit kind "exemption". '
    "Use the exempt_* registry field with value true when it fits; "
    "otherwise a snake_case name such as exempt_airport_zone with "
    "value true.\n"
    "\n"
    "Dates: effective, sunset, expiry and retroactive-application "
    'dates use kind "date", ISO value, unit "none". Use '
    "effective_date or sunset_date from the registry when they fit. "
    "Emit a date only when year, month and day are all stated.\n"
    "\n"
    "Do not emit a rule for definitions, procedure, history notes, "
    "headings or cross-references without a rule. Do not repeat the "
    "same rule twice. Do not merge two different values into one "
    "rule.\n"
    "\n"
    "Registry (name | value type | unit). Use the unit string "
    "exactly as shown:\n"
    "{{REGISTRY_LINES}}\n"
    "\n"
    "Example output shape (format only, not a real clause):\n"
    '{"rules":[{"kind":"parameter","field":"fee_multiplier",'
    '"value":1.5,"unit":"ratio","threshold":false,"narrowing":null,'
    '"lookup_table":null,"evidence_quote":"1.5 times the base fee",'
    '"confidence":0.9,"note":null}]}'
)


def build_system_prompt() -> str:
    """Fill the prompt template with one line per registry field."""
    lines = "\n".join(
        f"{spec.name} | {spec.value_type} | {spec.unit}" for spec in REGISTRY.values()
    )
    return _TEMPLATE.replace("{{REGISTRY_LINES}}", lines)


SYSTEM_PROMPT = build_system_prompt()


class Proposal(BaseModel):
    """One rule the model proposes for one clause; verify.py decides its fate."""

    clause_id: str
    kind: Kind
    field: str
    value: object
    unit: str
    evidence_quote: str
    confidence: float
    threshold: bool = False
    lookup_table: str | None = None
    narrowing: Narrowing | None = None
    note: str | None = None


def build_request(clause: Clause) -> ChatRequest:
    """Build the chat request for one clause, keyed for its recording."""
    user = (
        f"Clause id: {clause.id}\n"
        f"Parent context: {clause.parent_context or '(none)'}\n"
        f"Clause text:\n{clause.text}"
    )
    return ChatRequest(
        key=recording_key(PROMPT_VERSION, clause.id, clause.text),
        prompt_version=PROMPT_VERSION,
        system=SYSTEM_PROMPT,
        user=user,
        clause_id=clause.id,
        clause_sha256=hashlib.sha256(clause.text.encode("utf-8")).hexdigest(),
    )


# The prompt asks for every key; the parser needs only these and defaults the rest.
_REQUIRED = ("kind", "field", "value", "unit", "evidence_quote", "confidence")
_KINDS = frozenset(get_args(Kind))
# Design limits: a note is one short sentence, a table or field name a few words,
# a unit a few words and a value short (its JSON form for a list or mapping).
MAX_NOTE_CHARS = 500
MAX_LOOKUP_CHARS = 100
MAX_FIELD_CHARS = 100
MAX_UNIT_CHARS = 50
MAX_VALUE_CHARS = 500
MAX_NARROWING_ITEMS = 50
MAX_NARROWING_ITEM_CHARS = 100


def _optional_text(item: dict[str, object], name: str) -> str | None:
    value = item.get(name)
    return value if isinstance(value, str) and value.strip() else None


def _value_problem(value: object) -> str | None:
    """Refuse a value that is not finite or too long; a small list or mapping
    passes so the verifier can reject it with wrong_type."""
    try:
        if isinstance(value, int | float) and not math.isfinite(value):
            return "rule value is not a finite number"
        size = len(value) if isinstance(value, str) else len(json.dumps(value))
    except (OverflowError, RecursionError, TypeError, ValueError):
        return "rule value cannot be read"
    return "rule value is longer than the limit" if size > MAX_VALUE_CHARS else None


def _text_problem(item: dict[str, object], clause: Clause) -> str | None:
    """Check that field, unit and quote are text within their limits."""
    for name in ("field", "unit", "evidence_quote"):
        if not isinstance(item[name], str):
            return f"rule {name} is not text"
    limits = {
        "field": MAX_FIELD_CHARS,
        "unit": MAX_UNIT_CHARS,
        "evidence_quote": len(clause.text),
    }
    for name, limit in limits.items():
        if len(str(item[name])) > limit:
            what = "the clause text" if name == "evidence_quote" else "the limit"
            return f"rule {name} is longer than {what}"
    return None


def _confidence(value: object) -> float | None:
    """Read confidence as a finite float, or None when it is not one."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _narrowing_fits(narrowing: Narrowing) -> bool:
    lists = (narrowing.use_codes, narrowing.zoning_classes)
    return all(
        len(names) <= MAX_NARROWING_ITEMS
        and all(len(name) <= MAX_NARROWING_ITEM_CHARS for name in names)
        for names in lists
    )


def _clean_optionals(
    item: dict[str, object], confidence: float
) -> tuple[str | None, Narrowing | None, float, str | None]:
    """Normalize lookup_table, narrowing, confidence and note, noting each change."""
    notes = [text] if (text := _optional_text(item, "note")) else []
    if notes and len(notes[0]) > MAX_NOTE_CHARS:
        notes[0] = notes[0][:MAX_NOTE_CHARS] + " (note truncated)"
    lookup_table = _optional_text(item, "lookup_table")
    if lookup_table is not None and len(lookup_table) > MAX_LOOKUP_CHARS:
        lookup_table = None
        notes.append("lookup_table dropped: name too long")
    if not 0 <= confidence <= 1:
        clamped = min(max(confidence, 0.0), 1.0)
        notes.append(f"confidence {confidence} clamped to {clamped}")
        confidence = clamped
    narrowing = None
    if item.get("narrowing") is not None:
        try:
            narrowing = Narrowing.model_validate(item["narrowing"])
        except ValueError:
            notes.append("narrowing dropped: not use_codes and zoning_classes lists")
        if narrowing is not None and not _narrowing_fits(narrowing):
            narrowing = None
            notes.append("narrowing dropped: too many or too long entries")
    return lookup_table, narrowing, confidence, "; ".join(notes) or None


def _proposal(item: object, clause: Clause) -> tuple[Proposal | None, str | None]:
    """Turn one answer rule into a proposal, or explain why it was skipped."""
    if not isinstance(item, dict):
        return None, "rule is not an object"
    missing = [name for name in _REQUIRED if name not in item]
    if missing:
        return None, f"rule lacks {', '.join(missing)}"
    if not isinstance(item["kind"], str) or item["kind"] not in _KINDS:
        return None, "rule kind is not one of the five kinds"
    problem = _text_problem(item, clause) or _value_problem(item["value"])
    if problem is not None:
        return None, problem
    confidence = _confidence(item["confidence"])
    if confidence is None:
        return None, "rule confidence is not a finite number"
    threshold = item.get("threshold", False)
    if not isinstance(threshold, bool):
        return None, "rule threshold is not true or false"
    lookup_table, narrowing, confidence, note = _clean_optionals(item, confidence)
    proposal = Proposal(
        clause_id=clause.id,
        kind=cast(Kind, item["kind"]),
        field=item["field"],
        value=item["value"],
        unit=item["unit"],
        evidence_quote=item["evidence_quote"],
        confidence=confidence,
        threshold=threshold,
        lookup_table=lookup_table,
        narrowing=narrowing,
        note=note,
    )
    return proposal, None


def parse_answer(
    answer: dict[str, object], clause: Clause
) -> tuple[list[Proposal], list[str]]:
    """Parse one answer; every proposal is tied to the clause that was asked about."""
    if not isinstance(answer, dict):
        return [], [f"{clause.id}: answer is not a JSON object"]
    rules = answer.get("rules")
    if not isinstance(rules, list):
        return [], [f"{clause.id}: answer has no rules list"]
    proposals: list[Proposal] = []
    errors: list[str] = []
    for number, item in enumerate(rules, start=1):
        proposal, error = _proposal(item, clause)
        if proposal is not None:
            proposals.append(proposal)
        if error is not None:
            errors.append(f"{clause.id}: rule {number} skipped: {error}")
    return proposals, errors


def extract_all(clauses: list[Clause], ask: Ask) -> tuple[list[Proposal], list[str]]:
    """Ask about every clause; a bad answer is logged and the job goes on.

    A ProviderError (an unreachable endpoint or a missing recording) is not an
    answer problem: it propagates to the caller and stops the job.
    """
    proposals: list[Proposal] = []
    errors: list[str] = []
    for clause in clauses:
        try:
            answer = ask(build_request(clause))
        except AnswerError as bad:
            errors.append(f"{clause.id}: {str(bad)[:200]}")
            continue
        found, problems = parse_answer(answer, clause)
        proposals.extend(found)
        errors.extend(problems)
    return proposals, errors
