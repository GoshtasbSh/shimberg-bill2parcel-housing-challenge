"""This module turns verified proposals into a draft rules file and runs a compile.

Every draft rule is pending or rejected, scope and threshold rules come first, and the
draft is written atomically so a failed job leaves nothing behind.
Session 07 made it, the assemble stage of the bill compiler.
"""

import contextlib
import datetime as dt
import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
import unicodedata
import urllib.request
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError
from pydantic.json_schema import SkipJsonSchema

from b2p import states
from b2p.compiler import answer as piece_answer
from b2p.compiler.extract import PROMPT_VERSION, build_request, extract_all
from b2p.compiler.ingest import (
    STATUTE_HEADER,
    STRUCK_WARNING,
    BillText,
    IngestError,
    fetch_url,
    ingest,
    ingest_bytes,
    read_file,
)
from b2p.compiler.ledger import (
    NoRulePiece,
    build_ledger,
    ledger_csv,
    ledger_md,
    logged_clauses,
    no_rule_pieces,
)
from b2p.compiler.pieces import (
    FRONT,
    Ledger,
    MarkedLine,
    build_pieces,
    cross_check,
    html_marked_lines,
    pdf_marked_lines,
)
from b2p.compiler.provider import (
    AnswerError,
    Ask,
    ChatRequest,
    ProviderError,
    Target,
    is_chat_model,
    take_posts,
    take_usage,
)
from b2p.compiler.questions import CustomQuestion, with_custom, without
from b2p.compiler.questions import load as load_questions
from b2p.compiler.split import Clause, fetch_statute, split, split_statute
from b2p.compiler.statute_check import check as statute_check
from b2p.compiler.verify import Verdict, normalize_ws, verify_all
from b2p.fields import REGISTRY
from b2p.io import atomic_write, move_dir
from b2p.rules import (
    ChangelogEntry,
    Citation,
    Rule,
    RulesFile,
    Scalar,
    Scope,
    Source,
    parse_yaml,
)

DRAFT_VERSION = "0.1.0"
REVIEW_FIRST = "REVIEW FIRST"
_NOTED_FLAGS = (
    "value_not_in_quote",
    "not_consumed_by_engine",
    "struck_text_possible",
    "short_quote",
)
# A design limit on the current statute text shown to the model with one clause.
MAX_CONTEXT_CHARS = 20_000
_QUOTE_REASONS = frozenset({"empty_quote", "quote_not_found", "clause_not_found"})
Handlers = Sequence[urllib.request.BaseHandler]
# An input is a path or URL, or a reader that returns the bill (the API reads a large
# bill in a child process); a reader's IngestError is logged like one from a path.
# In pieces mode a reader may return the bill with its pieces already built (the API
# reads a bill's markup in a child process too).
PiecesReader = Callable[[], "tuple[BillText, Ledger]"]
Input = str | Path | Callable[[], BillText] | PiecesReader
Step = Literal[
    "split",
    "cross_check",
    "resolve_statute",
    "statute_check",
    "extract",
    "attach_quotes",
    "score",
    "flag",
]


def text_hash(input_hashes: list[str]) -> str:
    """Hash the sorted input hashes joined by newlines, the same way for any count."""
    joined = "\n".join(sorted(input_hashes))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _in_draft(verdict: Verdict) -> bool:
    """A rule needs a quote to enter a bill draft, so an empty-quote one stays out."""
    return bool(normalize_ws(verdict.proposal.evidence_quote))


def rejected_entries(verdicts: list[Verdict]) -> list[dict[str, str]]:
    """List every rejected proposal for the compile log, in draft or not."""
    return [
        {
            "clause": v.proposal.clause_id,
            "field": v.proposal.field,
            "codes": ", ".join(v.reasons),
            "in_draft": "yes" if _in_draft(v) else "no",
        }
        for v in verdicts
        if not v.accepted
    ]


def _plain(text: str) -> str:
    """Model text without control or format characters (bidi overrides included)."""
    return "".join(c for c in normalize_ws(text) if unicodedata.category(c)[0] != "C")


def _note(verdict: Verdict) -> str | None:
    if not verdict.accepted:
        return "rejected: " + ", ".join(verdict.reasons)
    parts = []
    if "review_first" in verdict.flags:
        what = "scope rule" if verdict.proposal.kind == "scope" else "threshold"
        parts.append(f"{REVIEW_FIRST}: {what}")
    review = getattr(verdict.proposal, "review", [])
    if review:
        # Fix round 1 (2026-11-30): never approved by default (answer.rule_conflicts).
        parts.append(f"{piece_answer.NEEDS_REVIEW}: " + " / ".join(review))
    flagged = [flag for flag in _NOTED_FLAGS if flag in verdict.flags]
    if flagged:
        parts.append("flags: " + ", ".join(flagged))
    votes = getattr(verdict.proposal, "votes", [])
    if getattr(verdict.proposal, "disputed", False):
        parts.append(f"readers disagree: only {', '.join(votes)} found it")
    elif len(votes) > 1:
        parts.append(f"found by {', '.join(votes)}")
    if verdict.proposal.note:
        parts.append(f"model note: {_plain(verdict.proposal.note)}")
    return "; ".join(parts) or None


def _scalar(value: object) -> Scalar | None:
    return value if isinstance(value, bool | int | float | str) else None


def _rule(number: int, verdict: Verdict, clause: Clause | None) -> Rule:
    p = verdict.proposal
    citation = Citation(
        clause=p.clause_id,
        line_start=clause.line_start if clause else None,
        line_end=clause.line_end if clause else None,
    )
    return Rule(
        id=f"r{number:03d}",
        kind=p.kind,
        field=p.field,
        value=_scalar(p.value),
        unit=p.unit,
        narrowing=p.narrowing,
        citation=citation,
        evidence_quote=p.evidence_quote,
        confidence=verdict.confidence,
        status="pending" if verdict.accepted else "rejected",
        lookup_table=p.lookup_table,
        note=_note(verdict),
        # Pieces mode (step 4 of the extraction proof plan): how the rule combines
        # with today's local value and the table a reference op reads.
        op=getattr(p, "op", "set"),
        reference=getattr(p, "reference", None),
        distance_column=getattr(p, "distance_column", None),
        question=getattr(p, "question", None),
    )


