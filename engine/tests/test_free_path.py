"""Tests of the free path for a new bill with no UF account and no language model
(D-4.11, FP): a hand-written rules file is validated, refused while pending, approved
by a named reviewer and run on the synthetic sample with zero provider calls, and the
review gate is binding for compiled and hand files alike (G252, G257). Session V09
made them; every bill, quote and number here is synthetic (illustrative)."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import transport
from b2p.cli import main
from b2p.compiler import provider
from b2p.figure import answers_from_run
from b2p.rules import RulesFile, rules_hash, runnable_problems
from b2p.runs import run_simulation
from pydantic import ValidationError
from synth_store import build_sample, write_illustrative_assumptions

HERE = Path(__file__).parent
HAND = HERE / "fixtures" / "hand-written-bill.yaml"
MINIMAL = HERE / "fixtures" / "minimal-rules.yaml"
LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def with_rule(data: dict[str, Any], **changes: object) -> dict[str, Any]:
    out = json.loads(json.dumps(data))
    out["rules"][0].update(changes)
    return out


@pytest.fixture
def no_provider(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """No B2P_LLM_* variable, and any provider or network call raises and is counted."""
    for name in LLM_VARS:
        monkeypatch.delenv(name, raising=False)
    calls: list[str] = []

    def refuse(name: str) -> Any:
        def call(*args: object, **kwargs: object) -> Any:
            calls.append(name)
            raise AssertionError(f"the free path called {name}")

        return call

    monkeypatch.setattr(provider, "navigator_provider", refuse("navigator_provider"))
    monkeypatch.setattr(provider, "load_config", refuse("load_config"))
    monkeypatch.setattr(provider, "open_url", refuse("provider.open_url"))
    monkeypatch.setattr(transport, "open_url", refuse("transport.open_url"))
    return calls


@pytest.mark.parametrize("status", ["approved", "edited"])
@pytest.mark.parametrize(
    "missing",
    [
        {"reviewer": None},
        {"reviewer": "  "},
        {"reviewed_at": None},
        {"reviewer": None, "reviewed_at": None},
    ],
)
def test_an_approved_or_edited_rule_without_reviewer_and_time_cannot_run(
    status: str, missing: dict[str, object]
) -> None:
    data = with_rule(load(MINIMAL), status=status, **missing)
    rf = RulesFile.model_validate(data)
    problems = runnable_problems(rf)
    assert any("adu-by-right" in p and "reviewer" in p for p in problems), problems


@pytest.mark.parametrize("path", [MINIMAL, HAND])
def test_with_reviewer_and_reviewed_at_set_the_rule_runs(path: Path) -> None:
    data = with_rule(
        load(path),
        status="approved",
        reviewer="synthetic reviewer",
        reviewed_at="2026-11-07T12:00:00Z",
    )
    assert runnable_problems(RulesFile.model_validate(data)) == []


def test_a_hand_written_bill_rule_with_an_empty_quote_is_refused() -> None:
    for quote in ("", "   ", None):
        data = with_rule(load(HAND), evidence_quote=quote)
        with pytest.raises(ValidationError, match="evidence_quote"):
            RulesFile.model_validate(data)


def test_authoring_defaults_to_compiled_and_keeps_old_hashes() -> None:
    rf = RulesFile.model_validate(load(MINIMAL))
    assert rf.source.authoring == "compiled"
    tagged = load(MINIMAL)
    tagged["source"]["authoring"] = "compiled"
    assert rules_hash(RulesFile.model_validate(tagged)) == rules_hash(rf)
    hand = load(MINIMAL)
    hand["source"]["authoring"] = "hand_written"
    assert rules_hash(RulesFile.model_validate(hand)) != rules_hash(rf)


def test_source_kind_stays_the_document_type() -> None:
    data = load(HAND)
    data["source"]["kind"] = "hand_written"
    with pytest.raises(ValidationError):
        RulesFile.model_validate(data)


def test_a_hand_written_file_names_no_provider() -> None:
    data = load(HAND)
    data["source"]["provider_host"] = "api.ai.it.ufl.edu"
    with pytest.raises(ValidationError, match="hand_written"):
        RulesFile.model_validate(data)


def test_validate_shows_the_authoring_and_the_pending_refusal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["validate", str(HAND)]) == 0
    out = capsys.readouterr().out
    assert "authoring: hand_written" in out
    assert "runnable: no" in out
    assert "rule hw-adu-by-right is pending review" in out


def test_the_published_rules_schema_names_the_authoring_field(tmp_path: Path) -> None:
    assert main(["schemas", "export", str(tmp_path)]) == 0
    schema = json.loads((tmp_path / "rules-file.schema.json").read_text("utf-8"))
    source = schema["$defs"]["Source"]["properties"]
    assert source["authoring"]["enum"] == ["compiled", "hand_written"]
    assert source["kind"]["enum"] == ["synthetic", "bill", "ordinance"]


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    base = tmp_path_factory.mktemp("free-path")
    data = build_sample(base / "data")
    return data, write_illustrative_assumptions(data / "illustrative.yaml")


def test_free_path_end_to_end_with_zero_provider_calls(
    sample: tuple[Path, Path],
    tmp_path: Path,
    no_provider: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    data, assumptions = sample
    rules = tmp_path / "synthetic-hand-written-adu.yaml"
    rules.write_text(HAND.read_text(encoding="utf-8"), encoding="utf-8")

    def run() -> Path:
        return run_simulation(
            [11],
            [str(rules)],
            tmp_path / "runs",
            draws=8,
            seed=5,
            data=data,
            assumptions=assumptions,
        )

    # 1. validate: valid, but not runnable while pending.
    assert main(["validate", str(rules)]) == 0
    assert "runnable: no" in capsys.readouterr().out
    # 2. the run refuses the pending rule.
    with pytest.raises(ValueError, match="pending review"):
        run()
    # 3. approved without a reviewer is still refused (G252).
    unsigned = with_rule(load(rules), status="approved")
    rules.write_text(yaml.safe_dump(unsigned, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="reviewer"):
        run()
    # 4. a named reviewer approves it: validate says runnable, the run yields Figures.
    signed = with_rule(
        unsigned,
        reviewer="synthetic reviewer",
        reviewed_at=dt.datetime(2026, 11, 7, 12, tzinfo=dt.UTC).isoformat(),
    )
    rules.write_text(yaml.safe_dump(signed, sort_keys=False), encoding="utf-8")
    assert main(["validate", str(rules)]) == 0
    assert "runnable: yes" in capsys.readouterr().out
    folder = run()
    figures = [f.root for f in answers_from_run(folder).figures]
    # V30 (WP1, D-3.9): the shared state baseline Figure ("today") opens the answers.
    assert {f.scenario for f in figures} == {"today", "synthetic-hand-written-adu"}
    assert {f.level for f in figures} == {"state", "county"}
    (det,) = (folder / "deterministic").iterdir()
    (info,) = json.loads((det / "run.json").read_text(encoding="utf-8"))["scenarios"]
    assert info["provider"] == {
        "authoring": "hand_written",
        "host": None,
        "model": None,
    }
    assert no_provider == []
