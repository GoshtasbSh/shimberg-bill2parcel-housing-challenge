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
PROMPT_VERSION = "pieces-v1"
CATCH_ALL = "no_question_fits"
Status = Literal["rules", "none", "not answered"]
_OPS = list(get_args(Op))
_SECTION = re.compile(r"\d+\.\d+")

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
- "field": one of the question's fields when one fits, written exactly. Otherwise a \
clear snake_case name of your own.
- "op": how the rule combines with today's local value. "set": the value replaces it. \
"at_least": the value is a floor. "at_most": the value is a cap. "reference": the \
highest value local code allows (optionally with a number floor, "or 3 stories, \
whichever is higher"). "scale_of_reference": a multiple of that local value ("150 \
percent of the highest allowed").
- "value": the stated value as a JSON bool, number, ISO date "YYYY-MM-DD" or short \
string; null only for a reference op with no number.
- "unit": the field's unit exactly as listed, or a short plain unit, or "none".
- "reference": null, or for a reference or scale_of_reference op a short lowercase \
hyphenated name of the local table it reads (for example "livelocal-max-density").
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
Percentages: a decimal ratio only when the unit is "ratio". Number words become \
digits. A date needs year, month and day stated.

Questions (id, question, fields as name | type | unit, allowed ops):
{{QUESTIONS}}\
"""


class PieceProposal(Proposal):
    """One rule proposed for one piece under one question; clause_id is the piece
    id. lookup_table mirrors reference, so the existing verifier reads both."""

    question: str
    op: Op = "set"
    reference: str | None = None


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


def _field_line(name: str) -> str:
    spec = REGISTRY[name]
    return f"{name} | {spec.value_type} | {spec.unit}"


def _question_block(q: Question) -> str:
    fields = "; ".join(_field_line(f) for f in q.fields) or "(none; own snake_case)"
    return f"[{q.id}] {q.ask}\n  fields: {fields}\n  ops: {', '.join(q.ops)}"


def _catch_all(book: QuestionBook) -> CatchAll:
    if book.catch_all is None:  # questions.load refuses such a file
        raise QuestionsError("catch_all is missing: rules no question covers")
    return book.catch_all


def build_system_prompt(book: QuestionBook) -> str:
    """The prompt with every question and, last, the catch-all."""
    catch_all = _catch_all(book)
    blocks = [_question_block(q) for q in book.questions]
    blocks.append(
        f"[{CATCH_ALL}] {catch_all.ask}\n  fields: any snake_case name\n"
        f"  ops: {', '.join(catch_all.ops)}"
    )
    return _TEMPLATE.replace("{{STATE_NAME}}", states.active().name).replace(
        "{{QUESTIONS}}", "\n".join(blocks)
    )


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_NAMES: dict[str, Any] = {"type": "array", "items": {"type": "string"}}
_RULE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["parameter", "exemption", "principle", "scope", "date"],
        },
        "field": {"type": "string"},
        "op": {"type": "string", "enum": _OPS},
        "value": {"type": ["boolean", "number", "string", "null"]},
        "unit": {"type": "string"},
        "reference": _nullable({"type": "string"}),
        "threshold": {"type": "boolean"},
        "narrowing": _nullable(
            {
                "type": "object",
                "properties": {"use_codes": _NAMES, "zoning_classes": _NAMES},
                "required": ["use_codes", "zoning_classes"],
                "additionalProperties": False,
            }
        ),
        "evidence_quote": {"type": "string"},
        "confidence": {"type": "number"},
        "note": _nullable({"type": "string"}),
    },
    "additionalProperties": False,
}
_RULE["required"] = list(_RULE["properties"])


def response_format(book: QuestionBook) -> dict[str, Any]:
    ids = [q.id for q in book.questions] + [CATCH_ALL]
    item = {
        "type": "object",
        "properties": {
            "question": {"type": "string", "enum": ids},
            "found": {"type": "boolean"},
            "rules": {"type": "array", "items": _RULE},
        },
        "required": ["question", "found", "rules"],
        "additionalProperties": False,
    }
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "bill2parcel_piece_answers",
            "schema": {
                "type": "object",
                "properties": {
                    "answers": {
                        "type": "array",
                        "items": item,
                        "minItems": len(ids),
                        "maxItems": len(ids),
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


def _op_problem(item: dict[str, object], allowed: list[str]) -> str | None:
    op, ref = item.get("op"), item.get("reference")
    if not isinstance(op, str) or op not in _OPS:
        return "op is not one of the five ops"
    if op not in allowed:
        return f"op {op} is not allowed for this question"
    if op in ("reference", "scale_of_reference"):
        if not isinstance(ref, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", ref):
            return f"op {op} needs a reference table name"
    elif ref is not None:
        return "a reference table needs a reference op"
    return None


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
    for n, rule in enumerate(rules if isinstance(rules, list) else [], start=1):
        where = f"{piece.id}: {qid} rule {n} skipped"
        if not isinstance(rule, dict):
            errors.append(f"{where}: rule is not an object")
            continue
        if (problem := _op_problem(rule, allowed)) is not None:
            errors.append(f"{where}: {problem}")
            continue
        ref = cast(str | None, rule.get("reference"))
        base, error = make_proposal({**rule, "lookup_table": ref}, clause)
        if base is None:
            errors.append(f"{where}: {error}")
            continue
        note = base.note
        if q is not None and q.fields and base.field not in q.fields:
            extra = f"{base.field} is not a field of question {qid}"
            note = f"{note}; {extra}" if note else extra
        found.append(
            PieceProposal(
                **{**base.model_dump(), "note": note},
                question=qid,
                op=cast(Op, rule["op"]),
                reference=ref,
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