def _ordered(verdicts: list[Verdict]) -> list[Verdict]:
    """Review-first rules, then other accepted rules, then rejected ones."""
    kept = [v for v in verdicts if _in_draft(v)]
    first = [v for v in kept if v.accepted and "review_first" in v.flags]
    rest = [v for v in kept if v.accepted and "review_first" not in v.flags]
    return first + rest + [v for v in kept if not v.accepted]


def _thresholds(verdicts: list[Verdict]) -> dict[str, Scalar]:
    """Copy numeric threshold values found in their quotes; provisional until a
    person approves them."""
    found: dict[str, Scalar] = {}
    for v in verdicts:
        value = v.proposal.value
        if not isinstance(value, int | float) or isinstance(value, bool):
            continue
        quoted = "value_not_in_quote" not in v.flags
        if v.accepted and v.proposal.threshold and quoted:
            found.setdefault(v.proposal.field, value)
    return found


def value_conflicts(verdicts: list[Verdict]) -> list[str]:
    """Warn when accepted rules give one field different values; statuses stay.

    A threshold field is named threshold_conflict, because the draft scope keeps
    only the first threshold value.
    """
    values: dict[str, set[object]] = {}
    thresholds: set[str] = set()
    for v in (v for v in verdicts if v.accepted):
        values.setdefault(v.proposal.field, set()).add(v.proposal.value)
        if v.proposal.threshold:
            thresholds.add(v.proposal.field)
    return [
        f"threshold_conflict {field}: {sorted(map(str, seen))}; first one kept"
        if field in thresholds
        else f"value_conflict {field}: {sorted(map(str, seen))}"
        for field, seen in values.items()
        if len(seen) > 1
    ]


def _source(bills: list[BillText]) -> Source:
    metas = [bill.metadata for bill in bills]
    statute = all(bill.format == "statute" for bill in bills)
    status = "enacted" if statute else next((m.status for m in metas if m.status), None)
    return Source(
        kind="bill",
        bill_number=next((m.bill_number for m in metas if m.bill_number), None),
        session_year=next((m.session_year for m in metas if m.session_year), None),
        status=status or "filed",
        effective_date=next(
            (m.effective_date for m in metas if m.effective_date), None
        ),
        # BUG-21 (2026-11-30): a sunset of one statute section ("This section
        # expires", HB 399 s. 163.31803(4)) is not the act's; its sunset_date rule
        # cites that section, so the source keeps only a sunset of the whole act.
        sunset_date=next(
            (m.sunset_date for m in metas if m.sunset_date and not m.sunset_scope),
            None,
        ),
        text_hash=text_hash([bill.sha256 for bill in bills]),
    )


def _same_key(rule: Rule) -> tuple[object, ...]:
    narrow = rule.narrowing.model_dump_json() if rule.narrowing else ""
    unit = rule.citation.clause.split(", ", 1)[-1]
    section = unit.split("(", 1)[0]
    return (
        section,
        rule.field,
        narrow,
        rule.distance_column,
        rule.op,
        json.dumps(rule.value, default=str),
        rule.reference,
    )


def _linked(rules: list[Rule]) -> list[Rule]:
    """Plan step 4: the same value from two pieces of one section is one rule. The
    rules file keeps one citation per rule, so each later one names the first in
    its note ("same rule as r012") and the reviewer sees one fact. Rejected rules
    are not linked."""
    first: dict[tuple[object, ...], str] = {}
    out: list[Rule] = []
    for rule in rules:
        if rule.status == "rejected":
            out.append(rule)
            continue
        key = _same_key(rule)
        if key in first:
            link = f"same rule as {first[key]} (the same value in another piece)"
            note = f"{rule.note}; {link}" if rule.note else link
            rule = rule.model_copy(update={"note": note})
        else:
            first[key] = rule.id
        out.append(rule)
    return out


def _scope_value(value: object) -> object:
    """A scope value without stray spaces or end punctuation (BUG-18, 2026-11-30)."""
    if not isinstance(value, str):
        return value
    return normalize_ws(value).strip(" .,;:") or value


def _scope_key(value: object) -> str:
    """ "Local government" and "local government" are one scope value."""
    return value.casefold() if isinstance(value, str) else json.dumps(value)


def collapse_scope(verdicts: list[Verdict]) -> list[Verdict]:
    """BUG-18 (HB 399 live test, 2026-11-30): 17 near-copy scope rules said "local
    government" once per piece. Accepted scope rules of one statute section, field
    and normalised value become one rule, the first one (a rule no reader disputes
    first); its note lists the other pieces. Every other verdict stays as it is."""
    groups: dict[tuple[object, ...], list[int]] = {}
    out = list(verdicts)
    for i, v in enumerate(out):
        p = v.proposal
        if not (v.accepted and p.kind == "scope" and _in_draft(v)):
            continue
        value = _scope_value(p.value)
        out[i] = v.model_copy(
            update={"proposal": p.model_copy(update={"value": value})}
        )
        narrow = p.narrowing.model_dump_json() if p.narrowing else ""
        key = (piece_answer._section(p.clause_id), p.field, narrow, _scope_key(value))
        groups.setdefault(key, []).append(i)
    dropped: set[int] = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        keep = next(
            (i for i in members if not getattr(out[i].proposal, "disputed", False)),
            members[0],
        )
        others = [out[i].proposal.clause_id for i in members if i != keep]
        p = out[keep].proposal
        also = "also stated in: " + ", ".join(others)
        # Round 2: a dropped member's review reasons (a narrow scope in its own
        # quote) move to the kept rule, so it stays held.
        review = list(
            dict.fromkeys(
                r for i in members for r in getattr(out[i].proposal, "review", [])
            )
        )
        update: dict[str, Any] = {"note": f"{p.note}; {also}" if p.note else also}
        if review:
            update["review"] = review
        out[keep] = out[keep].model_copy(
            update={"proposal": p.model_copy(update=update)}
        )
        dropped.update(i for i in members if i != keep)
    return [v for i, v in enumerate(out) if i not in dropped]


