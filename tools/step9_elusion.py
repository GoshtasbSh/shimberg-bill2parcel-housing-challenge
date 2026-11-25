"""Step 9 of the extraction proof plan, part 1: audit the pieces the AI gave no rule.

Each bill here has a blind answer key in which two labelers read every piece, so every
"no rule" piece was checked by a reader who never saw the AI's answers (a census, not a
sample). A piece is eluded when the key holds a rule on that exact piece (a rule on a
child piece is the child's) and the AI kept no rule there. The miss rate gets the
exact one-sided 95% upper bound (Clopper and Pearson). The word net is the engine's
(b2p.compiler.ledger.word_net: "shall", "must", "may not", "except", percent, feet,
stories, acres, dollars, days, in the piece or its lead-in). The lead wrote it on
2026-11-24.

Usage: uv run python -I tools/step9_elusion.py RUNS BILLS GOLD STEM [STEM ...]
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from b2p.compiler import pieces as cut
from b2p.compiler.ledger import word_net
from b2p.rules import read_yaml
from scipy.stats import beta  # type: ignore[import-untyped]


@dataclass(frozen=True)
class Piece:
    id: str
    text: str
    lead_in: str = ""


@dataclass
class Elusion:
    pieces: int = 0
    no_rule: int = 0
    no_rule_risky: int = 0
    eluded_pieces: list[str] = field(default_factory=list)
    eluded_rules: int = 0
    eluded_risky: int = 0
    eluded: list[dict[str, Any]] = field(default_factory=list)


def upper_bound(x: int, n: int) -> float:
    """Exact one-sided 95% upper bound on a rate seen x times in n."""
    if n == 0:
        return 1.0
    if x >= n:
        return 1.0
    return float(beta.ppf(0.95, x + 1, n - x))


def risky(text: str, lead_in: str = "") -> bool:
    """The engine's word net (b2p.compiler.ledger.word_net), lead-in included."""
    return word_net(text, lead_in)


def unit(piece_id: str) -> str:
    return piece_id.split(", ", 1)[1] if ", " in piece_id else piece_id


def elusion(
    pieces: list[Piece], ai: dict[str, int], key: list[dict[str, Any]]
) -> Elusion:
    """Count the key rules on pieces where the AI kept no rule. ai maps a piece id to
    the number of AI rules on it that are not rejected."""
    out = Elusion(pieces=len(pieces))
    by_unit: dict[str, list[dict[str, Any]]] = {}
    for k in key:
        by_unit.setdefault(str(k["clause"]), []).append(k)
    for p in pieces:
        if ai.get(p.id, 0) > 0:
            continue
        hot = risky(p.text, p.lead_in)
        out.no_rule += 1
        out.no_rule_risky += hot
        found = by_unit.get(unit(p.id), [])
        if found:
            out.eluded_pieces.append(p.id)
            out.eluded_rules += len(found)
            out.eluded_risky += hot
            out.eluded += [{**k, "piece": p.id, "word_net": hot} for k in found]
    return out


def bill(runs: str, bills: str, gold: str, stem: str) -> Elusion:
    data = next(Path(bills).glob(f"{stem}.*")).read_bytes()
    lines = (
        cut.pdf_marked_lines(data)
        if data.startswith(b"%PDF-")
        else cut.html_marked_lines(data.decode())
    )
    ledger = cut.build_pieces(lines, source="x")
    ai: dict[str, int] = {}
    for r in read_yaml(Path(f"{runs}/{stem}.yaml"))["rules"]:  # type: ignore[attr-defined]
        if r["status"] != "rejected":
            ai[r["citation"]["clause"]] = ai.get(r["citation"]["clause"], 0) + 1
    key: list[dict[str, Any]] = read_yaml(Path(f"{gold}/{stem}.gold.yaml"))["rules"]  # type: ignore[assignment]
    return elusion(
        [Piece(p.id, p.after, p.parent_context) for p in ledger.pieces], ai, key
    )


def main(runs: str, bills: str, gold: str, *stems: str) -> None:
    total = Elusion()
    for s in stems:
        e = bill(runs, bills, gold, s)
        print(
            f"== {s}: {e.pieces} pieces, {e.no_rule} with no AI rule "
            f"({e.no_rule_risky} in the word net); {len(e.eluded_pieces)} hold a key "
            f"rule ({e.eluded_rules} rules, {e.eluded_risky} pieces in the word net)"
        )
        for k in e.eluded:
            net = "net" if k["word_net"] else "no net"
            quote = " ".join(str(k.get("evidence_quote", "")).split())[:110]
            what = f"{k['piece']} {k['field']} = {k.get('value')}"
            print(f"  eluded ({net}): {what} | {quote}")
        total.pieces += e.pieces
        total.no_rule += e.no_rule
        total.no_rule_risky += e.no_rule_risky
        total.eluded_pieces += e.eluded_pieces
        total.eluded_rules += e.eluded_rules
        total.eluded_risky += e.eluded_risky
    x, n = len(total.eluded_pieces), total.no_rule
    xr, nr = total.eluded_risky, total.no_rule_risky
    print("== pooled")
    print(f"pieces {total.pieces}; no AI rule {n}; eluded pieces {x}")
    print(f"eluded key rules {total.eluded_rules}")
    bound = upper_bound(x, n)
    print(f"miss rate on no-rule pieces: {x}/{n}; at most {bound:.1%} (95% one-sided)")
    print(f"in the word net: {xr}/{nr}; at most {upper_bound(xr, nr):.1%}")
    print(
        f"outside the word net: {x - xr}/{n - nr}; "
        f"at most {upper_bound(x - xr, n - nr):.1%}"
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
