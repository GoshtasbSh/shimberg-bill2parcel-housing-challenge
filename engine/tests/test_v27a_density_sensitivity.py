# These tests check Session V27a WP1b. They cover four things:
# - the 48 du/ac Alachua density sensitivity as a run setting (reference_arm), labelled
#   as a sensitivity and never the headline;
# - the density-floor guard, which lifts a per-building limit only for a rule that has
#   its table (it kills the surviving mutant of the WP1 check);
# - the share-rule conflict text, which names only the rules that overlap;
# - the macOS fork crash that broke the dated-file generator test after a run.
# Parcel values are synthetic fixtures. The 48 comes from Alachua County Comprehensive
# Plan Policy 1.7.5.2, quoted in rules/livelocal-max-density.yaml.
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p.reftables import REFERENCE_ARMS, SENSITIVITY, load_reftable, references_for
from b2p.rules import load_rules
from b2p.scenario import resolve
from test_livelocal_ops import P4, parking_rules, rule, rules_file, stop_rule
from test_v27a_today_law import _dens, _rule, _rules_file, _u2

ROOT = Path(__file__).resolve().parents[2]
DENSITY = ROOT / "rules" / "livelocal-max-density.yaml"


# ------------------------------------------------- 48 du/ac sensitivity (W3-2, Q1)


def test_the_headline_arm_reads_24_for_unincorporated_alachua() -> None:
    assert REFERENCE_ARMS[0] == "current"
    rows = {r.jurisdiction: r for r in load_reftable(DENSITY).rows}
    assert rows["12001"].value == 24.0
    assert rows["12001"].operand()[1] == "2023 local maximum NOT FOUND"


def test_the_sensitivity_arm_reads_the_cited_48_and_says_so() -> None:
    rows = {r.jurisdiction: r for r in load_reftable(DENSITY, "sensitivity").rows}
    value, flag = rows["12001"].operand()
    assert value == 48.0
    assert flag is not None and flag.startswith(SENSITIVITY)
    assert "Policy 1.7.5.2" in flag and "not the headline" in flag
    # a row without a sensitivity block reads its current value on either arm
    assert (
        rows["1225175"].value
        == load_reftable(DENSITY)
        .rows[[r.jurisdiction for r in load_reftable(DENSITY).rows].index("1225175")]
        .value
    )


def test_the_sensitivity_quote_is_the_plan_text() -> None:
    data = yaml.safe_load(DENSITY.read_text("utf-8"))
    row = next(r for r in data["rows"] if r["jurisdiction"] == "12001")
    s = row["sensitivity"]
    assert s["value"] == 48
    assert s["quote"] == (
        "The maximum allowable density within the Village Center is forty-eight "
        "(48) units per acre."
    )
    assert s["section"] == "Policy 1.7.5.2"
    assert s["source_url"].startswith("https://growth-management.alachuacounty.us/")
    assert s["fetched"] == "2026-11-15"


@pytest.mark.parametrize("drop", ["quote", "source_url", "fetched", "value"])
def test_a_sensitivity_without_its_citation_is_refused(
    tmp_path: Path, drop: str
) -> None:
    data = yaml.safe_load(DENSITY.read_text("utf-8"))
    row = next(r for r in data["rows"] if r["jurisdiction"] == "12001")
    del row["sensitivity"][drop]
    path = tmp_path / "livelocal-max-density.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(ValueError, match="sensitivity"):
        load_reftable(path, "sensitivity")


def test_an_unknown_arm_is_refused() -> None:
    with pytest.raises(ValueError, match="reference arm"):
        load_reftable(DENSITY, "highest")
    from b2p.pipeline import RunSettings

    with pytest.raises(ValueError, match="reference arm"):
        RunSettings(reference_arm="highest")


def test_references_for_passes_the_arm() -> None:
    rf = load_rules(ROOT / "rules" / "livelocal.yaml")
    head = references_for(rf)["livelocal-max-density"]
    sens = references_for(rf, arm="sensitivity")["livelocal-max-density"]
    pick = {r.jurisdiction: r.value for r in head.rows}
    alt = {r.jurisdiction: r.value for r in sens.rows}
    assert (pick["12001"], alt["12001"]) == (24.0, 48.0)
    assert {k: v for k, v in pick.items() if k != "12001"} == {
        k: v for k, v in alt.items() if k != "12001"
    }


def test_the_headline_settings_json_has_no_arm_key_so_run_ids_keep() -> None:
    from b2p.assumptions import load_assumptions
    from b2p.pipeline import ASSUMPTIONS, RunSettings, _settings_json

    s = load_assumptions(ASSUMPTIONS)
    head = _settings_json(RunSettings().filled(s))
    sens = _settings_json(RunSettings(reference_arm="sensitivity").filled(s))
    assert "reference_arm" not in head
    assert sens["reference_arm"] == "sensitivity"
    assert {k: v for k, v in sens.items() if k != "reference_arm"} == head