def assemble_draft(
    verdicts: list[Verdict],
    clauses: list[Clause],
    bills: list[BillText],
    *,
    rules_id: str,
    title: str,
    model: str,
    target: Target,
    prompt_version: str = PROMPT_VERSION,
) -> RulesFile:
    """Build the draft rules file; nothing in it is ever approved or edited. The
    source records the provider host and model id the answers came from (A1-2)."""
    by_id = {clause.id: clause for clause in clauses}
    ordered = _ordered(verdicts)
    rules = _linked(
        [
            _rule(n, v, by_id.get(v.proposal.clause_id))
            for n, v in enumerate(ordered, start=1)
        ]
    )
    note = (
        f"Draft compiled by b2p compile with prompt {prompt_version} and model "
        f"{model}; every rule is pending review."
    )
    source = _source(bills).model_copy(
        update={"provider_host": target.host, "provider_model": target.model}
    )
    if source.status == "filed" and not any(b.metadata.status for b in bills):
        note += " Source status not found in the input; filed assumed."
    for meta in (b.metadata for b in bills):
        if meta.sunset_date and meta.sunset_scope:
            note += (
                f" Sunset {meta.sunset_date.isoformat()} covers {meta.sunset_scope} "
                "only, not the whole act; source.sunset_date is left unset."
            )
    note += " " + COUNTY_AREA_REVIEW
    return RulesFile(
        id=rules_id,
        title=title,
        version=DRAFT_VERSION,
        changelog=[
            ChangelogEntry(version=DRAFT_VERSION, date=dt.date.today(), note=note)
        ],
        source=source,
        # A bill names no county or city codes, so the draft scope is statewide: the
        # active state pack's code (A2-3).
        scope=Scope(
            applies_to="state",
            jurisdictions=[states.active().state_fips],
            thresholds=_thresholds(ordered),
        ),
        scenario_type="bill",
        rules=rules,
    )


# A1-6 (Session V07): the compiler flags scope.county_area for review. The draft
# scope is statewide; a reviewer narrowing it to counties sets whole_county for a
# state bill naming counties, while a county ordinance defaults to unincorporated.
COUNTY_AREA_REVIEW = (
    "Review scope.county_area: unset (statewide draft); a state bill naming counties "
    "uses whole_county, a county ordinance defaults to unincorporated."
)


class StepLog(BaseModel):
    """One compile step as the Compile screen shows it."""

    step: Step
    count: int
    detail: str
    seconds: float
    warnings: list[str] = []


class QuestionRef(BaseModel):
    """One question of the cited question file, as the coverage grid heads it."""

    id: str
    dimension: str


class ReaderLog(BaseModel):
    """One AI reader of a compile (live test 2026-11-30 BUG-15): its role ("reader 1",
    "reader 2", "tie-breaker"), the label its votes carry, its host and model, and the
    model requests it sent. calls counts every request, retries included; retries a
    request sent again after a server error or time-out; errors every request that
    failed (a provider error or an answer that could not be read); timeouts the
    errors that hit the time limit. prompt_tokens, completion_tokens and tokens (the
    total) sum the "usage" the host sent with its replies, answers that failed to
    parse included; each is None when the host gave no such count (BUG-15)."""

    role: str
    label: str
    host: str | None
    model: str
    calls: int = 0
    retries: int = 0
    errors: int = 0
    timeouts: int = 0
    tokens: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


def _add(have: int | None, new: int | None) -> int | None:
    return have if new is None else (0 if have is None else have) + new


def _tallied(ask: Ask, row: ReaderLog, guard: threading.Lock) -> Ask:
    """Wrap one reader's ask so its row counts calls, retries, errors and timeouts.
    A retry is the same request object asked again on the same thread (answer's
    _ask_with_retry); a repair builds a new request and is a new call."""
    local = threading.local()

    def asked(request: ChatRequest) -> dict[str, object]:
        again = getattr(local, "last", None) is request
        local.last = request
        with guard:
            row.calls += 1
            row.retries += again
        take_usage()  # drop a count left by an earlier request on this thread
        take_posts()
        try:
            return ask(request)
        except (ProviderError, AnswerError) as exc:
            with guard:
                row.errors += 1
                row.timeouts += "timed out" in str(exc)
            raise
        finally:
            # J10 round 3: an ask that posted more than once (the json_object
            # re-post after a refused schema) counts each post as a call.
            extra = take_posts() - 1
            if extra > 0:
                with guard:
                    row.calls += extra
            used = take_usage()
            if used is not None:
                with guard:
                    row.prompt_tokens = _add(row.prompt_tokens, used[0])
                    row.completion_tokens = _add(row.completion_tokens, used[1])
                    row.tokens = _add(row.tokens, used[2])

    return asked


