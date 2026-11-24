"""This module holds the extraction prompt and turns one clause into a model request.

It also parses the model answer into rule proposals tied to the clause asked about.
Session 07 made it, the extract stage of the bill compiler; the NaviGator-only change
(2026-10-13) added the answer schema sent as the response_format.
"""

import functools
import hashlib
import json
import math
import re
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel

from b2p import states
from b2p.compiler.provider import (
    AnswerError,
    Ask,
    ChatRequest,
    Target,
    canonical_json,
    recording_key,
)
from b2p.compiler.split import Clause
from b2p.fields import REGISTRY
from b2p.rules import Narrowing

# Bump this whenever the prompt text or the response format changes; recordings are
# keyed by it. extract-v2: same prompt text as extract-v1, sent with RESPONSE_FORMAT.
PROMPT_VERSION = "extract-v2"

Kind = Literal["parameter", "exemption", "principle", "scope", "date"]

_TEMPLATE = """\
You extract housing-related land use rules from one clause of a \
{{STATE_NAME}} statute or \
bill. You only extract. You never interpret, summarize, compute, or fill gaps. The \
user message gives a clause id, parent context, and the clause text. Rules must come \
from the clause text; the parent context is for understanding only.

Return exactly one JSON object and nothing else (no prose, no code fence): {"rules": [ \
... ]}
If the clause carries no rule, return {"rules": []}. One clause may yield several \
rules.

Each rule is an object with these keys, all required:
- "kind": one of "parameter" (a number, limit or permission), "exemption" (a parcel, \
use or area the rule does not apply to), "principle" (see below), "scope" (who or \
where the rule applies: jurisdiction level, land use, zoning, use type), "date" \
(effective, sunset, expiry or retroactivity date).
- "field": a registry name from the list below when one fits. Otherwise a clear \
snake_case name of your own. Never alter a registry name.
- "value": the stated value as a JSON bool, number, ISO date string "YYYY-MM-DD", or \
short string. Never an object or list.
- "unit": the exact registry unit string when the field is in the registry. Otherwise \
a short plain unit (for example "percent", "feet", "days"), or "none" for bool, date \
and text values.
- "threshold": true or false. True only for a numeric condition that decides whether \
the law applies to a project (for example a minimum share of units, a minimum site \
size, a distance test). False for the limits, allowances and requirements the law then \
grants or imposes.
- "narrowing": null, or {"use_codes": [...], "zoning_classes": [...]} when the clause \
limits the rule to named land uses or zoning classes, copied as written. Use empty \
lists for the part not stated.
- "lookup_table": null, or a short lowercase hyphenated name (for example \
"max-density") for a principle.
- "evidence_quote": one contiguous passage copied from the clause text, character for \
character. Keep curly quotes and apostrophes, en and em dashes, section marks, odd \
spacing, line breaks, capitalization and punctuation exactly as given. Never \
straighten quotes, fix typos, add or drop words, or use ellipses. Choose the shortest \
passage that states the value.
- "confidence": 0 to 1. Use below 0.6 when the wording is ambiguous, conditional on \
something outside the clause, or only partly stated.
- "note": null, or one short sentence on an ambiguity or condition. Never a \
computation.

Number rules:
- The value must be stated in your quote. Never invent, compute, convert, round, sum \
or infer a number, and never use outside knowledge.
- Percentages and shares: use a decimal ratio only when the field unit is "ratio" (40 \
percent -> 0.4). For "percent of AMI" keep the percent number (80 percent of area \
median income -> 80). Number words become digits ("two" -> 2). Only convert what the \
text states.
- If the clause refers to a number it does not state (for example "the density of the \
comparable zone"), do not produce a number.

Principles: a principle is a rule whose value is "the highest currently allowed \
(density, height, floor area ratio) in the jurisdiction" or similar, a reference to \
what local code already permits. Use kind "principle", value null, a "lookup_table" \
name, the registry field name that fits (for example max_density_du_per_acre or \
height_max_stories), with no suffix, and that field's registry unit. A principle that \
states a number (a multiplier such as 1.5 times) keeps that number as value and also \
names a lookup_table. Never use null for any other kind.

Exemptions: when the clause says the rule does not apply to, or excludes, some \
parcels, uses or areas, emit kind "exemption". Use the exempt_* registry field with \
value true when it fits; otherwise a snake_case name such as exempt_airport_zone with \
value true.

Dates: effective, sunset, expiry and retroactive-application dates use kind "date", \
ISO value, unit "none". Use effective_date or sunset_date from the registry when they \
fit. Emit a date only when year, month and day are all stated.

Do not emit a rule for definitions, procedure, history notes, headings or \
cross-references without a rule. Do not repeat the same rule twice. Do not merge two \
different values into one rule.

Registry (name | value type | unit). Use the unit string exactly as shown:
{{REGISTRY_LINES}}

Example output shape (format only, not a real clause):
{"rules":[{"kind":"parameter","field":"fee_multiplier","value":1.5,"unit":"ratio","t\
hreshold":false,"narrowing":null,"lookup_table":null,"evidence_quote":"1.5 \
times the base fee","confidence":0.9,"note":null}]}\
"""


