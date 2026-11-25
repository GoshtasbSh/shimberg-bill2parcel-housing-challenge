"""This module builds the clause ledger: one row per statute clause the compiler saw.

Each row counts the rules proposed from the clause by their status in a rules file and
says whether the clause is modelled, not modelled (and why) or needs a human check.
Session V01 made it (AMENDMENT-A2 A2-1); b2p compile and b2p clause-ledger write it.
"""

import csv
import hashlib
import io
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from b2p.compiler.split import Clause
from b2p.fields import is_known_field
from b2p.rules import RulesFile, rules_hash

if TYPE_CHECKING:
    from b2p.compiler.assemble import CompileLog

KINDS = ("parameter", "principle", "exemption", "scope", "date")
COLUMNS = (
    "clause_id",
    "citation",
    "rule_ids",
    "rules_proposed",
    "pending",
    "rejected_by_verifier",
    "approved",
    "edited",
    "rejected_by_reviewer",
    "status",
)
NO_RULE = "no rule proposed: human check"
# Plan steps 4 and 7 (audit 2026-11-24): a piece left with no rule that holds the words
# a rule needs, in its own text or its lead-in ("... may not require ... associated
# with:"), is checked first; up to NO_RULE_SAMPLE others are a fixed random sample.
WORD_NET = re.compile(
    r"\b(?:shall|must|may\s+not|except|percent|feet|foot|stories|story|acres?|"
    r"dollars?|days?)\b|%|\$",
    re.IGNORECASE,
)
NO_RULE_SAMPLE = 10


def word_net(text: str, lead_in: str = "") -> bool:
    """True when a piece's text or its lead-in holds a word a rule needs."""
    return bool(WORD_NET.search(text) or WORD_NET.search(lead_in))


class NoRulePiece(BaseModel):
    """A piece with no rule left after the checks: in the word net, or in the sample."""

    piece: str
    word_net: bool
    sample: bool = False


def no_rule_pieces(clauses: Sequence[Clause], draft: RulesFile) -> list[NoRulePiece]:
    """Every piece no draft rule (other than a rejected one) cites, in bill order.
    The sample is the NO_RULE_SAMPLE pieces outside the word net with the lowest
    sha256 of id and text: random, and the same on every run of the same bill."""
    ruled = {r.citation.clause for r in draft.rules if r.status != "rejected"}
    out = [
        NoRulePiece(piece=c.id, word_net=word_net(c.text, c.parent_context))
        for c in clauses
        if c.id not in ruled
    ]
    rest = sorted(
        (n for n in out if not n.word_net),
        key=lambda n: hashlib.sha256(
            (n.piece + next(c.text for c in clauses if c.id == n.piece)).encode()
        ).hexdigest(),
    )
    for n in rest[:NO_RULE_SAMPLE]:
        n.sample = True
    return out


_VERIFIER_NOTE = "rejected: "
# The review sheet line "json_schema 76 (of 76 clauses)" names the clause total.
_REVIEW_TOTAL = re.compile(r"\(of (\d+) clauses\)")


class LoggedClause(BaseModel):
    """One clause as the compile log records it, with the draft rule ids citing it.
    rejected maps a draft rule id the verifier rejected to its codes; dropped holds
    the codes of rejected proposals left out of the draft (they had no quote)."""

    id: str
    line_start: int | None = None
    line_end: int | None = None
    rules: list[str] = []
    rejected: dict[str, str] = {}
    dropped: list[str] = []


def logged_clauses(
    clauses: Sequence[Clause], draft: RulesFile, rejected: list[dict[str, str]]
) -> list[LoggedClause]:
    """The log's clause list in split order, one pass over clauses, rules, rejections.
    A rule citing a clause the split did not give is listed after the others."""
    entries = {
        c.id: LoggedClause(id=c.id, line_start=c.line_start, line_end=c.line_end)
        for c in clauses
    }
    for rule in draft.rules:
        clause = rule.citation.clause
        entry = entries.setdefault(clause, LoggedClause(id=clause))
        entry.rules.append(rule.id)
        if rule.status == "rejected":
            entry.rejected[rule.id] = (rule.note or "").removeprefix(_VERIFIER_NOTE)
    for e in rejected:
        if e.get("in_draft") == "no":
            clause = e.get("clause", "")
            entries.setdefault(clause, LoggedClause(id=clause)).dropped.append(
                e.get("codes", "")
            )
    return list(entries.values())


def log_clauses(log: "CompileLog") -> list[LoggedClause]:
    """The log's clause list as LoggedClause models (the log stores plain dicts)."""
    return [LoggedClause.model_validate(c) for c in log.clauses]