class CompileLog(BaseModel):
    """What one compile did; written even when the job fails, never with a key."""

    status: Literal["ok", "failed"] = "failed"
    error: str | None = None
    provider: str
    model: str
    # The host and model id every request was keyed for and the answers came from
    # (A1-2, Session V09); never a key. None for a log that asked no model.
    host: str | None = None
    model_id: str | None = None
    # BUG-15 and BUG-13 (2026-11-30): every reader of the compile with its host,
    # model and request counts (ReaderLog), reader 1 first.
    roles: list[ReaderLog] = []
    prompt_version: str = PROMPT_VERSION
    input_sha256: list[str] = []
    warnings: list[str] = []
    steps: list[StepLog] = []
    rejected: list[dict[str, str]] = []
    # How many answers came in each response format mode (json_schema, or the
    # json_object fallback when NaviGator refused the schema); empty for replays.
    json_modes: dict[str, int] = {}
    elapsed_s: float = 0.0
    # Every clause the split gave, with the draft rule ids citing it: LoggedClause
    # dicts for the clause ledger (AMENDMENT-A2 A2-1, read with ledger.log_clauses).
    # Plain dicts left out of the OpenAPI schema, so the app types stay as they are;
    # an old log without it reads as an empty list.
    clauses: SkipJsonSchema[list[dict[str, Any]]] = []
    # Pieces mode (step 4 of the extraction proof plan, 2026-11-23): the number of
    # pieces asked, the piece-by-question coverage counts (rules, none, not
    # answered), each "piece: question" not answered, and every conflict a person
    # must approve. Empty in clause mode.
    pieces: int = 0
    coverage: dict[str, int] = {}
    not_answered: list[str] = []
    conflicts: SkipJsonSchema[list[dict[str, Any]]] = []
    # Step 6: with a second reader, the model-field rules both readers agreed on,
    # kept by the tie-breaker and still disputed, and the draft rule ids still
    # disputed (a person decides each; never approved by default).
    readers: dict[str, int] = {}
    disputed: list[str] = []
    # BUG-15 (2026-11-30): per piece, each model-field rule and which readers agreed
    # ("agreed", "tie-broken") or which one alone found it ("disputed"); empty with
    # one reader.
    piece_votes: dict[str, list[str]] = {}
    # Audit 2026-11-24 (plan step 2): pieces checked against the statute in force
    # before the bill, counted by status ("match", "differs", "statute not given").
    statute: dict[str, int] = {}
    # Plan steps 4 and 7: pieces left with no rule, the word net and the sample.
    no_rule: list[NoRulePiece] = []
    # Step 7: the questions in order (the catch-all last) and, per piece, each
    # question's status (rules, none, not answered) for the review coverage grid.
    questions: list[QuestionRef] = []
    coverage_table: dict[str, dict[str, str]] = {}


class JobError(Exception):
    """A compile that cannot give a draft: no accepted rule, or clashing inputs."""


def statute_year(bill: BillText) -> int:
    """The statute year before the bill's session, the law the bill changes."""
    return (bill.metadata.session_year or dt.date.today().year) - 1


# libyaml dumps the draft about 5 to 9 times faster than pure Python with the same bytes
# and data (Session 07 recheck PERF-2); pure Python only without libyaml. The re-read
# goes through b2p.rules.parse_yaml, which also uses libyaml when it is built.
_DUMPER: type = yaml.CSafeDumper if yaml.__with_libyaml__ else yaml.SafeDumper


def serialize_draft(rf: RulesFile) -> str:
    """The draft as YAML text, keys in model order."""
    return yaml.dump(
        rf.model_dump(mode="json"), Dumper=_DUMPER, sort_keys=False, allow_unicode=True
    )


def validate_draft_text(text: str) -> RulesFile:
    """Re-read the serialized draft through the one guarded loader (b2p.rules, libyaml
    when built) and validate it, so the text written is the text that was checked."""
    return RulesFile.model_validate(parse_yaml(text, "draft"))


def write_atomic(path: Path, text: str) -> None:
    """Write text to path whole, mode 0644 (b2p.io.atomic_write)."""
    atomic_write(path, text, mode=0o644)


def _step(
    step: Step, count: int, detail: str, start: float, warnings: Sequence[str] = ()
) -> StepLog:
    seconds = round(time.monotonic() - start, 3)
    return StepLog(
        step=step, count=count, detail=detail, seconds=seconds, warnings=list(warnings)
    )


def _context(text: str, section: str) -> str:
    """The statute body from its heading on, whitespace collapsed and capped."""
    heads = [h for h in STATUTE_HEADER.finditer(text) if h.group(1) == section]
    body = normalize_ws(text[heads[0].start() if heads else 0 :])[:MAX_CONTEXT_CHARS]
    return "Current statute text (context only, not quotable): " + body


def _resolve(
    bills: list[BillText], cache: Path | None, handlers: Handlers
) -> tuple[dict[str, str], list[str]]:
    """Fetch the current text of every amended section; a miss is only a warning."""
    texts: dict[str, str] = {}
    warnings: list[str] = []
    for bill in (b for b in bills if b.format == "bill"):
        for section in bill.metadata.created_sections:
            warnings.append(f"new_section {section}: created by the bill, not fetched")
        for section in bill.metadata.amended_sections:
            if section in texts:
                continue
            year = statute_year(bill)
            try:
                text = fetch_statute(section, year, cache_dir=cache, handlers=handlers)
                texts[section] = _context(text, section)
            except IngestError as exc:
                warnings.append(f"{section}: {exc}")
    return texts, warnings


def _with_context(clause: Clause, texts: dict[str, str]) -> Clause:
    """Show the model the current statute; quotes are checked on the clause alone."""
    context = texts.get(clause.section or "")
    if not context:
        return clause
    joined = " | ".join(part for part in (clause.parent_context, context) if part)
    return clause.model_copy(update={"parent_context": joined})


def _prepare(
    inputs: Sequence[Input],
    log: CompileLog,
    subsection: str | None,
    cache: Path | None,
    handlers: Handlers,
) -> tuple[list[BillText], list[Clause], set[str]]:
    """Ingest, split and resolve; return bills, clauses with context and struck ids."""
    start = time.monotonic()
    bills: list[BillText] = []
    per_bill: list[list[Clause]] = []
    for source in inputs:
        got = source() if callable(source) else ingest(source, handlers=handlers)
        if not isinstance(got, BillText):
            raise JobError("clause_input: a pieces reader needs pieces mode")
        bill = got
        log.input_sha256.append(bill.sha256)
        bills.append(bill)
        per_bill.append(split(bill, subsection=subsection))
        log.warnings += [w for w in bill.warnings if w not in log.warnings]
    count = sum(len(c) for c in per_bill)
    detail = f"{count} clauses from {len(bills)} inputs"
    log.steps.append(_step("split", count, detail, start))
    start = time.monotonic()
    texts, warnings = _resolve(bills, cache, handlers)
    log.warnings += warnings
    detail = f"{len(texts)} amended sections fetched"
    log.steps.append(_step("resolve_statute", len(texts), detail, start, warnings))
    clauses: list[Clause] = []
    struck: set[str] = set()
    seen: set[str] = set()
    for bill, found in zip(bills, per_bill, strict=True):
        if shared := seen & {c.id for c in found}:
            raise JobError(f"duplicate_clause: inputs share {sorted(shared)[0]}")
        seen |= {c.id for c in found}
        is_bill = bill.format == "bill"
        clauses += [_with_context(c, texts) if is_bill else c for c in found]
        if STRUCK_WARNING in bill.warnings:
            struck.update(c.id for c in found)
    return bills, clauses, struck