@functools.cache
def _render(state_name: str) -> str:
    lines = "\n".join(
        f"{spec.name} | {spec.value_type} | {spec.unit}"
        for spec in REGISTRY.values()
        if spec.in_prompt  # V19: fields after extract-v2 stay out (FieldSpec)
    )
    return _TEMPLATE.replace("{{STATE_NAME}}", state_name).replace(
        "{{REGISTRY_LINES}}", lines
    )


def build_system_prompt() -> str:
    """Fill the prompt template with the active state pack name (06-DESIGN D-2.7;
    Florida under the default pack, so the extract-v2 bytes and recording keys are
    unchanged) and one line per registry field. Rendered once per state name."""
    return _render(states.active().name)


# The prompt of the pack active at import (Florida by default). build_request renders
# the active pack's prompt per call, so a pack switched after import is honoured.
SYSTEM_PROMPT = build_system_prompt()


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_NAMES: dict[str, Any] = {"type": "array", "items": {"type": "string"}}
# The answer shape parse_answer reads, in the prompt's key order, so a server that
# decodes against the schema writes the keys in the order the prompt shows. The
# field is free text (a field outside the registry is kept and flagged
# not_consumed_by_engine); the parser ignores extra keys, so none are asked for.
_RULE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(get_args(Kind))},
        "field": {"type": "string"},
        "value": {"type": ["boolean", "number", "string", "null"]},
        "unit": {"type": "string"},
        "threshold": {"type": "boolean"},
        "narrowing": _nullable(
            {
                "type": "object",
                "properties": {"use_codes": _NAMES, "zoning_classes": _NAMES},
                "required": ["use_codes", "zoning_classes"],
                "additionalProperties": False,
            }
        ),
        "lookup_table": _nullable({"type": "string"}),
        "evidence_quote": {"type": "string"},
        "confidence": {"type": "number"},
        "note": _nullable({"type": "string"}),
    },
    "required": [
        "kind",
        "field",
        "value",
        "unit",
        "threshold",
        "narrowing",
        "lookup_table",
        "evidence_quote",
        "confidence",
        "note",
    ],
    "additionalProperties": False,
}
RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "bill2parcel_rules",
        "schema": {
            "type": "object",
            "properties": {"rules": {"type": "array", "items": _RULE_SCHEMA}},
            "required": ["rules"],
            "additionalProperties": False,
        },
    },
}
# Computed once: the recording key hashes this text for every clause.
RESPONSE_FORMAT_JSON = canonical_json(RESPONSE_FORMAT)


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


