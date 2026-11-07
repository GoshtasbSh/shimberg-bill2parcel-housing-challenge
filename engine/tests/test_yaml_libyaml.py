# These tests check that YAML reads and draft writes use the libyaml (C) path and stay
# equal to the pure-Python path, with the same anchor, alias, depth and duplicate-key
# refusals. The Session 07 recheck (PERF-2) made them.
from pathlib import Path

import pytest
import yaml
from b2p import rules
from b2p.compiler import assemble
from b2p.rules import MAX_YAML_DEPTH, RulesFile, YamlError, read_yaml

REPO = Path(__file__).resolve().parents[2]
YAML_FILES = sorted(
    [
        *REPO.glob("rules/*.yaml"),
        *(REPO / "engine" / "tests" / "fixtures").rglob("*.yaml"),
    ]
)
LIBYAML = pytest.mark.skipif(not yaml.__with_libyaml__, reason="libyaml is not built")


def python_load(text: str) -> object:
    return yaml.load(text, Loader=rules._PyNoAliasLoader)  # noqa: S506 (SafeLoader subclass)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "f.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@LIBYAML
def test_read_yaml_uses_the_libyaml_loader() -> None:
    assert issubclass(rules._NoAliasLoader, yaml.CSafeLoader)


@LIBYAML
def test_draft_dump_does_not_use_the_pure_python_dumper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rf = RulesFile.model_validate(read_yaml(REPO / "rules" / "livelocal.yaml"))
    expected = yaml.safe_dump(
        rf.model_dump(mode="json"), sort_keys=False, allow_unicode=True
    )

    def refuse(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("pure-Python safe_dump on the draft hot path")

    monkeypatch.setattr(yaml, "safe_dump", refuse)
    assert assemble.serialize_draft(rf) == expected


@pytest.mark.parametrize("path", YAML_FILES, ids=lambda p: p.name)
def test_read_yaml_equals_the_pure_python_loader(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    try:
        expected = python_load(text)
    except yaml.YAMLError:
        with pytest.raises(YamlError):
            read_yaml(path)
        return
    if isinstance(expected, dict):
        assert read_yaml(path) == expected


@pytest.mark.parametrize(
    "text",
    [
        "a: &x 1\n",
        "a: &x [1]\n",
        "a: &x {b: 1}\n",
        "a: &x 1\nb: *x\n",
        "- &x a\n",
    ],
)
def test_any_anchor_or_alias_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(YamlError, match="anchors and aliases"):
        read_yaml(write(tmp_path, text))


def nested(levels: int) -> str:
    return "a: " + "[" * levels + "1" + "]" * levels + "\n"


@pytest.mark.parametrize(
    "levels", [MAX_YAML_DEPTH - 3, MAX_YAML_DEPTH - 2, MAX_YAML_DEPTH - 1]
)
def test_depth_limit_matches_the_pure_python_loader(
    tmp_path: Path, levels: int
) -> None:
    text = nested(levels)
    try:
        expected: object = python_load(text)
    except YamlError:
        with pytest.raises(YamlError, match="nested too deeply"):
            read_yaml(write(tmp_path, text))
        return
    assert read_yaml(write(tmp_path, text)) == expected


def test_depth_limit_refuses_block_nesting(tmp_path: Path) -> None:
    text = (
        "".join("  " * i + f"k{i}:\n" for i in range(MAX_YAML_DEPTH + 5))
        + "  " * (MAX_YAML_DEPTH + 5)
        + "v\n"
    )
    with pytest.raises(YamlError, match="nested too deeply"):
        python_load(text)
    with pytest.raises(YamlError, match="nested too deeply"):
        read_yaml(write(tmp_path, text))


def test_second_document_is_refused_as_invalid(tmp_path: Path) -> None:
    with pytest.raises(YamlError, match="not valid YAML"):
        read_yaml(write(tmp_path, "a: 1\n---\nb: &x 2\n"))


def test_syntax_error_is_refused_as_invalid(tmp_path: Path) -> None:
    with pytest.raises(YamlError, match="not valid YAML"):
        read_yaml(write(tmp_path, "a: [1, 2\n"))


def test_duplicate_nested_key_is_still_refused(tmp_path: Path) -> None:
    with pytest.raises(YamlError, match="duplicate key 'b'"):
        read_yaml(write(tmp_path, "a:\n  b: 1\n  b: 2\n"))


@LIBYAML
@pytest.mark.parametrize("text", ["a\x85b", "\x85", "sign \U0001f600 here", "   "])
def test_draft_dump_round_trips_unusual_characters(text: str) -> None:
    rf = RulesFile.model_validate(read_yaml(REPO / "rules" / "livelocal.yaml"))
    data = rf.model_dump(mode="json")
    data["title"] = text
    dumped = yaml.dump(
        data, Dumper=assemble._DUMPER, sort_keys=False, allow_unicode=True
    )
    # V05b: the draft is re-read through the guarded loader (rules.parse_yaml).
    assert assemble.validate_draft_text(dumped).title == text