@dataclass(frozen=True)
class Ledger:
    """The ledger rows plus what its header states."""

    title: str
    rules_name: str
    rows: list[dict[str, str]]
    clause_total: int | None
    source: str
    input_sha256: list[str]
    rules_sha256: str
    statuses: Counter[str]
    kinds: Counter[str]
    verifier: int
    dropped: int
    fallback: str | None
    # Set by split_ledger (V27): the statute texts the clauses were split from, as
    # given on the command line; empty for a ledger built from a compile log.
    statutes: tuple[str, ...] = ()


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def _citation(clause: str, start: int | None, end: int | None) -> str:
    if start is None:
        return f"s. {clause}"
    return f"s. {clause}, text lines {start}-{end if end is not None else start}"


def _codes(values: Sequence[str]) -> str:
    return ", ".join(
        sorted({c.strip() for v in values for c in v.split(",") if c.strip()})
    )


def _row(
    clause: str,
    citation: str,
    ids: list[str],
    rf_rules: Mapping[str, tuple[str, str]],
    verifier: dict[str, str],
    dropped: list[str],
    gaps: Mapping[str, list[str]] | None = None,
) -> dict[str, str]:
    """One row; counts come from rule statuses in the rules file only."""
    pending: list[str] = []
    approved: list[str] = []
    edited: list[str] = []
    reviewer: list[str] = []
    modelled: list[str] = []
    unused: list[str] = []
    by_verifier: list[str] = []
    for rid in ids:
        status, field = rf_rules[rid]
        if status == "rejected":
            (by_verifier if rid in verifier else reviewer).append(rid)
        elif status == "pending":
            pending.append(rid)
        else:
            (approved if status == "approved" else edited).append(rid)
            if is_known_field(field):
                modelled.append(rid)
            else:
                unused.append(f"{field} ({rid})")
    proposed = len(ids) + len(dropped)
    if modelled:
        gaps = gaps or {}
        full = [rid for rid in modelled if not gaps.get(rid)]
        parts = ["modelled by " + ", ".join(full)] if full else []
        parts += [
            f"modelled by {rid}, data NOT FOUND: " + "; ".join(gaps[rid])
            for rid in modelled
            if gaps.get(rid)
        ]
        status_text = "; ".join(parts)
    elif proposed == 0:
        status_text = NO_RULE
    else:
        reasons = []
        if pending:
            reasons.append("pending review: " + ", ".join(pending))
        if unused:
            reasons.append("field not consumed by the engine: " + ", ".join(unused))
        if reviewer:
            reasons.append("rejected by the reviewer: " + ", ".join(reviewer))
        if by_verifier or dropped:
            codes = _codes([verifier[r] for r in by_verifier] + dropped)
            reasons.append("rejected by the verifier: " + codes)
        status_text = "not modelled: " + "; ".join(reasons)
    counts = (
        proposed,
        len(pending),
        len(by_verifier) + len(dropped),
        len(approved),
        len(edited),
        len(reviewer),
    )
    cells = [clause, citation, " ".join(ids), *map(str, counts), status_text]
    return dict(zip(COLUMNS, map(_ascii, cells), strict=True))


def _mismatch(clauses: list[LoggedClause], rf: RulesFile) -> str | None:
    """Why the log's rule ids cannot be joined to the rules file, or None."""
    if not clauses:
        return "the compile log lists no clauses"
    logged = {rid: c.id for c in clauses for rid in c.rules}
    filed = {r.id: r.citation.clause for r in rf.rules}
    if logged == filed:
        return None
    # V19 WP3: rules a reviewer added on clauses the log has still join by clause.
    if logged.items() <= filed.items() and set(filed.values()) <= {
        c.id for c in clauses
    }:
        return None
    only_log, only_file = logged.keys() - filed, filed.keys() - logged
    moved = sum(1 for k in logged.keys() & filed if logged[k] != filed[k])
    return (
        f"rule ids do not match ({len(only_log)} only in the log, {len(only_file)} "
        f"only in the rules file, {moved} cite another clause)"
    )


def _section_key(clause: str, line: int | None) -> tuple[str, int, str]:
    return clause.split("(", 1)[0], line or 0, clause


