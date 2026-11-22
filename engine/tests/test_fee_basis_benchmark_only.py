# This test enforces the team lead ruling of 2026-11-08 (V13 report item 4): the rule
# field fee_per_unit_usd is the handbook benchmark 5 basis only, so no real bill's rules
# set it. Session V13 made it.
from pathlib import Path

from b2p.rules import read_yaml

REPO = Path(__file__).resolve().parents[2]
FIELD = "fee_per_unit_usd"
# The benchmark 5 rules file and the synthetic bill that restates it (handbook basis).
ALLOWED = {
    REPO / "rules" / "fees-benchmark.yaml",
    REPO / "engine/tests/fixtures/compiler/gold/synthetic-fees.gold.yaml",
}


def _fields(doc: object) -> list[str]:
    if isinstance(doc, dict):
        own = [str(doc["field"])] if "field" in doc else []
        return own + [f for v in doc.values() for f in _fields(v)]
    if isinstance(doc, list):
        return [f for v in doc for f in _fields(v)]
    return []


def test_only_benchmark_5_sets_the_flat_fee_basis() -> None:
    files = sorted(REPO.joinpath("rules").glob("*.yaml"))
    files += sorted(REPO.joinpath("engine/tests/fixtures/compiler/gold").glob("*.yaml"))
    assert files, "no rules files found"
    setters = {p for p in files if FIELD in _fields(read_yaml(p))}
    extra = setters - ALLOWED
    assert extra == set(), f"{FIELD} set outside benchmark 5: {extra}"
    assert REPO / "rules" / "fees-benchmark.yaml" in setters