def _verify_steps(verdicts: list[Verdict], start: float) -> list[StepLog]:
    """One verify pass does all three steps, so its time goes on the first only."""
    quoted = [v for v in verdicts if not _QUOTE_REASONS & set(v.reasons)]
    accepted = [v for v in verdicts if v.accepted]
    mean = sum(v.confidence for v in accepted) / len(accepted) if accepted else 0.0
    flags = Counter(flag for v in verdicts for flag in v.flags)
    missing = f"{len(verdicts) - len(quoted)} quotes not found in their clause"
    flagged = sum(1 for v in verdicts if v.flags)
    # BUG-16 (2026-11-30): the count is rules with a flag; a flag is not a rejection.
    rejected = (
        f"{flagged} rules carry a flag (a flag is a note for the reviewer, not a "
        f"rejection); {len(verdicts) - len(accepted)} rejected"
    )
    return [
        _step("attach_quotes", len(quoted), missing, start),
        StepLog(
            step="score",
            count=len(accepted),
            detail=f"mean confidence {mean:.2f}",
            seconds=0.0,
        ),
        StepLog(
            step="flag",
            count=flagged,
            detail=rejected,
            seconds=0.0,
            warnings=[f"{f}: {n}" for f, n in flags.items()],
        ),
    ]


def _name(source: str) -> str:
    return source if "://" in source else Path(source).name


def _marked(data: bytes) -> "tuple[list[MarkedLine], str]":
    if data.startswith(b"%PDF-"):
        return pdf_marked_lines(data), "pdf"
    return html_marked_lines(data.decode("utf-8-sig", "replace")), "html"


# Step 9 (2026-11-24): a copy of a bill with planted test rules carries this marker. It
# is compiled only under a rules id that starts with PLANTED_ID, so planted rules never
# enter a real run (the app never names a rules id that way).
PLANTED_MARKER = b"<!-- b2p planted test copy: never a real run -->"
PLANTED_ID = "planted-"


def _refuse_planted(data: bytes, allow: bool) -> None:
    if PLANTED_MARKER in data and not allow:
        raise JobError(
            "planted_copy: this bill holds planted test rules and is never a real "
            f"run (only a rules id that starts with {PLANTED_ID!r} compiles it)"
        )


def read_pieces(
    data: bytes, name: str, *, allow_planted: bool = False
) -> "tuple[BillText, Ledger]":
    """Read a bill's text and its underline and strike markup into pieces."""
    _refuse_planted(data, allow_planted)
    bill = ingest_bytes(data, name)
    lines, kind = _marked(data)
    return bill, build_pieces(lines, source=kind)


def _read_pieces(
    source: Input, handlers: Handlers, allow_planted: bool = False
) -> "tuple[BillText, Ledger, list[MarkedLine] | None]":
    """A reader's result (no marked lines kept), or the bill's own bytes read here."""
    if callable(source):
        got = source()
        if not isinstance(got, tuple):
            raise JobError("pieces_input: pieces mode needs the bill's own markup")
        return got[0], got[1], None
    if isinstance(source, str) and "://" in source and not Path(source).exists():
        data = fetch_url(source, handlers=handlers)
    else:
        data = read_file(Path(source))
    _refuse_planted(data, allow_planted)
    bill = ingest_bytes(data, str(source))
    lines, kind = _marked(data)
    return bill, build_pieces(lines, source=kind), lines


# A cross-check lists at most this many differing lines as warnings; the step counts
# them all.
MAX_CROSS_WARNINGS = 20


def _one_bill_two_ways(
    reads: "list[tuple[BillText, Ledger, list[MarkedLine] | None]]",
) -> bool:
    """Two inputs that are the HTML and the PDF of one bill: same pieces, both kinds."""
    if len(reads) != 2 or any(r[2] is None for r in reads):
        return False
    kinds = {r[1].source for r in reads}
    ids = [[p.id for p in r[1].pieces] for r in reads]
    return kinds == {"html", "pdf"} and bool(set(ids[0]) & set(ids[1]))


def _statute_check(
    ledger: Ledger, bills: list[BillText], cache: Path | None, handlers: Handlers
) -> tuple[dict[str, int], int, list[str]]:
    """Plan step 2: each amended piece's before text against the statute in force
    before the bill; a statute that cannot be read and every difference are
    warnings, never hidden."""
    year = statute_year(bills[0])
    sections = sorted({p.section for p in ledger.pieces if p.section})
    texts: dict[str, str] = {}
    warnings: list[str] = []
    for section in sections:
        try:
            texts[section] = fetch_statute(
                section, year, cache_dir=cache, handlers=handlers
            )
        except IngestError as exc:
            warnings.append(f"statute_check: {section} not read ({year}): {exc}")
    report = statute_check(ledger, before=texts, after=None)
    for row in report.rows:
        if row.before in ("differs", "moved", "restructured"):
            warnings.append(
                f"statute_check: {row.piece_id}: before text {row.before} from the "
                f"{year} statute"
            )
    counts = {k: v for k, v in report.counts.items() if k != "no enacted text yet"}
    return counts, report.counts.get("checked", 0), warnings