def build_ledger(
    log: "CompileLog",
    rf: RulesFile,
    *,
    rules_name: str,
    review: Path | None = None,
) -> Ledger:
    """Join the log's clauses to the rules file statuses by rule id, one pass each.
    If the ids do not match, rows come from the rules file (and the review sheet's
    clause total) only, and the header says so."""
    rf_rules = {r.id: (r.status, r.field) for r in rf.rules}
    # V19: what input data each approved rule lacks (b2p.scenario.rule_data_gaps).
    from b2p.scenario import rule_data_gaps

    gaps = {
        r.id: rule_data_gaps(r) for r in rf.rules if r.status in ("approved", "edited")
    }
    clauses = log_clauses(log)
    reason = _mismatch(clauses, rf)
    rows: list[dict[str, str]] = []
    verifier_total = 0
    dropped_total = 0
    if reason is None:
        logged = {rid for c in clauses for rid in c.rules}
        added: dict[str, list[str]] = {}
        for r in rf.rules:
            if r.id not in logged:
                added.setdefault(r.citation.clause, []).append(r.id)
        for c in clauses:
            cite = _citation(c.id, c.line_start, c.line_end)
            ids = [*c.rules, *added.get(c.id, [])]
            rows.append(_row(c.id, cite, ids, rf_rules, c.rejected, c.dropped, gaps))
            dropped_total += len(c.dropped)
        total: int | None = len(clauses)
        replay = log.provider == "fake"
        what = (
            "replayed compile log (recordings, zero live calls)"
            if replay
            else f"compile log (provider {log.provider}, model {log.model})"
        )
        source = f"{what} joined to {rules_name} statuses by rule id"
        n_added = sum(len(v) for v in added.values())
        if n_added:
            source += (
                f", plus {n_added} rules added in review, joined by the clause they "
                "cite"
            )
    else:
        grouped: dict[str, list[str]] = {}
        lines: dict[str, tuple[int | None, int | None]] = {}
        verifier: dict[str, str] = {}
        for r in rf.rules:
            grouped.setdefault(r.citation.clause, []).append(r.id)
            cited = r.citation
            lines.setdefault(cited.clause, (cited.line_start, cited.line_end))
            note = r.note or ""
            if r.status == "rejected" and note.startswith(_VERIFIER_NOTE):
                verifier[r.id] = note.removeprefix(_VERIFIER_NOTE)
        for clause in sorted(grouped, key=lambda k: _section_key(k, lines[k][0])):
            cite = _citation(clause, *lines[clause])
            rows.append(
                _row(clause, cite, grouped[clause], rf_rules, verifier, [], gaps)
            )
        total = None
        review_name = review.name if review else "no review sheet"
        if review is not None and review.is_file():
            found = _REVIEW_TOTAL.search(review.read_text(encoding="utf-8"))
            total = int(found.group(1)) if found else None
        source = (
            f"{review_name} + {rules_name} (fallback: {reason}; rows are the clauses "
            "the rules file cites, verifier rejections read from rule notes)"
        )
    verifier_total = sum(int(r["rejected_by_verifier"]) for r in rows) - dropped_total
    return Ledger(
        title=rf.title,
        rules_name=rules_name,
        rows=rows,
        clause_total=total,
        source=_ascii(source),
        input_sha256=list(log.input_sha256),
        rules_sha256=rules_hash(rf),
        statuses=Counter(r.status for r in rf.rules),
        kinds=Counter(r.kind for r in rf.rules),
        verifier=verifier_total,
        dropped=dropped_total,
        fallback=reason,
    )