def build_request(clause: Clause, target: Target) -> ChatRequest:
    """Build the chat request for one clause to target, keyed for its recording
    (key v2: host, model and sampling are in the key, D-4.3)."""
    user = (
        f"Clause id: {clause.id}\n"
        f"Parent context: {clause.parent_context or '(none)'}\n"
        f"Clause text:\n{clause.text}"
    )
    system = build_system_prompt()
    key = recording_key(
        target,
        PROMPT_VERSION,
        clause.id,
        clause.text,
        system,
        user,
        RESPONSE_FORMAT_JSON,
    )
    return ChatRequest(
        key=key,
        prompt_version=PROMPT_VERSION,
        system=system,
        user=user,
        clause_id=clause.id,
        clause_sha256=hashlib.sha256(clause.text.encode("utf-8")).hexdigest(),
        response_format=RESPONSE_FORMAT,
        host=target.host,
        model=target.model,
        sampling=dict(target.sampling),
    )


# The prompt asks for every key; the parser needs only these and defaults the rest.
_REQUIRED = ("kind", "field", "value", "unit", "evidence_quote", "confidence")
_KINDS = frozenset(get_args(Kind))
# Design limits: a note is one short sentence, a table or field name a few words,
# a unit a few words, a value short (its JSON form for a list or mapping) and a
# quote a few sentences.
MAX_NOTE_CHARS = 500
MAX_NAME_CHARS = 100  # a field, lookup table or narrowing entry name
MAX_UNIT_CHARS = 50
MAX_VALUE_CHARS = 500
MAX_NARROWING_ITEMS = 50
MAX_QUOTE_CHARS = 2000
MAX_RULES_PER_ANSWER = 50  # a clause yields a few rules; more is a flood
_SNAKE = re.compile(r"[a-z][a-z0-9_]*")  # a field name, printed by b2p validate
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")  # a lookup table name


def _optional_text(item: dict[str, object], name: str) -> str | None:
    value = item.get(name)
    return value if isinstance(value, str) and value.strip() else None


def _problem(item: dict[str, object]) -> str | None:
    """Check field, unit and quote are text and the value is finite and short; a
    list or mapping value or a long quote passes for the verifier to reject."""
    for name in ("field", "unit", "evidence_quote"):
        if not isinstance(item[name], str):
            return f"rule {name} is not text"
    for name, limit in (("field", MAX_NAME_CHARS), ("unit", MAX_UNIT_CHARS)):
        if len(str(item[name])) > limit:
            return f"rule {name} is longer than the limit"
    if not _SNAKE.fullmatch(str(item["field"])):
        return "rule field is not a snake_case name"
    value = item["value"]
    try:
        if isinstance(value, int | float) and not math.isfinite(value):
            return "rule value is not a finite number"
        size = len(value) if isinstance(value, str) else len(json.dumps(value))
    except (OverflowError, RecursionError, TypeError, ValueError):
        return "rule value cannot be read"
    return "rule value is longer than the limit" if size > MAX_VALUE_CHARS else None


