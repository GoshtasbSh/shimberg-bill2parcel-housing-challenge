"""Compare two blind answer keys for one bill (step 8 of the extraction proof plan) and
write what they agree on and what an adjudicator must settle.

Two rules agree when they name the same paragraph and the same value: a model field or
condition field must also have the same name (and the same table for a reference op); a
name a labeler invented matches any invented name in that paragraph with the same
number, or for a text, date or true/false value with an overlapping evidence quote,
since two people name and word a side rule differently. Agreement is reported as
positive specific agreement, 2 x agreed / (rules in A + rules in B), the usual
measure for extraction where no true negatives exist. The lead wrote it on 2026-11-24.

Usage: uv run python -I tools/gold_agree.py A.yaml B.yaml OUT_DIR
"""

import sys
from pathlib import Path
from typing import Any

import yaml
from b2p.compiler import questions
from b2p.fields import REGISTRY
from b2p.rules import read_yaml


def same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 0.01 * max(abs(a), abs(b), 1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def known_names() -> set[str]:
    book = questions.load()
    return set(REGISTRY) | {c.name for q in book.questions for c in q.conditions}


def rules_of(path: Path) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = read_yaml(path).get("rules") or []  # type: ignore[assignment]
    return rules


def overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The two evidence quotes cover the same words: one holds the other, or at least
    half their words are shared (Jaccard)."""
    qa = str(a.get("evidence_quote", "")).lower()
    qb = str(b.get("evidence_quote", "")).lower()
    if qa and qb and (qa in qb or qb in qa):
        return True
    wa, wb = set(qa.split()), set(qb.split())
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.5


def agree(a: dict[str, Any], b: dict[str, Any], known: set[str]) -> bool:
    if str(a["clause"]) != str(b["clause"]):
        return False
    fa, fb = a.get("field"), b.get("field")
    if (fa in known or fb in known) and fa != fb:
        return False
    va, vb = a.get("value"), b.get("value")
    refs = ("reference", "scale_of_reference")
    if (a.get("op") in refs or b.get("op") in refs) and a.get("lookup_table") != b.get(
        "lookup_table"
    ):
        return False
    if isinstance(va, bool) or isinstance(vb, bool):
        return va == vb and (fa == fb or overlap(a, b))
    if isinstance(va, int | float) and isinstance(vb, int | float):
        return same(va, vb)
    # Text or null values: two people word them differently, so the quote decides.
    return (va is not None and vb is not None and same(va, vb)) or overlap(a, b)


def main(path_a: str, path_b: str, out_dir: str) -> None:
    known = known_names()
    rules_a, rules_b = rules_of(Path(path_a)), rules_of(Path(path_b))
    left = list(range(len(rules_b)))
    agreed: list[dict[str, Any]] = []
    only_a: list[dict[str, Any]] = []
    for ra in rules_a:
        hit = next((i for i in left if agree(ra, rules_b[i], known)), None)
        if hit is None:
            only_a.append(ra)
        else:
            left.remove(hit)
            agreed.append(ra)
    only_b = [rules_b[i] for i in left]
    total = len(rules_a) + len(rules_b)
    psa = 2 * len(agreed) / total if total else 1.0
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(path_a).name.replace(".gold.yaml", "")
    (out / f"{stem}.agreed.yaml").write_text(
        yaml.safe_dump({"rules": agreed}, sort_keys=False, allow_unicode=True), "utf-8"
    )
    (out / f"{stem}.disputes.yaml").write_text(
        yaml.safe_dump(
            {"only_a": only_a, "only_b": only_b}, sort_keys=False, allow_unicode=True
        ),
        "utf-8",
    )
    print(
        f"{stem}: A {len(rules_a)}, B {len(rules_b)}, agreed {len(agreed)}, "
        f"A only {len(only_a)}, B only {len(only_b)}, positive agreement {psa:.3f}"
    )


if __name__ == "__main__":
    main(*sys.argv[1:4])