def ledger_csv(ledger: Ledger) -> str:
    """The rows as CSV in clause order, one header line, LF line ends."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(ledger.rows)
    return out.getvalue()


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def ledger_md(ledger: Ledger) -> str:
    """The ledger as Markdown: what it is, the totals and their sources, the rows."""
    rows = ledger.rows
    modelled = sum(1 for r in rows if r["status"].startswith("modelled by"))
    with_gap = sum(
        1
        for r in rows
        if r["status"].startswith("modelled by") and "data NOT FOUND" in r["status"]
    )
    no_rule = sum(1 for r in rows if r["status"] == NO_RULE)
    total = ledger.clause_total
    n = str(total) if total is not None else "an unknown number of"
    unlisted = ""
    if ledger.fallback:
        missing = "unknown" if total is None else str(total - len(rows))
        unlisted = (
            f" Clauses with no rule are not listed in this fallback ({missing}); "
            "each needs a human check."
        )
    st, kinds = ledger.statuses, ledger.kinds
    reviewer = st["rejected"] - ledger.verifier
    kind_text = ", ".join(f"{kinds[k]} {k}" for k in KINDS)
    lines = [
        f"# Clause ledger: {ledger.title}",
        "",
        "This ledger lists every statute clause the compiler saw, one row per clause, "
        "with the rules proposed from it counted by their review status. A clause is "
        "modelled only when an approved or edited rule on a field the engine consumes "
        "cites it; a modelled clause still needs a human check that its rules capture "
        "the whole clause, and every other clause is not modelled.",
        "Written by b2p compile or b2p clause-ledger (Session V01 made them, "
        "AMENDMENT-A2 A2-1); regenerate it, do not edit it by hand.",
        "",
        "## Totals",
        "",
        f"- {modelled} of {n} clauses modelled ({with_gap} of them with data NOT "
        "FOUND for at least one rule: the rule is wired, its input does not exist "
        f"yet); {len(rows) - modelled - no_rule} not "
        f"modelled with rules; {no_rule} with no rule proposed (human check)."
        + unlisted,
        f"- Clauses: {n} (source: "
        + (
            "the split of the statute texts)."
            if ledger.statutes
            else "the split step of the compile log)."
            if not ledger.fallback
            else "the clause total of the review sheet)."
        ),
        f"- Rules: {sum(st.values())} rules ({kind_text}) in {ledger.rules_name}; "
        f"{st['pending']} pending, {st['approved']} approved, {st['edited']} edited, "
        f"{ledger.verifier} rejected by the verifier, {reviewer} rejected by the "
        f"reviewer (source: rule statuses in {ledger.rules_name}; a rejection is the "
        "verifier's when the compile rejected the rule, else the reviewer's).",
        f"- Proposals left out of the draft by the verifier (no quote): "
        f"{ledger.dropped} (source: the compile log rejections).",
        f"- Source: {ledger.source}.",
        "- Input sha256: " + ", ".join(ledger.input_sha256) + ".",
        f"- Rules file content hash: {ledger.rules_sha256}.",
        (
            f"- Regenerate: from the repo root, `uv run b2p clause-ledger "
            f"{ledger.rules_name} --statutes {' '.join(ledger.statutes)} "
            "--subsection 7 --force` (no compile, zero model calls)."
            if ledger.statutes
            else f"- Regenerate: `uv run b2p clause-ledger {ledger.rules_name} --log "
            "<compile log> --force`, with the log of a replay (`b2p compile ... "
            "--provider fake --recordings ...`, zero live calls)."
        ),
        "",
        "## Clauses",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
    ]
    lines += ["| " + " | ".join(_cell(r[c]) for c in COLUMNS) + " |" for r in rows]
    return _ascii("\n".join(lines) + "\n")


class SplitRefused(ValueError):
    """A rules file cites a clause the split of the statute texts does not give."""


def split_ledger(
    rf: RulesFile,
    texts: Sequence[tuple[str, str, str]],
    *,
    rules_name: str,
    subsection: str | None,
) -> Ledger:
    """The ledger of a hand-written rules file from the split of statute texts alone
    (V27, lead GO 2026-11-22): texts are (shown name, section, text); no compile and
    no model call, so the log has provider none and no rejections. A rule citing a
    clause the split lacks raises SplitRefused naming the clause."""
    import hashlib

    from b2p.compiler.assemble import CompileLog
    from b2p.compiler.split import split_statute

    clauses: list[Clause] = []
    shas: list[str] = []
    for _, section, text in texts:
        clauses += split_statute(text, section, subsection=subsection)
        shas.append(hashlib.sha256(text.encode("utf-8")).hexdigest())
    known = {c.id for c in clauses}
    missing = sorted({r.citation.clause for r in rf.rules} - known)
    if missing:
        raise SplitRefused(
            "cited but not in the split of the statute texts: " + ", ".join(missing)
        )
    # No verifier ran: a rejected rule of a hand-written file is the reviewer's.
    logged = [
        c.model_copy(update={"rejected": {}}) for c in logged_clauses(clauses, rf, [])
    ]
    log = CompileLog(
        status="ok",
        provider="none",
        model="none",
        input_sha256=shas,
        clauses=[c.model_dump() for c in logged],
    )
    ledger = build_ledger(log, rf, rules_name=rules_name)
    named = "; ".join(
        f"{name} sha256 {sha}" for (name, _, _), sha in zip(texts, shas, strict=True)
    )
    source = (
        f"split of the committed statute texts ({named}), no compile, zero model "
        f"calls, joined to {rules_name} statuses by rule id"
    )
    return replace(
        ledger,
        source=_ascii(source),
        statutes=tuple(name for name, _, _ in texts),
    )


def ledger_paths(draft: Path) -> tuple[Path, Path]:
    """<draft stem>-clause-ledger.csv and .md in the draft's folder."""
    base = draft.with_name(f"{draft.stem}-clause-ledger")
    return base.with_name(base.name + ".csv"), base.with_name(base.name + ".md")
