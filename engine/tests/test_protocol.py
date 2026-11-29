"""Tests of validation/protocol.yaml (ARCH-12b, FI-3; AMENDMENT-A2 A2-M3, A2-M4).

They check that the axes section lists every axis the hazard evaluator reads and
nothing else, with ranges equal to the assumption set, that dims is a valid
append-only column map and that methods_default equals the registry defaults.
Session V17 made this file (WP2).
"""

from pathlib import Path

import yaml
from b2p import hazard, methods
from b2p.assumptions import load_assumptions, stochastic_keys

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = ROOT / "validation" / "protocol.yaml"
SET = ROOT / "assumptions" / "fl-2026q3.yaml"


def protocol() -> dict:
    return yaml.safe_load(PROTOCOL.read_text(encoding="utf-8"))


def test_the_v17_sections_the_v20_pre_registration_and_v26_pass_rule() -> None:
    """V17's three sections plus V20's thresholds, beta_source, e_prior (WP3c FIX3,
    test_e_prior.py) and beta_floor (test_preregistration.py); V26 adds pass_rule and
    V20-fit option_class_rule (test_fit_write.py); Step 2 B adds pool_rule
    (test_fit_pool.py), Step 2 D validation_rule (test_validation_folds.py)."""
    assert set(protocol()) == {
        "schema_version", "axes", "dims", "methods_default",
        "thresholds", "beta_source", "e_prior", "adu_rate", "e0_treated_area",
        "beta_rule", "pass_rule", "option_class_rule", "pool_rule",
        "validation_rule", "beta_floor",
    }  # fmt: skip


def test_axes_are_every_axis_the_evaluator_reads_and_nothing_else() -> None:
    names = [a["name"] for a in protocol()["axes"]]
    assert len(names) == len(set(names))
    assert names == [*hazard.G_AXES, *hazard.Z_AXES]
    assert len(names) == 12


def test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set() -> None:
    s = load_assumptions(SET)
    by_key = {a.key: a for a in s.assumptions}
    drawn = set(stochastic_keys(s))
    for axis in protocol()["axes"]:
        if axis["enters"] != "g":
            continue
        a = by_key[axis["name"]]
        assert axis["name"] in drawn
        want = a.distribution.model_dump(exclude_none=True)
        assert axis["range"] == {"value": a.value, "distribution": want}, axis["name"]
        assert f"{s.id}.yaml {s.version}" in axis["source"]


def test_every_drawn_key_that_enters_g_is_an_axis() -> None:
    """FI-3 registry coverage: the drawn keys left out are only the take-up and veto
    keys, which never enter g (D-4.10 retires them in V21)."""
    s = load_assumptions(SET)
    left = set(stochastic_keys(s)) - set(hazard.G_AXES)
    assert left == {
        "take_up_rate_adu",
        "take_up_rate_missing_middle",
        "take_up_rate_multifamily",
        "local_veto_probability",
    }


def test_every_axis_has_a_sign_a_scope_and_a_source() -> None:
    for axis in protocol()["axes"]:
        assert axis["enters"] in ("g", "z")
        assert axis["sign"] in ("+", "-", "sign of g (per atom and draw)")
        assert axis["scope"] and axis["source"] and axis["range"]


def test_dims_is_an_append_only_map_within_d_max() -> None:
    dims = protocol()["dims"]
    cols = dims["columns"]
    lo, hi = dims["reserved_for_method_parameters"]
    used = list(cols.values())
    assert len(used) == len(set(used))
    assert all(0 <= c < dims["d_max"] for c in used)
    assert sorted(used) == list(range(len(used)))  # appended, no gap
    assert not any(lo <= c <= hi for c in used)
    assert 0 < lo <= hi < dims["d_max"]
    s = load_assumptions(SET)
    keys = stochastic_keys(s)
    assert [cols[k] for k in keys] == list(range(len(keys)))  # file order today
    assert cols["r_dev_u"] == len(keys)


def test_methods_default_equals_the_registry_defaults() -> None:
    assert protocol()["methods_default"] == methods.default_methods()
