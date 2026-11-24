"""Score one pieces-mode draft against an answer key: model rules found exactly, side
conditions found, and model rules written wrong (each marked flagged when the compile
log lists it as disputed by the AI readers).

Only key rules in paragraphs the bill prints count. A model rule (a registry field)
matches by field, paragraph and value, or by its reference table. A side condition
(any other key rule) matches by value in the same paragraph: the same number, date or
words in a kept rule's value or quote; a true/false one by every word of its name
(wekiva, farms, airport) in a rule of that paragraph. The lead wrote it on 2026-11-24 to
measure side conditions; the numbers are for bills seen while building, not held out.

Usage: uv run python -I tools/extraction_score.py BILL DRAFT LOG KEY
KEY is a hand-checked rules file or a gold file (tests/fixtures/compiler/gold).
"""

import json
import sys
from pathlib import Path
from typing import Any

import yaml
from b2p.compiler import pieces
from b2p.fields import REGISTRY


def unit(clause: str) -> str:
    return clause.split(", ", 1)[1] if ", " in clause else clause


def related(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)


def same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 0.01 * max(abs(a), abs(b), 1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def key_rules(path: Path) -> list[dict[str, Any]]:
    rules = yaml.safe_load(path.read_text("utf-8"))["rules"]
    if rules and "citation" in rules[0]:
        return [
            {
                "clause": r["citation"]["clause"],
                "field": r["field"],
                "value": None if r.get("op") == "reference" else r.get("value"),
                "table": r.get("reference") or r.get("lookup_table"),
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


def side_match(near: list[dict[str, Any]], k: dict[str, Any]) -> bool:
    v = k["value"]
    if isinstance(v, bool):
        # Strict: every word of the condition's own name (wekiva, farms, airport) must
        # be in a rule of that paragraph (its field, value or quote).
        need = words(k)
        return any(all(w in text_of(d) for w in need) for d in near)
    text = str(v).lower()
    return any(
        same(d.get("value"), v)
        or text in str(d.get("value")).lower()
        or (str(v) in str(d.get("evidence_quote", "")) and d["kind"] != "scope")
        for d in near
    )


def main(bill: str, draft: str, log: str, key: str) -> None:
    data = Path(bill).read_bytes()
    lines = (
        pieces.pdf_marked_lines(data)
        if data.startswith(b"%PDF-")
        else pieces.html_marked_lines(data.decode())
    )
    printed = [unit(p.id) for p in pieces.build_pieces(lines, source="x").pieces]
    kept = [
        r
        for r in yaml.safe_load(Path(draft).read_text("utf-8"))["rules"]
        if r["status"] != "rejected"
    ]
    disputed = set(json.loads(Path(log).read_text("utf-8")).get("disputed", []))
    keyed = [
        k
        for k in key_rules(Path(key))
        if any(related(u, str(k["clause"])) and "(" in u for u in printed)
    ]
    model = [k for k in keyed if k["field"] in REGISTRY]
    side = [k for k in keyed if k["field"] not in REGISTRY]
    found = sum(1 for k in model if any(model_match(d, k) for d in kept))
    side_found, side_bool = 0, 0
    for k in side:
        near = [
            d
            for d in kept
            if related(unit(str(d["citation"]["clause"])), str(k["clause"]))
        ]
        hit = side_match(near, k)
        side_found += hit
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
    for d in wrong:
        mark = "flagged" if d["id"] in disputed else "silent"
        where = unit(d["citation"]["clause"])
        print(f"wrong ({mark}): {where} {d['field']} {d.get('op')} {d.get('value')}")
    flagged = sum(1 for d in wrong if d["id"] in disputed)
    print(
        f"model rules: {found} of {len(model)} exact; wrong {len(wrong)} "
        f"({flagged} flagged by readers, {len(wrong) - flagged} not)"
    )
    print(
        f"side conditions: {side_found} of {len(side)} found "
        f"({side_bool} are true/false, matched by every word of their name)"
    )
    print(f"all key rules: {found + side_found} of {len(keyed)}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
