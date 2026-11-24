"""This module asks the model about every piece of a bill, question by question.

Each piece is sent once with every question of the cited question file and the
catch-all; the answer must say, for each question, whether the piece holds a rule for
it. The result is a coverage table (piece by question: rules, none or not answered),
the rule proposals tied to their piece and question, and the conflicts a person must
approve where pieces give one field different values. The lead made it for step 4 of
the extraction proof plan (2026-11-23).
"""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel

from b2p import states
from b2p.compiler.extract import Proposal, make_proposal
from b2p.compiler.pieces import Ledger, Piece
from b2p.compiler.provider import (
    AnswerError,
    Ask,
    ChatRequest,
    Target,
    canonical_json,
    recording_key,
)
from b2p.compiler.questions import CatchAll, Op, Question, QuestionBook, QuestionsError
from b2p.compiler.split import Clause
from b2p.fields import REGISTRY
from b2p.rules import Narrowing, Rule

# Bump whenever the prompt text or answer format changes; recordings are keyed by it,
# and by the rendered question list, so an edited question never replays old answers.
PROMPT_VERSION = "pieces-v3"  # v3: own names beside the locked fields (held-out test)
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
after the bill, the words the bill deletes and any paragraphs the piece cites. Rules \
must come from the text in force after the bill; everything else is context only.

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
    # Reasons the verifier rejects it for (the rule stays in the draft, rejected).
    problems: list[str] = []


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


def _question_block(q: Question) -> str:
    if not q.fields:
        free = ", ".join(o for o in q.ops if o not in _REF_OPS) or "set"
        return f"[{q.id}] {q.ask}\n  any snake_case name | ops: {free}"
    lines = "\n".join(_field_line(f, q.ops) for f in q.fields)
    return f"[{q.id}] {q.ask}\n{lines}"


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