def test_a_sensitivity_run_is_labelled_in_run_json(tmp_path: Path) -> None:
    import json

    from b2p.pipeline import RunSettings, run_deterministic
    from synth_store import build_sample

    data = build_sample(tmp_path / "data")
    head = run_deterministic([11], ["livelocal"], tmp_path / "a", data)
    sens = run_deterministic(
        [11], ["livelocal"], tmp_path / "b", data,
        RunSettings(reference_arm="sensitivity"),
    )  # fmt: skip
    assert head.name != sens.name  # a different run identity
    a = json.loads((head / "run.json").read_text())
    b = json.loads((sens / "run.json").read_text())
    assert "reference_arm" not in a["settings"]
    assert b["settings"]["reference_arm"] == "sensitivity"
    flags = [
        f
        for s in b["scenarios"]
        for f in s.get("rule_flags", {}).get("reference_not_found", {}).get("r066", [])
    ]
    assert any(f.startswith("12001: " + SENSITIVITY) for f in flags)


# --------------------------------------------- the surviving mutant (lead check)


def test_a_density_bound_without_a_table_lifts_no_per_building_limit() -> None:
    # an at_least density rule has no table: removing `table is not None` in the
    # density-floor guard would lift the U2 limit here
    t, p = _u2("008")
    rf = _rules_file(_rule(op="at_least", value=40.0, reference=None))
    r = resolve(rf, t, p, references={"dens": _dens()})
    assert r.bill["max_units_per_building"].tolist() == [4.0]
    assert "max_units_per_building" not in r.causing_rules


# ------------------------------------------------ overlap-only conflict text (L3)


def test_the_conflict_names_only_the_share_rules_that_overlap() -> None:
    def share(rid: str, cls: str) -> Any:
        return rule(
            id=rid, field="parking_reduction_share", value=0.2, unit="ratio",
            citation={"clause": "x"},
            narrowing={"use_codes": [], "zoning_classes": [cls]},
        )  # fmt: skip

    rf = rules_file(
        share("a", "multifamily"), share("b", "mixed"), share("c", "multifamily"),
        stop_rule(),
    )  # fmt: skip
    walk = P4.append_column("walk_dist_m", __import__("pyarrow").array([1.0] * 4))
    r = resolve(rf, __import__("class_baseline").class_baseline(), walk)
    assert r.rule_conflicts == {
        "parking_reduction_share": [
            "share rule c overlaps a on 2 parcels; a applies there"
        ]
    }


def test_the_two_rule_conflict_text_is_unchanged() -> None:
    second = rule(
        id="cut2", field="parking_reduction_share", value=0.2, unit="ratio",
        citation={"clause": "x"},
    )  # fmt: skip
    from test_livelocal_ops import PK

    r = resolve(
        parking_rules(stop_rule(), second),
        __import__("class_baseline").class_baseline(),
        PK,
    )
    assert r.rule_conflicts["parking_reduction_share"] == [
        "share rule cut2 overlaps cut on 4 parcels; cut applies there"
    ]
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.5, 1.5, 1.5])


# ------------------------------------- fork crash of the dated-file generator test


def test_the_generator_runs_after_a_run_in_this_process(tmp_path: Path) -> None:
    # Before WP1b the generator test forked its child. After a run started the
    # native thread pools, that fork crashed on macOS before exec (-11) in about half
    # of the processes, so the result depended on test order. Several children
    # after a run make a fork regression show; posix_spawn never crashes here.
    from b2p.pipeline import run_deterministic
    from synth_store import build_sample
    from test_dated_rule_files import (
        spawn_python,
        test_the_generator_reproduces_the_committed_files,
    )

    data = build_sample(tmp_path / "d")
    run_deterministic([11], ["livelocal", "adu-benchmark"], tmp_path / "r", data)
    codes = [spawn_python("-I", "-c", "print(1)").returncode for _ in range(6)]
    assert codes == [0] * 6
    test_the_generator_reproduces_the_committed_files(tmp_path)


def test_the_cli_runs_the_sensitivity_arm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import cli, pipeline

    seen: list[Any] = []

    def fake(counties: Any, scenarios: Any, out: Any, *a: Any, **k: Any) -> Path:
        seen.append(k.get("settings"))
        raise ValueError("stop after the call")  # the CLI prints it and returns 1

    monkeypatch.setattr(pipeline, "run_deterministic", fake)
    argv = ["run", "deterministic", "--counties", "11", "--scenarios", "livelocal"]
    assert (
        cli.main([*argv, "--reference-arm", "sensitivity", "--out", str(tmp_path)]) == 1
    )
    assert cli.main([*argv, "--out", str(tmp_path)]) == 1
    assert seen[0].reference_arm == "sensitivity"
    assert seen[1] is None  # the headline call is unchanged


def test_the_cli_choices_are_the_reference_arms() -> None:
    import re

    text = (ROOT / "engine" / "b2p" / "cli.py").read_text("utf-8")
    assert re.search(r'choices=\("current", "sensitivity"\)', text)
    assert REFERENCE_ARMS == ("current", "sensitivity")
