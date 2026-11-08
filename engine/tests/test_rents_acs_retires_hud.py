# These tests check that V12 retired the HUD rents layer everywhere and that the new
# rents-acs licence text is classified and allow-listed (fail closed otherwise).
# Session V12 made them; they read the repo's own layers, engine and bench files.
import re
from pathlib import Path

from b2p.manifests import LayerIndex, classify_licence, load_layer, ships
from b2p.rules import read_yaml
from b2p.store import LAYER_VIEWS

REPO = Path(__file__).resolve().parents[2]
CODE = ("engine/b2p", "layers", "bench", "assumptions", "tools")
SUFFIXES = {".py", ".sql", ".yaml", ".yml"}


def test_the_rents_acs_licence_is_classified_permissive_and_ships() -> None:
    text = load_layer(REPO / "layers" / "rents-acs" / "manifest.yaml").license
    assert classify_licence(text) == "permissive"
    assert ships(classify_licence(text))


def test_the_rents_acs_licence_shows_the_census_not_endorsed_notice() -> None:
    text = load_layer(REPO / "layers" / "rents-acs" / "manifest.yaml").license
    assert "not endorsed or certified by the Census Bureau" in text


def test_a_changed_rents_acs_licence_text_drops_to_unclassified() -> None:
    text = load_layer(REPO / "layers" / "rents-acs" / "manifest.yaml").license
    assert classify_licence(text.replace("open data", "closed data")) == "unclassified"


def test_rents_hud_is_gone_from_the_index_the_views_and_the_layer_folders() -> None:
    index = LayerIndex.model_validate(read_yaml(REPO / "layers" / "index.yaml"))
    ids = [e.id for e in index.layers]
    assert "rents-acs" in ids and "rents-hud" not in ids
    assert "rents-hud" not in LAYER_VIEWS.values()
    assert not (REPO / "layers" / "rents-hud").exists()


def test_no_fmr_or_rents_hud_token_is_left_in_engine_layers_or_bench_code() -> None:
    bad = re.compile(r"fmr|rents-hud|rents_hud", re.IGNORECASE)
    hits = []
    for root in CODE:
        for path in sorted((REPO / root).rglob("*")):
            if path.suffix not in SUFFIXES or "__pycache__" in path.parts:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if bad.search(line):
                    hits.append(f"{path.relative_to(REPO)}:{n}")
    assert hits == []
