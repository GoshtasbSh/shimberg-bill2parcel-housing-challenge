"""Score one pieces-mode draft against an answer key: model rules found exactly, side
conditions found, and model rules written wrong (each marked flagged when the compile
log lists it as disputed by the AI readers, or when it sits in a conflict the review
screen shows: rules giving one fact different values, never approved by default). A
"review" hold (every engine-field rule since pieces-v7) is counted apart, not flagged.

Only key rules in paragraphs the bill prints count. A model rule (a registry field)
matches by field, paragraph and value, or by its reference table. A side condition
(any other key rule) matches by value in the same paragraph: the same number, date or
words in a kept rule's value or quote, or for a text value an overlapping quote; a
true/false one by every word of its name (wekiva, farms, airport) in a rule of that
paragraph. The lead wrote it on 2026-11-24 to measure side conditions.

Usage: uv run python -I tools/extraction_score.py BILL DRAFT LOG KEY
KEY is a hand-checked rules file or a gold file (tests/fixtures/compiler/gold).
"""

import json
import sys
from pathlib import Path
from typing import Any

from b2p.compiler import pieces
from b2p.compiler.answer import rule_conflicts
from b2p.fields import REGISTRY
from b2p.rules import load_rules, read_yaml


def unit(clause: str) -> str:
    return clause.split(", ", 1)[1] if ", " in clause else clause


def related(a: str, b: str) -> bool:
    """One paragraph is the other or holds it: "125.01055(7)(a)" holds
    "125.01055(7)(a)1.", but "Section 3" never holds "Section 36" (audit
    2026-11-24: a plain prefix test matched them)."""
    short, long = sorted((a, b), key=len)
    if not long.startswith(short):
        return False
    return len(long) == len(short) or short[-1] in ").," or long[len(short)] == "("


