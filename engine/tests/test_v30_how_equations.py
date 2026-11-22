"""Tests that How it works shows the equations of the default option rule (fresh e2e
F5, lead 2026-11-22): equations 2 to 4 (choice, yearly chance, five-year homes) come
from the default option rule's registry entry (b2p.methods), so with smooth_max@2.0.0
the page reads the log-sum and softmax-share equations, never the max_g pick. Session
V30 made them."""

from typing import Any

import pytest
from b2p import hazard
from b2p import methods as registry

KEYS = {"title", "formula", "body", "source"}


def default_rule() -> Any:
    rid, version = registry.default_methods()["option_rule"].split("@")
    spec = registry.REGISTRY["option_rule"][rid]
    assert spec.version == version
    return spec


def test_the_default_option_rule_supplies_equations_two_to_four() -> None:
    spec = default_rule()
    assert spec.id == "smooth_max"
    assert len(spec.how) == 3 and all(set(e) == KEYS for e in spec.how)
    eqs = hazard.how_sources()["equations"]
    assert len(eqs) == 5
    assert eqs[1:4] == [dict(e) for e in spec.how]
    assert eqs[0] == dict(hazard.EQUATIONS[0]) and eqs[4] == dict(hazard.EQUATIONS[4])
    text = " ".join(e["formula"] for e in eqs)
    assert "log sum_i exp" in text and "logistic(z + shock)" in text
    assert "softmax" in text
    assert "argmax" not in text
    assert all("smooth_max@2.0.0" in e["source"] for e in eqs[1:4])


def test_a_rule_without_its_own_equations_reads_the_max_g_equations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    max_g = registry.REGISTRY["option_rule"]["max_g"]
    monkeypatch.setattr(
        registry,
        "default_methods",
        lambda: {"option_rule": f"max_g@{max_g.version}", "demand_ceiling": "x"},
    )
    assert hazard.equations() == [dict(e) for e in hazard.EQUATIONS]
    assert "argmax" in hazard.equations()[1]["formula"]


def test_every_option_rule_with_equations_names_them_fully() -> None:
    for spec in registry.REGISTRY["option_rule"].values():
        assert spec.how == () or (
            len(spec.how) == 3
            and all(set(e) == KEYS and all(e.values()) for e in spec.how)
        ), spec.id
