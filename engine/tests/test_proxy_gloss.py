"""The proxy_zoning gloss quotes the measured single-family precision and recall of the
proxy zoning on Alachua, and those two numbers must equal the counts recorded in
evidence/proxy-accuracy-alachua.yaml. Session V21 made it (stale-number audit, lead
decision 2026-11-22: the unsourced "56-82%" may not ship)."""

from pathlib import Path

from b2p import vocab
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[2]


def _per_100(part: int, whole: int) -> int:
    return int(100 * part / whole + 0.5)  # round half up, never banker's rounding


def _gloss() -> str:
    v = vocab.load()
    for group in v.groups.values():
        for e in group.entries:
            if e.id == "proxy_zoning":
                return e.gloss
    raise AssertionError("proxy_zoning not in vocab.yaml")


def test_the_proxy_gloss_quotes_the_recorded_alachua_precision_and_recall() -> None:
    rec = read_yaml(ROOT / "evidence/proxy-accuracy-alachua.yaml")
    sf = rec["single_family"]
    p = _per_100(sf["both_single_family"], sf["proxy_single_family"])
    r = _per_100(sf["both_single_family"], sf["verified_single_family"])
    assert (p, r) == (56, 91)  # the 2026-11-22 measurement (run 7b5b4f43 data)
    g = _gloss()
    assert f"of parcels the model calls single-family, {p} in 100 are" in g
    assert f"it finds {r} in 100 of them" in g
    assert "Alachua" in g


def test_no_unsourced_range_is_left_in_the_vocabulary_or_its_renders() -> None:
    for f in ["engine/b2p/vocab.yaml", "app/src/api/vocab.ts", "docs/glossary.md"]:
        assert "56-82" not in (ROOT / f).read_text(), f