def _outside(
    ledger: Ledger, bills: list[BillText], cache: Path | None, handlers: Handlers
) -> tuple[dict[str, str], list[str]]:
    """The statute text of paragraphs the pieces cite but the bill does not print;
    a statute that cannot be fetched is a warning, as in clause mode."""
    cited = {ref for p in ledger.pieces for ref in p.refers_outside}
    sections = sorted({ref.split("(")[0] for ref in cited})
    units: dict[str, str] = {}
    warnings: list[str] = []
    year = statute_year(bills[0])
    for section in sections:
        try:
            text = fetch_statute(section, year, cache_dir=cache, handlers=handlers)
        except IngestError as exc:
            warnings.append(f"{section}: {exc}")
            continue
        units |= {c.id: c.text for c in split_statute(text, section)}
    found = {
        ref: " ".join(t for path, t in units.items() if path.startswith(ref))
        for ref in sorted(cited)
    }
    return {ref: text for ref, text in found.items() if text}, warnings


def _prepare_pieces(
    inputs: Sequence[Input],
    log: CompileLog,
    cache: Path | None,
    handlers: Handlers,
    allow_planted: bool = False,
) -> tuple[list[BillText], Ledger, dict[str, str]]:
    """Read each bill's markup into pieces (one ledger) and fetch cited text."""
    start = time.monotonic()
    bills: list[BillText] = []
    found: list[Any] = []
    kinds: list[str] = []
    reads = [_read_pieces(source, handlers, allow_planted) for source in inputs]
    if _one_bill_two_ways(reads):
        # Plan step 1: the HTML and the PDF of one bill must read the same; every
        # differing line is a warning and the HTML (tagged markup) is the one used.
        html = next(r for r in reads if r[1].source == "html")
        pdf = next(r for r in reads if r[1].source == "pdf")
        diffs = cross_check(html[2] or [], pdf[2] or [])
        log.input_sha256.append(pdf[0].sha256)
        log.warnings += [f"cross_check: {d}" for d in diffs[:MAX_CROSS_WARNINGS]]
        log.steps.append(
            _step(
                "cross_check",
                len(diffs),
                f"html against pdf: {len(diffs)} lines differ",
                start,
            )
        )
        reads = [html]
    for bill, built, _ in reads:
        if bill.format != "bill":
            raise JobError(f"pieces_input: {_name(bill.source)} is not a bill")
        log.input_sha256.append(bill.sha256)
        bills.append(bill)
        kinds.append(built.source)
        if built.uncovered:
            log.warnings.append(f"{len(built.uncovered)} printed lines in no piece")
        log.warnings += built.warnings
        found += built.pieces
    ids = [p.id for p in found]
    if len(ids) != len(set(ids)):
        raise JobError("duplicate_clause: inputs share a piece id")
    sources = kinds[0] if len(set(kinds)) == 1 else "+".join(kinds)
    ledger = Ledger(source=sources, pieces=found, uncovered=[], warnings=[])
    log.pieces = len(found)
    log.steps.append(_step("split", len(found), f"{len(found)} pieces", start))
    start = time.monotonic()
    outside, warnings = _outside(ledger, bills, cache, handlers)
    log.warnings += warnings
    detail = f"{len(outside)} cited paragraphs read from the statute"
    log.steps.append(_step("resolve_statute", len(outside), detail, start, warnings))
    start = time.monotonic()
    log.statute, checked, warnings = _statute_check(ledger, bills, cache, handlers)
    log.warnings += warnings
    # BUG-16 (2026-11-30): the counts add up. log.statute counts both sides of each
    # piece; with no enacted text yet, a statute unit's before side holds its status
    # and a piece that is not a statute unit is counted on both sides.
    before = ", ".join(
        f"{k} {v}"
        for k, v in log.statute.items()
        if k not in ("checked", "not a statute unit")
    )
    other = len(ledger.pieces) - checked
    detail = (
        f"{len(ledger.pieces)} pieces: {checked} statute units checked against the "
        f"{statute_year(bills[0])} statute (before text: {before or 'none'}); "
        f"{other} pieces are not a statute unit (bill sections and front matter)"
    )
    log.steps.append(_step("statute_check", checked, detail, start))
    return bills, ledger, outside


def _buildable(
    verdicts: list[Verdict],
) -> tuple[list[Verdict], list[dict[str, str]]]:
    """Split off rules the rules file cannot hold yet (a parking distance with no
    distance column, an op that needs a number); they are listed for review."""
    kept: list[Verdict] = []
    held: list[dict[str, str]] = []
    for v in verdicts:
        try:
            _rule(1, v, None)
        except ValidationError as exc:
            reason = "; ".join(str(e["msg"]) for e in exc.errors())[:200]
            held.append(
                {
                    "clause": v.proposal.clause_id,
                    "field": v.proposal.field,
                    "codes": f"needs_review: {reason}",
                    "in_draft": "no",
                }
            )
            continue
        kept.append(v)
    return kept, held


