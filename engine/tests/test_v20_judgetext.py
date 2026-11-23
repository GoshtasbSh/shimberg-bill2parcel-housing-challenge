"""These tests pin the judge-facing text the code can check (lead audit, 2026-11-22):
the README's quoted make commands equal the Makefile, the API bind and --out wording
match the code, and the glossary and app page sentences do not claim more than the
code does (major transit modes, the not-passed pattern, the method-variant check, the
methods registry guard, what reproduce-sample downloads). Session V20-judgetext made
them.
"""

from __future__ import annotations

import re
from pathlib import Path

from b2p import transit_classes, vocab

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
DEPLOY = (ROOT / "docs/DEPLOY.md").read_text(encoding="utf-8")
MAKE = (ROOT / "Makefile").read_text(encoding="utf-8")


def _gloss(group: str, entry: str) -> str:
    v = vocab.load()
    return next(e.gloss for e in v.groups[group].entries if e.id == entry)


def test_the_readme_fetch_sample_row_quotes_the_makefile_recipe() -> None:
    recipe = re.search(r"^fetch-sample:\n\tuv run (b2p data fetch[^\n]*)", MAKE, re.M)
    assert recipe is not None
    row = next(
        x for x in README.splitlines() if x.startswith("| `make fetch-sample` |")
    )
    assert f"`{recipe.group(1)}`" in row


def test_the_direct_parcels_fetch_names_the_variable_it_needs() -> None:
    # layers/parcels-fgio/fetch.py refuses an empty B2P_FGIO_GDB; only make sets it
    line = next(x for x in README.splitlines() if "data fetch parcels-fgio" in x)
    assert "B2P_FGIO_GDB" in line


def test_the_api_bind_and_the_out_folder_are_stated_as_the_code_does() -> None:
    assert "bound to 127.0.0.1 only" not in README
    assert "must be an absolute path" not in DEPLOY


def test_the_glossary_claims_no_more_than_the_code() -> None:
    rail = _gloss("badge", "rail_only")
    # BRT stations are not counted (NTAD codes them as Bus, D-1.37)
    assert "bus rapid transit stations count" not in rail
    assert "bus rapid transit and bus stop frequency could not be checked" in rail
    for mode in ("rail", "light rail", "subway"):
        assert mode in rail
    assert {"rail", "subway, metro"} <= transit_classes.HUB_MODES
    assert "has not run" not in _gloss("map", "not_passed")
    assert "is checked against past permits" not in _gloss(
        "stamp", "method_variant_not_backtested"
    )


def test_the_app_pages_claim_no_more_than_the_code() -> None:
    how = (ROOT / "app/src/content/how-it-works.ts").read_text(encoding="utf-8")
    repro = (ROOT / "app/src/content/reproduce.ts").read_text(encoding="utf-8")
    assert "No retired formula can be registered" not in how
    assert "downloads nothing" not in repro
    # the same overclaim in the README command table (lead, 2026-11-22): it downloads
    # no data, but uv may sync packages
    assert "downloads nothing" not in README
