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
from b2p import aggregate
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
        # V26-sobol (worklist row 2, D-3.18): the tier is the ladder on the shares.
        if row["no_estimate_reason"]:
            assert row["coverage_tier"] == "excluded"
        else:
            sh = row["coverage_shares"]
            want = aggregate.tier_of(
                aggregate.Shares(z=sh["z"], f=sh["f"], p=sh["p"]),
                aggregate.coverage_cuts(),
            )
            assert row["coverage_tier"] == want
        assert row["residential_parcels"] > 0
    for row in state:
        assert row["pooled_gate_passed"] is False
        assert row["excluded_counties"] == [
            c["county_fips"]
            for c in counties
            if c["scenario"] == row["scenario"] and c["no_estimate_reason"]
        ]


def test_residential_parcels_cover_the_funnel_option_base_of_a_state_scope(
    run: Path,
) -> None:
    # A state scope reaches every parcel. Every option base code is a FDOR
    # residential code (V29 AR9), so the residential parcels (the per-1,000
    # denominator) are at least the funnel's "option base" stage.
    counties = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    (det,) = (run / "deterministic").iterdir()
    funnel = json.loads((det / SCENARIO / "funnel.json").read_text(encoding="utf-8"))
    base = {s["name"]: s["count"] for s in funnel["today"]["all"]}["option base"]
    mine = [c for c in counties if c["scenario"] == SCENARIO]
    assert sum(c["residential_parcels"] for c in mine) >= base > 0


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


# V30 (WP1, B16): the per-draw outcomes, the rule list, the always-present stamped
# state baseline Figure and the per-draw difference statistics (D-3.1, D-3.9, D-3.16).


def test_the_run_keeps_its_per_draw_outcomes_and_every_rules_file(run: Path) -> None:
    import hashlib

    from b2p.outcome_draws import OUTCOME_DRAWS_FILE, read_outcome_draws

    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    body = (run / OUTCOME_DRAWS_FILE).read_bytes()
    assert m["outputs"][OUTCOME_DRAWS_FILE] == hashlib.sha256(body).hexdigest()
    assert m["manifest_version"] == 2
    assert [r["id"] for r in m["rules"]] == ["adu-benchmark", SCENARIO]
    d = read_outcome_draws(run)
    assert d is not None and d.frame_hash == m["frame_hash"]
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    import numpy as np

    for row in state:
        diff = d.diff[(row["scenario"], "")]
        assert diff.shape == (m["draws"],)
        # The state.json band is the band of these same per-draw differences.
        # state.json is canonical JSON: floats at 12 significant digits (b2p.runs).
        q = np.maximum.accumulate(np.percentile(diff, [10, 50, 90]))
        assert [float(f"{x:.12g}") + 0.0 for x in (q[1], q[0], q[2])] == [
            row["median"],
            row["p10"],
            row["p90"],
        ]


def test_answers_open_on_the_stamped_state_baseline_then_one_state_figure_each(
    run: Path, answers: AnswersFile
) -> None:
    from b2p.figure import BASELINE_NOT_BACKTESTED_LINE

    first = answers.figures[0].root
    assert (first.level, first.stamp_scope, first.side) == ("state", "level", "today")
    assert first.scenario == "today"
    # No six-origin backtest has run (V26), so no stamp claims one; the line says so.
    assert first.stamp is None and BASELINE_NOT_BACKTESTED_LINE in first.cannot_say
    assert first.p_gt0 is None and first.p_meaningful is None
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    states = [f.root for f in answers.figures if f.root.level == "state"]
    diffs = [f for f in states if f.stamp_scope == "difference"]
    assert sorted(f.scenario for f in diffs) == sorted(m["scenarios"])
    for f in (x.root for x in answers.figures):
        if f.stamp_scope == "difference":
            assert f.stamp == "builder_response_not_backtested"
            if f.no_value_reason is None:
                assert f.mean is not None and f.p_gt0 is not None


