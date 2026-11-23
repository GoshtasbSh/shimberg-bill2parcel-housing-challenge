"""Tests of the scoped-bill Figure lines (AMENDMENT-A1 A1-6, engine part; V25 row 8,
2026-11-23). Session V25 wrote them before the code. Every Figure of a bill for one
county or city says "This bill applies only to <jurisdiction>. Parcels outside it are
unchanged by construction." and that effects on neighbouring cities or counties are
not modelled; a statewide bill's Figures carry neither, and its run keeps its bytes.
The store is the clearly synthetic sample, every number illustrative.
"""

from pathlib import Path

import pytest
import yaml
from b2p import figure
from b2p.figure import answers_from_run
from b2p.manifests import load_run_manifest
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("scope-lines")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    content = yaml.safe_load((ROOT / "rules" / "fees-benchmark.yaml").read_text())
    content["scope"] = {"applies_to": "county", "jurisdictions": ["12001"]}
    scoped = base / "fees-county.yaml"
    scoped.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    out = {}
    for name, rules in (("county", str(scoped)), ("state", "fees-benchmark")):
        out[name] = run_simulation(
            [11, 12], [rules], base / name, draws=16, seed=7,
            metric="permits_authorized", data=data, assumptions=a,
        )  # fmt: skip
    return out


def test_every_figure_of_a_county_bill_carries_the_scope_lines(
    runs: dict[str, Path],
) -> None:
    line = figure.scope_line({"applies_to": "county", "jurisdictions": ["12001"],
                              "county_area": "whole_county"})  # fmt: skip
    assert line == (
        "This bill applies only to county 12001 (the whole county). Parcels outside "
        "it are unchanged by construction."
    )
    m = load_run_manifest(runs["county"] / "manifest.json")
    (rules,) = m.rules_simulated.values()  # type: ignore[union-attr]
    assert rules.scope is not None and rules.scope.jurisdictions == ["12001"]
    # the bill's Figures (a level Figure of today is not the bill's)
    figs = [f for f in answers_from_run(runs["county"]).figures
            if f.root.scenario != "today"]  # fmt: skip
    assert figs
    for fig in figs:
        said = fig.root.cannot_say
        assert said.count(line) == 1, fig.root
        assert said.count(figure.NEIGHBOURS_LINE) == 1, fig.root


def test_a_municipality_line_names_the_place_code() -> None:
    assert figure.scope_line(
        {"applies_to": "municipality", "jurisdictions": ["1225175", "1227322"]}
    ) == (
        "This bill applies only to places 1225175 and 1227322. Parcels outside them "
        "are unchanged by construction."
    )


def test_a_statewide_bill_carries_neither_line_and_keeps_its_manifest_shape(
    runs: dict[str, Path],
) -> None:
    m = load_run_manifest(runs["state"] / "manifest.json")
    (rules,) = m.rules_simulated.values()  # type: ignore[union-attr]
    assert rules.scope is None
    raw = (runs["state"] / "manifest.json").read_text(encoding="utf-8")
    assert '"scope"' not in raw, "a state bill's manifest keeps its bytes"
    for fig in answers_from_run(runs["state"]).figures:
        assert figure.NEIGHBOURS_LINE not in fig.root.cannot_say
        assert not any(x.startswith("This bill applies only to")
                       for x in fig.root.cannot_say)  # fmt: skip