def compile_bill(
    inputs: Sequence[Input],
    ask: Ask,
    *,
    provider: str,
    model: str,
    target: Target,
    rules_id: str,
    title: str,
    out: Path,
    log: Path | None = None,
    subsection: str | None = None,
    statute_cache: Path | None = None,
    handlers: Handlers = (),
    json_modes: Counter[str] | None = None,
    ledger: tuple[Path, Path] | None = None,
    pieces: bool = False,
    second: "piece_answer.Reader | None" = None,
    tiebreak: "piece_answer.Reader | None" = None,
    custom: Sequence[CustomQuestion] = (),
    skip: Sequence[str] = (),
    progress: "piece_answer.Progress | None" = None,
) -> CompileLog:
    """Compile inputs into one draft at out; the log is written even on failure.
    progress(stage, done, total) is told each piece read (pieces mode, BUG-14).
    custom: the project's own questions, asked after the cited set (pieces mode);
    skip: cited question ids the user switched off (the catch-all is always asked).
    json_modes is the counter the provider fills; the log copies it when written.
    ledger names the clause ledger CSV and Markdown, written after the log and
    before the draft, so a draft never stands without its ledger."""
    start = time.monotonic()
    result = CompileLog(
        provider=provider, model=model, host=target.host, model_id=target.model
    )
    modes: Counter[str] = Counter() if json_modes is None else json_modes
    ask, second, tiebreak = _tally_readers(result, ask, target, model, second, tiebreak)
    try:
        _chat_only([target.model] + [r.target.model for r in (second, tiebreak) if r])
        if pieces:
            proposals, clauses, bills, struck = _answer_pieces(
                inputs,
                ask,
                target,
                result,
                statute_cache,
                handlers,
                second=second,
                tiebreak=tiebreak,
                first_label=model,
                allow_planted=rules_id.startswith(PLANTED_ID),
                custom=custom,
                skip=skip,
                progress=progress,
            )
        else:
            bills, clauses, struck = _prepare(
                inputs, result, subsection, statute_cache, handlers
            )
            begin = time.monotonic()
            found, errors = extract_all(clauses, ask, target)
            proposals = list(found)
            detail = f"{len(proposals)} proposals from {len(clauses)} clauses"
            result.steps.append(_step("extract", len(proposals), detail, begin, errors))
        begin = time.monotonic()
        verdicts = verify_all(proposals, clauses, struck_clauses=struck)
        result.steps += _verify_steps(verdicts, begin)
        held: list[dict[str, str]] = []
        if pieces:
            verdicts, held = _buildable(verdicts)
            verdicts = collapse_scope(verdicts)
            accepted = [
                v.proposal
                for v in verdicts
                if v.accepted and isinstance(v.proposal, piece_answer.PieceProposal)
            ]
            result.conflicts = [
                c.model_dump(mode="json") for c in piece_answer.conflicts(accepted)
            ]
        result.rejected = rejected_entries(verdicts) + held
        result.warnings += value_conflicts(verdicts)
        if not any(v.accepted for v in verdicts):
            raise JobError("no_rules: no rule survived verification")
        draft = assemble_draft(
            verdicts,
            clauses,
            bills,
            rules_id=rules_id,
            title=title,
            model=model,
            target=target,
            prompt_version=result.prompt_version,
        )
        if pieces:
            result.disputed = [
                f"r{n:03d}"
                for n, v in enumerate(_ordered(verdicts), start=1)
                if getattr(v.proposal, "disputed", False)
            ]
        logged = logged_clauses(clauses, draft, result.rejected)
        result.clauses = [c.model_dump() for c in logged]
        if pieces:
            result.no_rule = no_rule_pieces(clauses, draft)
        text = serialize_draft(draft)
        validate_draft_text(text)
        result.status = "ok"
        result.json_modes = dict(modes)
        _write_log(log, result, start)  # the log first: a log failure leaves no draft
        if ledger is not None:
            built = build_ledger(result, draft, rules_name=str(out))
            _write(ledger[0], ledger_csv(built))
            _write(ledger[1], ledger_md(built))
        _write(out, text)
        return result
    except (IngestError, JobError) as exc:
        result.error = str(exc)
    except ProviderError as exc:
        result.error = f"provider_error: {exc}"
    except Exception as exc:  # noqa: BLE001 - only the type, never a message
        result.error = f"internal: {type(exc).__name__}"
    result.status = "failed"
    # No draft is written, so no rejected proposal is in one.
    result.rejected = [dict(r, in_draft="no") for r in result.rejected]
    result.json_modes = dict(modes)
    with contextlib.suppress(JobError):  # an unwritable log; the result says why
        _write_log(log, result, start)
    return result


def _chat_only(models: Sequence[str]) -> None:
    """Refuse a reader model whose name marks it as no chat model (an image, speech,
    embedding, rerank or moderation model; provider.is_chat_model by name) before any
    request is sent (J10 round 2, BUG-3: the API takes any model id)."""
    for name in models:
        if not is_chat_model({"id": name}):
            raise JobError(
                f"model_not_chat: {name} is not a chat model (its name marks an "
                "image, speech, embedding, rerank or moderation model); pick a chat "
                "model. Nothing was asked."
            )


def _tally_readers(
    result: CompileLog,
    ask: Ask,
    target: Target,
    model: str,
    second: "piece_answer.Reader | None",
    tiebreak: "piece_answer.Reader | None",
) -> "tuple[Ask, piece_answer.Reader | None, piece_answer.Reader | None]":
    """Give each reader a ReaderLog row in result.roles and a counting ask."""
    guard = threading.Lock()

    def row(role: str, label: str, on: Target) -> ReaderLog:
        one = ReaderLog(role=role, label=label, host=on.host, model=on.model)
        result.roles.append(one)
        return one

    ask = _tallied(ask, row("reader 1", model, target), guard)
    out: list[piece_answer.Reader | None] = []
    for role, reader in (("reader 2", second), ("tie-breaker", tiebreak)):
        if reader is None:
            out.append(None)
            continue
        counted = _tallied(reader.ask, row(role, reader.label, reader.target), guard)
        out.append(reader._replace(ask=counted))
    return ask, out[0], out[1]


def _piece_votes(
    proposals: Sequence[Any],
    second: "piece_answer.Reader | None",
    tiebreak: "piece_answer.Reader | None",
) -> dict[str, list[str]]:
    """Per piece, each voted model-field rule and who agreed (BUG-15)."""
    if second is None:
        return {}
    out: dict[str, list[str]] = {}
    for p in proposals:
        votes = list(getattr(p, "votes", []))
        if not votes or votes == ["code"] or p.field not in REGISTRY:
            continue
        rule = f"{p.field} {p.op} {json.dumps(p.value, default=str)}"
        if getattr(p, "disputed", False):
            said = f"disputed: only {', '.join(votes)} found it"
        elif len(votes) > 1 and tiebreak is not None and votes[-1] == tiebreak.label:
            said = f"tie-broken: {votes[0]} and the tie-breaker {votes[-1]}"
        elif len(votes) > 1:
            said = f"agreed: {' and '.join(votes)}"
        else:
            continue
        out.setdefault(p.clause_id, []).append(f"{rule}: {said}")
    return out