def test_p_meaningful_comes_from_the_protocol_read_at_run_time(
    run: Path, tmp_path: Path
) -> None:
    protocol = tmp_path / "protocol.yaml"
    protocol.write_text(
        "thresholds:\n  meaningful_effect:\n    value: "
        "{share_of_today_5yr_total_per_draw: 0.01, min_homes_county_or_district: 10}\n",
        encoding="utf-8",
    )
    with_t = answers_from_run(run, protocol=protocol)
    without = answers_from_run(run, protocol=tmp_path / "none.yaml")
    for a, b in zip(with_t.figures, without.figures, strict=True):
        x, y = a.root, b.root
        assert y.p_meaningful is None and y.threshold is None
        if x.stamp_scope == "difference" and x.no_value_reason is None:
            assert x.p_meaningful is not None and x.threshold is not None
            assert 0.0 <= x.p_meaningful <= 1.0
            # Checker 2026-11-16: the rule's values ride on the Figure, so the words
            # follow protocol.yaml (the county minimum only on county Figures).
            assert x.threshold_rule is not None
            assert x.threshold_rule.share == 0.01
            assert x.threshold_rule.min_homes == (10 if x.level == "county" else None)
        assert y.threshold_rule is None


def test_p_meaningful_is_set_only_for_five_year_permits(
    run: Path, tmp_path: Path
) -> None:
    # Checker 2026-11-16 (5): D-3.16 defines T on today's 5-year permit total, so
    # another metric or horizon leaves p_meaningful unset and says why.
    from b2p.figure import P_MEANINGFUL_SCOPE_LINE, answers, meaningful_effect
    from b2p.manifests import CountyResult, RunManifest, StateResult
    from b2p.outcome_draws import read_outcome_draws

    protocol = tmp_path / "protocol.yaml"
    protocol.write_text(
        "thresholds:\n  meaningful_effect:\n    value: "
        "{share_of_today_5yr_total_per_draw: 0.01, min_homes_county_or_district: 10}\n",
        encoding="utf-8",
    )
    m = RunManifest.model_validate_json((run / "manifest.json").read_text("utf-8"))
    state = [
        StateResult.model_validate(r)
        for r in json.loads((run / "state.json").read_text("utf-8"))
    ]
    counties = [
        CountyResult.model_validate(r)
        for r in json.loads((run / "counties.json").read_text("utf-8"))
    ]
    draws, effect = read_outcome_draws(run), meaningful_effect(protocol)
    assert m.outcome_metric == "permits_authorized" and m.horizon_years == 5
    for change in ({"outcome_metric": "completions"}, {"horizon_years": 10}):
        other = answers(m.model_copy(update=change), state, counties, draws, effect)
        for f in (x.root for x in other.figures):
            assert f.p_meaningful is None and f.threshold is None
            if f.stamp_scope == "difference" and f.no_value_reason is None:
                assert P_MEANINGFUL_SCOPE_LINE in f.cannot_say


def test_a_run_reads_the_repo_protocol_so_the_chance_line_has_its_rule(
    answers: AnswersFile,
) -> None:
    # Lead 2026-11-16 (after V20): answers_from_run reads validation/protocol.yaml of
    # the repo at call time; its thresholds.meaningful_effect (V20) gives every
    # estimated difference Figure p_meaningful and its rule: share 0.01 and, on a
    # county Figure, at least 10 homes, so the app's chance line renders.
    from b2p.figure import PROTOCOL, meaningful_effect

    assert meaningful_effect(PROTOCOL) is not None
    seen = 0
    for f in (x.root for x in answers.figures):
        if f.stamp_scope != "difference" or f.no_value_reason is not None:
            continue
        seen += 1
        assert f.p_meaningful is not None and f.threshold is not None
        assert f.threshold_rule is not None and f.threshold_rule.share == 0.01
        assert f.threshold_rule.min_homes == (10 if f.level == "county" else None)
    assert seen > 0
