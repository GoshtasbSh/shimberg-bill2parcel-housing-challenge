"""Tests of the one vocabulary (b2p.vocab, vocab.yaml): the Figure Literal types equal
their vocab.yaml groups, every string has a gloss, and the generated vocab.ts and
glossary equal their render. Session V09 made them."""

import json
from pathlib import Path
from typing import get_args

import pytest
from b2p import vocab

ROOT = Path(__file__).resolve().parents[2]


def test_every_typed_literal_equals_its_vocab_group() -> None:
    v = vocab.load()
    for group, literal in vocab.TYPED_GROUPS.items():
        ids = [e.id for e in v.groups[group].entries]
        assert list(get_args(literal)) == ids, group


def test_the_vocab_holds_the_d312_a11_a2_strings() -> None:
    labels = set(vocab.load().labels())
    for text in (
        "found",
        "none_levied",
        "estimate",
        "PROXY",
        "benchmark",
        "MAR point",
        "NOT FOUND",
        "not computed",
        "Baseline: backtest passed (6 origins)",
        "Baseline: backtest not passed (6 origins)",
        "Builder response from studies, not backtested",
        "parameter uncertainty only",
        "Tier 1 \u00b7 local rules",
        "Tier 2 \u00b7 partly local",
        "Tier 3 \u00b7 state proxy",
        "change in homes",
        "simulated futures",
        "confidence",
        "method",
        "method sensitivity, not a policy effect",
        "method variant: not backtested",
        "pre-registered default",
        "data sensitivity",
    ):
        assert text in labels, text


def test_confidence_gloss_says_it_is_not_measured_accuracy() -> None:
    gloss = {e.id: e.gloss for e in vocab.load().groups["terms"].entries}
    assert gloss["confidence"].startswith(
        "the model's own rating, not measured accuracy"
    )


@pytest.mark.parametrize(
    ("group", "entry"),
    [
        ("terms", "method"),
        ("terms", "method_sensitivity"),
        ("stamp", "method_variant_not_backtested"),
        ("terms", "pre_registered_default"),
    ],
)
def test_each_method_string_is_contrasted_with_data_sensitivity(
    group: str, entry: str
) -> None:
    gloss = {e.id: e.gloss for e in vocab.load().groups[group].entries}
    assert "data sensitivity" in gloss[entry]


def test_user_copy_terms_never_say_bare_draws() -> None:
    for g in vocab.load().groups.values():
        for e in g.entries:
            assert "draws" not in e.label.lower().split(), e.id


def test_the_vocab_file_has_no_em_dash() -> None:
    assert "\u2014" not in vocab.VOCAB_PATH.read_text(encoding="utf-8")


def test_a_duplicate_label_in_a_group_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "v.yaml"
    path.write_text(
        "version: 1\ngroups:\n  g:\n    note: n\n    entries:\n"
        "      - {id: a, label: same, gloss: x}\n"
        "      - {id: b, label: same, gloss: y}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unique"):
        vocab.load(path)


@pytest.mark.parametrize(
    ("rel", "render"),
    [
        ("app/src/api/vocab.ts", vocab.render_ts),
        ("app/src/api/emptyValue.ts", vocab.render_empty_ts),
        ("docs/glossary.md", vocab.render_glossary),
    ],
)
def test_generated_vocab_files_equal_their_render(rel: str, render: object) -> None:
    assert callable(render)
    committed = (ROOT / rel).read_text(encoding="utf-8")
    assert committed == render(vocab.load()), f"{rel} is stale; run make types"


def test_first_route_module_carries_the_skip_link_label() -> None:
    # Session V31-skip: the skip link renders on the first route, so its vocab label
    # ships in the small emptyValue.ts, not in VOCAB.
    v = vocab.load()
    label = next(e.label for e in v.groups["terms"].entries if e.id == "skip_to_main")
    line = f"export const SKIP_TO_MAIN = {json.dumps(label)};"
    assert line in vocab.render_empty_ts(v)