def _confidence(value: object) -> float | None:
    """Read confidence as a finite float, or None when it is not one."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value) if abs(value) < 2**1023 else math.inf  # no float overflow
    return number if math.isfinite(number) else None


def _clean_optionals(
    item: dict[str, object], confidence: float
) -> tuple[str, str | None, Narrowing | None, float, str | None]:
    """Normalize the quote and the optional parts, noting each change."""
    note = _optional_text(item, "note")
    if note is not None and len(note) > MAX_NOTE_CHARS:
        note = note[:MAX_NOTE_CHARS] + " (note truncated)"
    notes = [note] if note else []
    quote = str(item["evidence_quote"])
    if len(quote) > MAX_QUOTE_CHARS:  # kept, so the verifier rejects and counts it
        quote = quote[:MAX_QUOTE_CHARS]
        notes.append("evidence_quote truncated")
    lookup_table = _optional_text(item, "lookup_table")
    if lookup_table is not None and len(lookup_table) > MAX_NAME_CHARS:
        lookup_table = None
        notes.append("lookup_table dropped: name too long")
    elif lookup_table is not None and not _SLUG.fullmatch(lookup_table):
        lookup_table = None
        notes.append("lookup_table dropped: not a lowercase hyphenated name")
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
    if narrowing is not None and not all(
        len(names) <= MAX_NARROWING_ITEMS
        and all(len(name) <= MAX_NAME_CHARS for name in names)
        for names in (narrowing.use_codes, narrowing.zoning_classes)
    ):
        narrowing = None
        notes.append("narrowing dropped: too many or too long entries")
    return quote, lookup_table, narrowing, confidence, "; ".join(notes) or None


def _proposal(item: object, clause: Clause) -> tuple[Proposal | None, str | None]:
    """Turn one answer rule into a proposal, or explain why it was skipped."""
    if not isinstance(item, dict):
        return None, "rule is not an object"
    missing = [name for name in _REQUIRED if name not in item]
    if missing:
        return None, f"rule lacks {', '.join(missing)}"
    try:  # a lone surrogate from a JSON escape would break the draft and the log
        json.dumps(item, ensure_ascii=False).encode("utf-8")
    except (UnicodeEncodeError, RecursionError, TypeError, ValueError):
        return None, "rule holds text that is not valid UTF-8"
    if not isinstance(item["kind"], str) or item["kind"] not in _KINDS:
        return None, "rule kind is not one of the five kinds"
    if (problem := _problem(item)) is not None:
        return None, problem
    if (confidence := _confidence(item["confidence"])) is None:
        return None, "rule confidence is not a finite number"
    if not isinstance(threshold := item.get("threshold", False), bool):
        return None, "rule threshold is not true or false"
    quote, lookup_table, narrowing, confidence, note = _clean_optionals(
        item, confidence
    )
    proposal = Proposal(
        clause_id=clause.id,
        kind=cast(Kind, item["kind"]),
        field=item["field"],
        value=item["value"],
        unit=item["unit"],
        evidence_quote=quote,
        confidence=confidence,
        threshold=threshold,
        lookup_table=lookup_table,
        narrowing=narrowing,
        note=note,
    )
    return proposal, None


def make_proposal(item: object, clause: Clause) -> tuple[Proposal | None, str | None]:
    """Turn one answer rule into a proposal for clause, or say why it was skipped;
    the piece answerer (answer.py) reads rules in the same shape."""
    return _proposal(item, clause)


def parse_answer(
    answer: dict[str, object], clause: Clause
) -> tuple[list[Proposal], list[str]]:
    """Parse one answer; every proposal is tied to the clause that was asked about."""
    if not isinstance(answer, dict):  # typed a dict, but a caller may pass any JSON
        return [], [f"{clause.id}: answer is not a JSON object"]
    rules = answer.get("rules")
    if not isinstance(rules, list):
        return [], [f"{clause.id}: answer has no rules list"]
    proposals: list[Proposal] = []
    errors: list[str] = []
    if len(rules) > MAX_RULES_PER_ANSWER:
        kept = f"only the first {MAX_RULES_PER_ANSWER} kept"
        errors.append(f"{clause.id}: answer has {len(rules)} rules; {kept}")
    for number, item in enumerate(rules[:MAX_RULES_PER_ANSWER], start=1):
        proposal, error = _proposal(item, clause)
        if proposal is not None:
            proposals.append(proposal)
        if error is not None:
            errors.append(f"{clause.id}: rule {number} skipped: {error}")
    return proposals, errors


def extract_all(
    clauses: list[Clause], ask: Ask, target: Target
) -> tuple[list[Proposal], list[str]]:
    """Ask about every clause; a bad answer is logged and the job goes on, while a
    ProviderError (endpoint down, recording missing) propagates and stops it."""
    proposals: list[Proposal] = []
    errors: list[str] = []
    for clause in clauses:
        try:
            answer = ask(build_request(clause, target))
        except AnswerError as bad:
            errors.append(f"{clause.id}: {str(bad)[:200]}")
            continue
        found, problems = parse_answer(answer, clause)
        proposals.extend(found)
        errors.extend(problems)
    return proposals, errors
