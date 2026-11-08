"""End-to-end tests of the V09 gate fields and Figures on the clearly synthetic sample
store: a run's result rows carry coverage_tier, backtest_pass, residential_parcels and
pooled_gate_passed from what the engine knows, run.json carries methods_ref, and an
approved rule on a field outside the registry is named in the Figures' cannot_say
(A2-2 gate). Session V09 made them; every number is synthetic (illustrative)."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.figure import AnswersFile, answers_from_run
from b2p.runhash import methods_ref
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = "fees-benchmark-plus-unregistered"
RULE_ID = "garage-colour"


def rules_with_an_unregistered_rule(path: Path) -> Path:
    data: dict[str, Any] = yaml.safe_load(
        (ROOT / "rules" / "fees-benchmark.yaml").read_text(encoding="utf-8")
    )
    data["id"] = SCENARIO
    extra = json.loads(json.dumps(data["rules"][0]))
    extra.update(
        id=RULE_ID,
        field="garage_color",
        value="green",
        unit="colour",
        citation={
            "clause": "Synthetic Sec. 9(b)",
            "line_start": None,
            "line_end": None,
        },
        evidence_quote="Synthetic text for the V09 gate test.",
    )
    data["rules"].append(extra)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("figure-run")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    rules = rules_with_an_unregistered_rule(base / f"{SCENARIO}.yaml")
    return run_simulation(
        [11],
        ["adu-benchmark", str(rules)],
        base / "runs",
        draws=16,
        seed=7,
        metric="permits_authorized",
        data=data,
        assumptions=a,
    )


@pytest.fixture(scope="module")
def answers(run: Path) -> AnswersFile:
    return answers_from_run(run)


def test_an_approved_rule_outside_the_registry_is_named_in_cannot_say(
    answers: AnswersFile,
) -> None:
    mine = [f.root for f in answers.figures if f.root.scenario == SCENARIO]
    assert {f.level for f in mine} == {"state", "county"}
    for f in mine:
        hits = [line for line in f.cannot_say if RULE_ID in line]
        assert hits, f.level
        assert "garage_color" in hits[0] and "Synthetic Sec. 9(b)" in hits[0]
        assert hits[0].startswith("2 of 3 approved rules change the simulation; 1 is")
        assert "no effect" not in hits[0]
    other = [f.root for f in answers.figures if f.root.scenario == "adu-benchmark"]
    assert other and all(
        "recorded but not simulated" not in " ".join(f.cannot_say) for f in other
    )


def test_methods_ref_is_on_every_figure_and_equals_the_manifest_map(
    run: Path, answers: AnswersFile
) -> None:
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert m["methods_ref"] == methods_ref(m["methods"])
    assert answers.methods == m["methods"]
    assert {f.root.methods_ref for f in answers.figures} == {m["methods_ref"]}
    assert m["rules_simulated"][SCENARIO]["not_simulated"] == [
        {"id": RULE_ID, "field": "garage_color", "clause": "Synthetic Sec. 9(b)"}
    ]


def test_result_rows_carry_gate_fields_without_an_invented_pass(run: Path) -> None:
    counties = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    for row in counties:
        assert row["backtest_pass"] is None
        want = "excluded" if row["no_estimate_reason"] else "not_computed"
        assert row["coverage_tier"] == want
        assert row["residential_parcels"] > 0
    for row in state:
        assert row["pooled_gate_passed"] is False
        assert row["excluded_counties"] == [
            c["county_fips"]
            for c in counties
            if c["scenario"] == row["scenario"] and c["no_estimate_reason"]
        ]


def test_residential_parcels_equal_the_funnel_option_base_of_a_state_scope(
    run: Path,
) -> None:
    # A state scope reaches every parcel, so the funnel's "option base" stage (any
    # housing option's base, in scope) counts the same parcels.
    counties = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    (det,) = (run / "deterministic").iterdir()
    funnel = json.loads((det / SCENARIO / "funnel.json").read_text(encoding="utf-8"))
    base = {s["name"]: s["count"] for s in funnel["today"]["all"]}["option base"]
    mine = [c for c in counties if c["scenario"] == SCENARIO]
    assert sum(c["residential_parcels"] for c in mine) == base


def test_a_result_row_claiming_a_pass_never_becomes_a_figure(run: Path) -> None:
    # Project-lead gate (2026-11-08): until V26 a pass or fail in a result row is
    # refused by the Figure builders, never carried onto a Figure.
    from b2p.figure import county_figure
    from b2p.manifests import CountyResult, RunManifest

    manifest = RunManifest.model_validate_json(
        (run / "manifest.json").read_text(encoding="utf-8")
    )
    row = json.loads((run / "counties.json").read_text(encoding="utf-8"))[0]
    for claimed in (True, False):
        bad = CountyResult.model_validate({**row, "backtest_pass": claimed})
        with pytest.raises(ValueError, match="before V26"):
            county_figure(bad, manifest)