def _answer_pieces(
    inputs: Sequence[Input],
    ask: Ask,
    target: Target,
    result: CompileLog,
    cache: Path | None,
    handlers: Handlers,
    *,
    second: "piece_answer.Reader | None" = None,
    tiebreak: "piece_answer.Reader | None" = None,
    first_label: str = "first reader",
    allow_planted: bool = False,
    custom: Sequence[CustomQuestion] = (),
    skip: Sequence[str] = (),
    progress: "piece_answer.Progress | None" = None,
) -> tuple[list[Any], list[Clause], list[BillText], set[str]]:
    """Pieces mode: read pieces, ask each one every question and the catch-all,
    and record coverage and conflicts in the log. Quotes are checked against the
    text in force after the bill only, so struck words cannot pass."""
    result.prompt_version = piece_answer.PROMPT_VERSION
    bills, ledger, outside = _prepare_pieces(
        inputs, result, cache, handlers, allow_planted
    )
    begin = time.monotonic()
    book = with_custom(without(load_questions(), list(skip)), list(custom))
    answers = piece_answer.answer_all(
        ledger,
        book,
        ask,
        target,
        outside=outside,
        second=second,
        tiebreak=tiebreak,
        first_label=first_label,
        progress=progress,
    )
    answers.proposals = _custom_yes_no(answers.proposals, custom)
    result.piece_votes = _piece_votes(answers.proposals, second, tiebreak)
    result.coverage = answers.counts
    result.readers = answers.readers
    result.questions = [
        QuestionRef(id=q.id, dimension=q.dimension) for q in book.questions
    ] + [QuestionRef(id=piece_answer.CATCH_ALL, dimension="No question fits")]
    result.coverage_table = {pid: dict(row) for pid, row in answers.coverage.items()}
    result.not_answered = [
        f"{pid}: {qid}"
        for pid, row in answers.coverage.items()
        for qid, status in row.items()
        if status == "not answered"
    ]
    # BUG-16 (2026-11-30): the detail says what each number counts.
    asked = sum(1 for p in ledger.pieces if p.id != FRONT)
    front = " (front matter not asked)" if asked < len(ledger.pieces) else ""
    rows = answers.coverage.values()
    no_rule = sum(1 for row in rows if "rules" not in row.values())
    only_catch = sum(
        1
        for row in rows
        if row.get(piece_answer.CATCH_ALL) == "rules"
        and list(row.values()).count("rules") == 1
    )
    detail = (
        f"{len(answers.proposals)} proposals from {len(ledger.pieces)} pieces, "
        f"{asked} asked{front}, each against {len(book.questions) + 1} questions; "
        f"{answers.counts['not answered']} not answered; {no_rule} pieces gave no "
        f"rule; {only_catch} pieces gave rules only under no question fits"
    )
    result.steps.append(
        _step("extract", len(answers.proposals), detail, begin, answers.errors)
    )
    return list(answers.proposals), piece_answer.as_clauses(ledger), bills, set()


_YES = frozenset({"yes", "true", "y"})
_NO = frozenset({"no", "false", "n"})


def _custom_yes_no(proposals: list[Any], custom: Sequence[CustomQuestion]) -> list[Any]:
    """BUG-17 (2026-11-30): a yes/no question's value is True or False. "yes" or
    "no" in words is read as the bool, noted; any other value (the quote as text) is
    rejected with custom_yes_no_not_true_or_false."""
    yes_no = {c.id for c in custom if c.answer == "yes_no"}
    if not yes_no:
        return proposals
    out = []
    for p in proposals:
        if p.question in yes_no and not isinstance(p.value, bool):
            word = str(p.value).strip().strip(".").casefold()
            if word in _YES or word in _NO:
                read = f"code read {p.value!r} as {word in _YES}"
                note = f"{p.note}; {read}" if p.note else read
                # The same hold a JSON bool gets in answer._review (round 2), the
                # ban polarity check included (J10 final round).
                review = [*p.review]
                for why in piece_answer.bool_review(
                    p.field, word in _YES, p.evidence_quote
                ):
                    if why not in review:
                        review.append(why)
                update = {"value": word in _YES, "note": note, "review": review}
                p = p.model_copy(update=update)
            else:
                bad = [*p.problems, "custom_yes_no_not_true_or_false"]
                p = p.model_copy(update={"problems": bad})
        out.append(p)
    return out


def _write(path: Path, text: str) -> None:
    try:
        write_atomic(path, text)
    except OSError as exc:
        raise JobError(f"unwritable: {path.name} ({type(exc).__name__})") from None


def _write_log(log: Path | None, result: CompileLog, start: float) -> None:
    result.elapsed_s = round(time.monotonic() - start, 3)
    if log is not None:
        _write(log, result.model_dump_json(indent=2) + "\n")


def dump_requests(
    inputs: Sequence[Input],
    out_dir: Path,
    *,
    subsection: str | None = None,
    statute_cache: Path | None = None,
    handlers: Handlers = (),
    target: Target,
) -> int:
    """Write one request JSON per clause into out_dir, all at once or not at all;
    each is keyed for target (key v2)."""
    log = CompileLog(provider="none", model="none")
    _, clauses, _ = _prepare(inputs, log, subsection, statute_cache, handlers)
    try:
        temp = Path(tempfile.mkdtemp(prefix=".b2p-", suffix=".tmp", dir=out_dir.parent))
    except OSError as exc:
        raise JobError(f"unwritable: {out_dir.name} ({type(exc).__name__})") from None
    try:
        for clause in clauses:
            request = build_request(clause, target)
            text = request.model_dump_json(indent=2) + "\n"
            (temp / f"{request.key}.json").write_text(text, encoding="utf-8")
        os.chmod(temp, 0o755)  # noqa: S103 - shared with a subagent, like 0644 files
        move_dir(temp, out_dir)
    except OSError as exc:
        shutil.rmtree(temp, ignore_errors=True)
        raise JobError(f"unwritable: {out_dir.name} ({type(exc).__name__})") from None
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    return len(clauses)
