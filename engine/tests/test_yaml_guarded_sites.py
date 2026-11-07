# These tests check that every YAML read in production code goes through the one
# guarded loader in b2p.rules (read_yaml for files, parse_yaml for text): an alias
# bomb, text over 1 MB and a top level that is not a mapping are refused at the
# zoning-proxy lookup and at the compiler's draft check alike. Session V05b made them.
from pathlib import Path

import pytest
from b2p import rules
from b2p.compiler import assemble
from b2p.rules import YamlError, parse_yaml
from synth_script import load_script

ROOT = Path(__file__).resolve().parents[2]
BOMB = "a: &a [x, x]\nb: &b [*a, *a]\nc: [*b, *b]\n"
BIG = "k: " + "x" * (rules.MAX_YAML_BYTES + 1) + "\n"
LIST = "- 1\n- 2\n"
LOADS = ("yaml.safe_load", "yaml.load(", "yaml.load_all", "yaml.full_load")
HOSTILE = [(BOMB, "anchors and aliases"), (BIG, "over 1 MB"), (LIST, "mapping")]


@pytest.mark.parametrize(("text", "said"), HOSTILE)
def test_parse_yaml_refuses_hostile_text(text: str, said: str) -> None:
    with pytest.raises(YamlError, match=said):
        parse_yaml(text, "draft.yaml")


def test_parse_yaml_counts_bytes_not_characters() -> None:
    wide = "k: " + "é" * (rules.MAX_YAML_BYTES // 2 + 1) + "\n"
    assert len(wide) < rules.MAX_YAML_BYTES
    with pytest.raises(YamlError, match="over 1 MB"):
        parse_yaml(wide, "draft.yaml")


def test_parse_yaml_matches_read_yaml(tmp_path: Path) -> None:
    text = "id: x\nlist: [1, 2]\nmap: {a: b}\n"
    path = tmp_path / "x.yaml"
    path.write_text(text, encoding="utf-8")
    assert parse_yaml(text, "x.yaml") == rules.read_yaml(path)
    with pytest.raises(YamlError, match="duplicate"):
        parse_yaml("a: 1\na: 2\n", "x.yaml")


@pytest.mark.parametrize(("text", "said"), HOSTILE)
def test_the_zoning_proxy_lookup_refuses_hostile_yaml(
    tmp_path: Path, text: str, said: str
) -> None:
    zp = load_script("zoning-proxy")
    bad = tmp_path / "lookup.yaml"
    bad.write_text(text, encoding="utf-8")
    with pytest.raises(YamlError, match=said):
        zp.load_lookup(bad)


@pytest.mark.parametrize(("text", "said"), HOSTILE)
def test_the_compiler_draft_check_refuses_hostile_yaml(text: str, said: str) -> None:
    with pytest.raises(YamlError, match=said):
        assemble.validate_draft_text(text)


def test_no_production_file_loads_yaml_outside_b2p_rules() -> None:
    roots = ("engine/b2p", "api/b2p_api", "layers", "tools", "bench")
    found = []
    for root in roots:
        for path in sorted((ROOT / root).rglob("*.py")):
            rel = path.relative_to(ROOT)
            if "tests" in rel.parts or rel.as_posix() == "engine/b2p/rules.py":
                continue
            text = path.read_text(encoding="utf-8")
            for bad in LOADS:
                if bad in text:
                    found.append(f"{rel}: {bad}")
    assert found == []
