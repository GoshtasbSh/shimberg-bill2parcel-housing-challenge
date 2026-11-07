"""This module turns verified proposals into a draft rules file and runs a compile.

Every draft rule is pending or rejected, scope and threshold rules come first, and the
draft is written atomically so a failed job leaves nothing behind.
Session 07 made it, the assemble stage of the bill compiler.
"""

import contextlib
import datetime as dt
import hashlib
import os
import shutil
import tempfile
import time
import unicodedata
import urllib.request
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel
from pydantic.json_schema import SkipJsonSchema

from b2p import states
from b2p.compiler.extract import PROMPT_VERSION, build_request, extract_all
from b2p.compiler.ingest import (
    STATUTE_HEADER,
    STRUCK_WARNING,
    BillText,
    IngestError,
    ingest,
)
from b2p.compiler.ledger import (
    build_ledger,
    ledger_csv,
    ledger_md,
    logged_clauses,
)
from b2p.compiler.provider import Ask, ProviderError, Target
from b2p.compiler.split import Clause, fetch_statute, split
from b2p.compiler.verify import Verdict, normalize_ws, verify_all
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
Input = str | Path | Callable[[], BillText]
Step = Literal["split", "resolve_statute", "extract", "attach_quotes", "score", "flag"]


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
    flagged = [flag for flag in _NOTED_FLAGS if flag in verdict.flags]
    if flagged:
        parts.append("flags: " + ", ".join(flagged))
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
        sunset_date=next((m.sunset_date for m in metas if m.sunset_date), None),
        text_hash=text_hash([bill.sha256 for bill in bills]),
    )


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
    rules = [
        _rule(n, v, by_id.get(v.proposal.clause_id))
        for n, v in enumerate(ordered, start=1)
    ]
    note = (
        f"Draft compiled by b2p compile with prompt {prompt_version} and model "
        f"{model}; every rule is pending review."
    )
    source = _source(bills).model_copy(
        update={"provider_host": target.host, "provider_model": target.model}
    )
    if source.status == "filed" and not any(b.metadata.status for b in bills):
        note += " Source status not found in the input; filed assumed."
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
        bill = source() if callable(source) else ingest(source, handlers=handlers)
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
    rejected = f"{len(verdicts) - len(accepted)} rejected"
    flagged = sum(1 for v in verdicts if v.flags)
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
) -> CompileLog:
    """Compile inputs into one draft at out; the log is written even on failure.
    json_modes is the counter the provider fills; the log copies it when written.
    ledger names the clause ledger CSV and Markdown, written after the log and
    before the draft, so a draft never stands without its ledger."""
    start = time.monotonic()
    result = CompileLog(
        provider=provider, model=model, host=target.host, model_id=target.model
    )
    modes: Counter[str] = Counter() if json_modes is None else json_modes
    try:
        bills, clauses, struck = _prepare(
            inputs, result, subsection, statute_cache, handlers
        )
        begin = time.monotonic()
        proposals, errors = extract_all(clauses, ask, target)
        detail = f"{len(proposals)} proposals from {len(clauses)} clauses"
        result.steps.append(_step("extract", len(proposals), detail, begin, errors))
        begin = time.monotonic()
        verdicts = verify_all(proposals, clauses, struck_clauses=struck)
        result.steps += _verify_steps(verdicts, begin)
        result.rejected = rejected_entries(verdicts)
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
        )
        logged = logged_clauses(clauses, draft, result.rejected)
        result.clauses = [c.model_dump() for c in logged]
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