def _free_shape(allowed: Sequence[str]) -> dict[str, Any]:
    """A fact no listed field means exactly: a name of the model's own, never a
    registry name (that would bypass the field's lock), and no reference op (no
    local table is known for it)."""
    ops = [o for o in allowed if o not in _REF_OPS] or ["set"]
    return _shape(
        {
            "field": {
                "type": "string",
                "pattern": _SNAKE,
                "not": {"enum": sorted(REGISTRY)},
            },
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
        rules = (
            {"anyOf": [*(_field_shape(f, q.ops) for f in q.fields), _free_shape(q.ops)]}
            if q.fields
            else _free_shape(q.ops)
        )
        shapes.append(_question_shape(q.id, rules))
    shapes.append(_question_shape(CATCH_ALL, _free_shape(_catch_all(book).ops)))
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


def _user(piece: Piece, outside: dict[str, str]) -> str:
    deleted = "\n".join(w.strip() for w in piece.deleted if w.strip()) or "(none)"
    cited = [f"{ref}: {outside[ref]}" for ref in piece.refers_outside if ref in outside]
    return (
        f"Piece id: {piece.id}\n"
        f"Parent context: {piece.parent_context or '(none)'}\n"
        f"Text in force after the bill:\n{piece.after}\n\n"
        f"Words the bill deletes (not law; context only):\n{deleted}\n\n"
        "Paragraphs this piece cites that the bill does not print (context only):\n"
        + ("\n".join(cited) or "(none)")
    )


def build_request(
    piece: Piece,
    book: QuestionBook,
    target: Target,
    *,
    outside: dict[str, str] | None = None,
    system: str | None = None,
    fmt: dict[str, Any] | None = None,
) -> ChatRequest:
    """Build the request for one piece; system and fmt may be passed in, rendered
    once per bill."""
    system = build_system_prompt(book) if system is None else system
    fmt = response_format(book) if fmt is None else fmt
    user = _user(piece, outside or {})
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


def _converted(rule: dict[str, object]) -> tuple[dict[str, object], str | None]:
    """Convert a stated unit to the field's unit in code; say so in the note."""
    spec = REGISTRY.get(str(rule.get("field")))
    unit, value = rule.get("unit"), rule.get("value")
    if spec is None or unit == spec.unit or not isinstance(unit, str):
        return rule, None
    factor = CONVERSIONS.get((unit, spec.unit))
    if factor is None or isinstance(value, bool) or not isinstance(value, int | float):
        return rule, None
    new = round(value * factor, 9)
    if spec.value_type == "int" and new == int(new):
        new = int(new)
    note = f"stated {value} {unit}; converted by code to {new} {spec.unit}"
    return {**rule, "value": new, "unit": spec.unit}, note


# Held-out test (HB 1389, 2026-11-24): fixed checks on what the model's words mean.
_PROVISION = re.compile(r"\bthis\s+(?:sub)?paragraph\b", re.IGNORECASE)
_LAW_DATES = ("effective_date", "sunset_date")
# "may restrict" (never "may not restrict"): the bill lets the local government apply
# the limit in a named case; the model does not apply it to every parcel.
_LOCAL_OPTION = re.compile(r"\bmay\s+(?:restrict|limit)\b", re.IGNORECASE)
_EXCLUDES = re.compile(
    r"does not apply|do not apply|not apply|exempt|excluded|exclud|except\b|"
    r"may not be|is not subject|are not subject",
    re.IGNORECASE,
)


def _normalized(
    raw: dict[str, object], piece: Piece
) -> tuple[dict[str, object], list[str]]:
    """Fixed readings, each noted: a floor or cap on a condition number (a share,
    term or distance the bill sets, no value today) is that number, set; a law date
    whose quote ends or starts one paragraph is that provision's date, not the law's."""
    rule, notes = dict(raw), []
    field, op, value = str(rule.get("field")), rule.get("op"), rule.get("value")
    number = isinstance(value, int | float) and not isinstance(value, bool)
    if (
        field in REGISTRY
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
    return rule, notes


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
    found: list[PieceProposal] = []
    errors: list[str] = []
    clause = _clause(piece)
    rules = item.get("rules")
    for n, raw in enumerate(rules if isinstance(rules, list) else [], start=1):
        where = f"{piece.id}: {qid} rule {n} skipped"
        if not isinstance(raw, dict):
            errors.append(f"{where}: rule is not an object")
            continue
        raw, fixes = _normalized(raw, piece)
        field = str(raw.get("field"))
        problem = _op_problem(field, raw.get("op"), allowed, raw.get("value"))
        if problem is not None:
            errors.append(f"{where}: {problem}")
            continue
        op = cast(Op, raw["op"])
        ref = REFERENCE_TABLES.get(field) if op in _REF_OPS else None
        rule, converted = _converted(raw)
        base, error = make_proposal({**rule, "lookup_table": ref}, clause)
        if base is None:
            errors.append(f"{where}: {error}")
            continue
        notes = [x for x in (base.note, *fixes, converted) if x]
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
        found.append(
            PieceProposal(
                **{**base.model_dump(), "note": "; ".join(notes) or None},
                question=qid,
                op=op,
                reference=ref,
                distance_column=column,
                problems=_problems(field, base.evidence_quote, piece),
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


def answer_all(
    ledger: Ledger,
    book: QuestionBook,
    ask: Ask,
    target: Target,
    *,
    outside: dict[str, str] | None = None,
) -> Answers:
    """Ask every piece once. A bad answer leaves that piece's questions not
    answered and the job goes on; a ProviderError stops it."""
    system, fmt = build_system_prompt(book), response_format(book)
    proposals: list[PieceProposal] = []
    coverage: dict[str, dict[str, Status]] = {}
    errors: list[str] = []
    ids = [q.id for q in book.questions] + [CATCH_ALL]
    for piece in ledger.pieces:
        request = build_request(
            piece, book, target, outside=outside, system=system, fmt=fmt
        )
        try:
            reply = ask(request)
        except AnswerError as bad:
            coverage[piece.id] = dict.fromkeys(ids, "not answered")
            errors.append(f"{piece.id}: {str(bad)[:200]}")
            continue
        found, row, problems = parse_answer(reply, piece, book)
        proposals += found
        coverage[piece.id] = row
        errors += problems
    counts = Counter(s for row in coverage.values() for s in row.values())
    return Answers(
        proposals=proposals,
        coverage=coverage,
        counts={s: counts.get(s, 0) for s in get_args(Status)},
        errors=errors,
        conflicts=conflicts(proposals),
    )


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


def rule_conflicts(rules: Sequence[Rule]) -> list[RuleConflict]:
    """The conflicts among a draft's rules that are not rejected, in rule order."""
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
    return out