def same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 0.01 * max(abs(a), abs(b), 1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def key_rules(path: Path) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = read_yaml(path)["rules"]  # type: ignore[assignment]
    if rules and "citation" in rules[0]:
        return [
            {
                "clause": r["citation"]["clause"],
                "field": r["field"],
                "value": None if r.get("op") == "reference" else r.get("value"),
                "table": r.get("reference") or r.get("lookup_table"),
                "evidence_quote": r.get("evidence_quote")
                or r["citation"].get("quote", ""),
            }
            for r in rules
        ]
    return [{**r, "table": r.get("lookup_table")} for r in rules]


def model_match(d: dict[str, Any], k: dict[str, Any]) -> bool:
    clause = unit(str(d["citation"]["clause"]))
    if d["field"] != k["field"] or not related(clause, str(k["clause"])):
        return False
    if k["value"] is None:
        return bool(k["table"]) and d.get("reference") == k["table"]
    return same(d.get("value"), k["value"])


GENERIC = {
    "exempt",
    "not",
    "use",
    "area",
    "areas",
    "min",
    "max",
    "the",
    "and",
    "of",
    "to",
    "in",
    "by",
    "right",
    "eligible",
    "counts",
    "zoning",
    "land",
    "share",
}


def words(k: dict[str, Any]) -> set[str]:
    return {w for w in str(k["field"]).split("_") if len(w) > 2 and w not in GENERIC}


def text_of(d: dict[str, Any]) -> str:
    return f"{d['field']} {d.get('value')} {d.get('evidence_quote', '')}".lower()


def overlap(qa: str, qb: str) -> bool:
    """Two quotes cover the same words: one holds the other, or at least half their
    words are shared (Jaccard). The same rule as tools/gold_agree.py."""
    qa, qb = qa.lower(), qb.lower()
    if qa and qb and (qa in qb or qb in qa):
        return True
    wa, wb = set(qa.split()), set(qb.split())
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.5


def side_match(near: list[dict[str, Any]], k: dict[str, Any]) -> bool:
    v = k["value"]
    if isinstance(v, bool):
        # Strict: every word of the condition's own name (wekiva, farms, airport) must
        # be in a rule of that paragraph (its field, value or quote).
        need = words(k)
        return any(all(w in text_of(d) for w in need) for d in near)
    text = str(v).lower()
    quote = str(k.get("evidence_quote") or "")
    wordy = v is None or (isinstance(v, str) and not v[:1].isdigit())
    return any(
        same(d.get("value"), v)
        or text in str(d.get("value")).lower()
        or (str(v) in str(d.get("evidence_quote", "")) and d["kind"] != "scope")
        # A text or null value is worded differently by each reader: the quote decides.
        or (wordy and overlap(quote, str(d.get("evidence_quote", ""))))
        for d in near
    )


def main(bill: str, draft: str, log: str, key: str) -> dict[str, int]:
    data = Path(bill).read_bytes()
    lines = (
        pieces.pdf_marked_lines(data)
        if data.startswith(b"%PDF-")
        else pieces.html_marked_lines(data.decode())
    )
    printed = [unit(p.id) for p in pieces.build_pieces(lines, source="x").pieces]
    kept = [
        r
        for r in read_yaml(Path(draft))["rules"]  # type: ignore[attr-defined]
        if r["status"] != "rejected"
    ]
    disputed = set(json.loads(Path(log).read_text("utf-8")).get("disputed", []))
    conflicted, review_held = conflict_sets(load_rules(Path(draft)).rules)
    keyed = [
        k
        for k in key_rules(Path(key))
        if any(related(u, str(k["clause"])) and "(" in u for u in printed)
    ]
    model = [k for k in keyed if k["field"] in REGISTRY]
    side = [k for k in keyed if k["field"] not in REGISTRY]
    found = 0
    for k in model:
        if any(model_match(d, k) for d in kept):
            found += 1
        else:
            print(
                f"model rule missed: {k['clause']} {k['field']} {k['value']}"
                f" {k.get('table')}"
            )
    side_found, side_bool, captured = 0, 0, 0
    for k in side:
        near = [
            d
            for d in kept
            if related(unit(str(d["citation"]["clause"])), str(k["clause"]))
        ]
        hit = side_match(near, k)
        side_found += hit
        # Looser count: an AI rule in that paragraph quotes the same words, so the
        # reviewer sees the fact, even if its name, unit or value differs.
        quote = str(k.get("evidence_quote") or "")
        captured += hit or any(
            overlap(quote, str(d.get("evidence_quote", ""))) for d in near
        )
        side_bool += isinstance(k["value"], bool)
        if not hit:
            print(f"side condition missed: {k['clause']} {k['field']} {k['value']}")
    clauses = {str(k["clause"]) for k in keyed}
    wrong = [
        d
        for d in kept
        if d["field"] in REGISTRY
        and any(related(unit(d["citation"]["clause"]), c) for c in clauses)
        and not any(model_match(d, k) for k in keyed)
    ]
    marks = [mark(d, disputed, conflicted) for d in wrong]
    by_readers = marks.count("flagged by readers")
    by_conflict = marks.count("flagged by conflict")
    by_number = marks.count("flagged: number not in quote")
    for d, m in zip(wrong, marks, strict=True):
        where = unit(d["citation"]["clause"])
        print(f"wrong ({m}): {where} {d['field']} {d.get('op')} {d.get('value')}")
    flagged = by_readers + by_conflict + by_number
    # J2 round 2: a review hold (every engine-field rule waits for a person) is not
    # a sign the rule is wrong, so it is counted apart and never as flagged.
    held_n = sum(1 for d in wrong if d["id"] in review_held)
    print(
        f"model rules: {found} of {len(model)} exact; wrong {len(wrong)} "
        f"({by_readers} flagged by readers, {by_conflict} by conflict, "
        f"{by_number} held for a number not in the quote, "
        f"{len(wrong) - flagged} silent; {held_n} of the wrong rules are also "
        "held for review)"
    )
    print(
        f"side conditions: {side_found} of {len(side)} found "
        f"({side_bool} are true/false, matched by every word of their name)"
    )
    print(f"all key rules: {found + side_found} of {len(keyed)}")
    print(
        "side conditions captured (same paragraph, overlapping quote): "
        f"{captured} of {len(side)}"
    )
    return {
        "captured": captured,
        "model": found,
        "model_n": len(model),
        "side": side_found,
        "side_n": len(side),
        "wrong": len(wrong),
        "flagged": flagged,
        "held_for_review": held_n,
    }


def conflict_sets(rules: Any) -> tuple[set[str], set[str]]:
    """The rule ids in a conflict of values or readers (a sign of a wrong rule), and
    the ids held only for review (J2 round 2, 2026-11-30: every engine-field rule
    gets one, so it is no conflict flag)."""
    conflicted: set[str] = set()
    held: set[str] = set()
    for c in rule_conflicts(rules):
        (held if c.kind == "review" else conflicted).update(c.rule_ids)
    return conflicted, held


def mark(d: dict[str, Any], disputed: set[str], conflicted: set[str]) -> str:
    """How the person learns a wrong model rule is wrong: the readers disputed it, it
    is in a conflict, or its number is not in its quote (it stays pending and blocks
    the commit, api review.number_unquoted); else it is silent."""
    note = str(d.get("note") or "")
    if d["id"] in disputed:
        return "flagged by readers"
    if d["id"] in conflicted:
        return "flagged by conflict"
    if "value_not_in_quote" in note and "converted by code" not in note:
        return "flagged: number not in quote"
    return "silent"


def lower_bound(found: int, n: int) -> float:
    """One-sided 95% lower bound on recall (Clopper and Pearson 1934): the lowest
    rate that still gives a 5% chance of finding this many or more of n."""
    if n == 0:
        return 0.0
    from scipy.stats import beta  # type: ignore[import-untyped]

    return float(beta.ppf(0.05, found, n - found + 1)) if found else 0.0


if __name__ == "__main__":
    main(*sys.argv[1:5])
