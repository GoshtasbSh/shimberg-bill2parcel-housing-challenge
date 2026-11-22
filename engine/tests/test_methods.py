"""Tests of the closed method registry b2p.methods (A2-M1, A2-M9, A2-M14).

They check the slots, the defaults, the refusal of unknown ids and versions, the
citation rule and the deny-list of retired formulas. Session V17 made this file.
"""

import dataclasses
from pathlib import Path

import numpy as np
import pytest
from b2p import methods
from b2p.assumptions import load_assumptions

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SET = ROOT / "assumptions" / "fl-2026q3.yaml"


def test_slots_and_defaults_are_the_a2_m1_ids() -> None:
    assert set(methods.REGISTRY) == {"option_rule", "demand_ceiling"}
    # V21 (protocol b5e2ee1f, lead approved 2026-11-19): smooth_max is the default
    assert methods.DEFAULTS == {
        "option_rule": "smooth_max",
        "demand_ceiling": "bebr_identity",
    }
    assert {"max_g", "max_units"} <= set(methods.REGISTRY["option_rule"])
    assert set(methods.REGISTRY["demand_ceiling"]) == {"bebr_identity", "none"}


def test_default_map_names_every_slot_with_id_at_version() -> None:
    got = methods.default_methods()
    assert set(got) == set(methods.REGISTRY)
    for slot, ref in got.items():
        name, version = ref.split("@")
        assert methods.REGISTRY[slot][name].version == version
        assert "provisional" not in version


def test_the_default_assumption_set_resolves_to_the_defaults() -> None:
    # a 1.x set keeps its switches (max_g@1.0.0, frozen); a 2.x set takes the
    # pre-registered defaults (smooth_max@2.0.0 from V21)
    assert methods.resolve_methods(load_assumptions(DEFAULT_SET)) == {
        "demand_ceiling": "bebr_identity@1.0.0",
        "option_rule": "max_g@1.0.0",
    }
    v2 = load_assumptions(ROOT / "assumptions" / "fl-2026q3-v2.yaml")
    assert methods.resolve_methods(v2) == methods.default_methods()


@pytest.mark.parametrize(
    "bad",
    [
        {"option_rule": "nope@1.0.0"},
        {"option_rule": "max_g@9.9.9"},
        {"option_rule": "max_g"},
        {"demand_ceiling": "bebr_identity@0.1.0-provisional"},
        {"no_such_slot": "max_g@1.0.0"},
    ],
)
def test_unknown_id_version_or_slot_is_refused(bad: dict[str, str]) -> None:
    m = {**methods.default_methods(), **bad}
    with pytest.raises(ValueError, match="refused"):
        methods.resolve(m)


def test_a_map_lacking_a_slot_is_refused() -> None:
    m = methods.default_methods()
    del m["demand_ceiling"]
    with pytest.raises(ValueError, match="refused"):
        methods.resolve(m)


def test_resolve_gives_the_registered_callables_once() -> None:
    r = methods.resolve(methods.default_methods())
    assert r.option_rule is methods.REGISTRY["option_rule"]["smooth_max"].fn
    assert r.demand_ceiling is methods.REGISTRY["demand_ceiling"]["bebr_identity"].fn
    assert r.methods == methods.default_methods()


def test_the_legacy_max_units_choice_has_no_hazard_callable() -> None:
    m = {**methods.default_methods()}
    m["option_rule"] = methods.ref("option_rule", "max_units")
    with pytest.raises(ValueError, match="refused"):
        methods.resolve(m)


def test_every_entry_has_citation_rows_or_the_design_choice_label() -> None:
    for slot, entries in methods.REGISTRY.items():
        for name, spec in entries.items():
            assert spec.id == name, (slot, name)
            if spec.citation_ids == methods.DESIGN_CHOICE:
                continue
            assert isinstance(spec.citation_ids, tuple) and spec.citation_ids
            for c in spec.citation_ids:
                assert c in methods.CITATIONS, (slot, name, c)


def test_every_entry_fills_the_method_spec() -> None:
    for entries in methods.REGISTRY.values():
        for spec in entries.values():
            assert spec.version.count(".") == 2
            assert all(part.isdigit() for part in spec.version.split("."))
            assert spec.contract and spec.gloss and spec.bench_row
            assert spec.test_ids
            assert isinstance(spec.monotone_in_z, bool)
            assert isinstance(spec.needs_refit, bool)
            assert isinstance(spec.sobol_columns, tuple)


def test_none_ceiling_carries_the_design_choice_label() -> None:
    assert methods.REGISTRY["demand_ceiling"]["none"].citation_ids == (
        methods.DESIGN_CHOICE
    )


def test_a_citation_id_without_a_row_is_refused() -> None:
    spec = methods.REGISTRY["option_rule"]["max_g"]
    planted = dataclasses.replace(spec, citation_ids=("no-such-row",))
    with pytest.raises(ValueError, match="refused"):
        methods.check_registry({"option_rule": {"max_g": planted}})


def test_an_empty_citation_is_refused() -> None:
    spec = methods.REGISTRY["option_rule"]["max_g"]
    planted = dataclasses.replace(spec, citation_ids=())
    with pytest.raises(ValueError, match="refused"):
        methods.check_registry({"option_rule": {"max_g": planted}})


def _old_g(*a: object) -> None:  # a planted retired formula
    return None


def _take_up_rate_adu(*a: object) -> None:
    return None


def _rlv_less_acquisition_over_total_cost(*a: object) -> None:
    return None


def _clean(*a: object) -> None:
    return None


@pytest.mark.parametrize(
    "change",
    [
        {"id": "old_g", "fn": _clean},
        {"id": "surplus_over_cost", "fn": _clean},
        {"id": "fine", "fn": _old_g},
        {"id": "fine", "fn": _clean, "formula": "g = (RLV - acq) / cost"},
        {"id": "fine", "fn": _clean, "formula": "g = (RLV − acq) ÷ total cost"},
        # checker FAIL at 2d39567: every spelling of the retired margin
        {"id": "fine", "fn": _clean, "formula": "(RLV - acquisition) / total_cost"},
        {
            "id": "fine",
            "fn": _clean,
            "formula": "(RLV \u2212 acquisition) / (total cost)",
        },
        {"id": "fine", "fn": _clean, "formula": "(rlv-acq)/costs"},
        {
            "id": "fine",
            "fn": _clean,
            "formula": "(RLV \u2013 acq) \u00f7 (total development cost)",
        },
        {
            "id": "fine",
            "fn": _clean,
            "formula": "RLV minus acquisition, over total cost",
        },
        {
            "id": "fine",
            "fn": _clean,
            "formula": "(residual land value - acquisition) divided by cost",
        },
        {
            "id": "fine",
            "fn": _clean,
            "formula": "(residual - acquisition_cost) / total_cost",
        },
        {
            "id": "fine",
            "fn": _clean,
            "gloss": "surplus (RLV less acquisition) per dollar of total cost",
        },
        {"id": "rlv_minus_acq_over_cost", "fn": _clean},
        {"id": "fine", "fn": _rlv_less_acquisition_over_total_cost},
        {"id": "take_up_rate_multifamily", "fn": _clean},
        {"id": "fine", "fn": _take_up_rate_adu},
        {"id": "fine", "fn": _clean, "gloss": "applies take_up_rate_adu"},
        {"id": "local_veto_probability", "fn": _clean},
        {"id": "fine", "fn": _clean, "formula": "units x (1 - veto)"},
        {"id": "carry_balance_55_60", "fn": _clean},
        {"id": "fine", "fn": _clean, "formula": "carry on a 55-60% balance"},
        {"id": "fine", "fn": _clean, "formula": "0.575 x loan x rate"},
    ],
)
@pytest.mark.parametrize("label", ["cited", "design"])
def test_deny_list_refuses_a_planted_retired_formula(
    change: dict[str, object], label: str
) -> None:
    """A2-M14: refused whatever its citation or design-choice label."""
    base = methods.REGISTRY["option_rule"]["max_g"]
    cites: object = base.citation_ids if label == "cited" else methods.DESIGN_CHOICE
    planted = dataclasses.replace(base, citation_ids=cites, **change)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="refused: .*retired"):
        methods.check_registry({"option_rule": {planted.id: planted}})


def test_the_shipped_registry_passes_the_deny_list() -> None:
    methods.check_registry(methods.REGISTRY)
    methods.check_registry({"option_rule": {"mnl": methods.MNL_CANDIDATE}})


@pytest.mark.parametrize(
    "formula",
    [
        "g = RLV / acquisition - 1",
        "g_ADU = RLV / total ADU cost",
        "value = NOI / (cap + millage / 1000)",
        "capped = min(total, ceiling), applied to the five-year sum",
    ],
)
def test_deny_list_lets_the_approved_forms_through(formula: str) -> None:
    """The margin in force (A1-5a row 2) and the ADU margin are not the retired form."""
    base = methods.REGISTRY["option_rule"]["max_g"]
    planted = dataclasses.replace(base, formula=formula)
    methods.check_registry({"option_rule": {"max_g": planted}})


def test_registry_is_closed_and_static() -> None:
    src = (ROOT / "engine" / "b2p" / "methods.py").read_text(encoding="utf-8")
    for banned in ("importlib", "entry_points", "eval(", "exec(", "__import__"):
        assert banned not in src, banned
    with pytest.raises(TypeError):
        methods.REGISTRY["option_rule"]["planted"] = None  # type: ignore[index]
    with pytest.raises(TypeError):
        methods.REGISTRY["planted"] = {}  # type: ignore[index]


def test_ceiling_callables() -> None:
    total = np.array([[1.0, 5.0, 9.0], [2.0, 2.0, 2.0]])
    cap = np.array([4.0, 1.5])
    got = methods.REGISTRY["demand_ceiling"]["bebr_identity"].fn(total, cap)
    assert got.tolist() == [[1.0, 4.0, 4.0], [1.5, 1.5, 1.5]]
    same = methods.REGISTRY["demand_ceiling"]["none"].fn(total, cap)
    assert same is total


# --- WP1 fix round 2 (recheck at a14a376): the checker's planted spellings ------------

_MARGIN_TEXTS = [
    "g = (RLV - acq) / cost",
    "g = (RLV - acquisition) / cost",
    "(rlv - acquisition) / total_cost",
    "(RLV − acquisition) / (total cost)",
    "(RLV - acquisition) / (total   cost)",
    "(RLV-acquisition)/totalCost",
    "(RLV - acquisition) / TotalCost",
    "(RLV - acq) / (total_cost)",
    "(RLV – acquisition) ÷ total cost",
    "(RLV — acquisition) / total cost",
    "RLV minus acquisition, divided by total cost",
    "(residual land value - acquisition) / total cost",
    "(RLV - acquisition_cost) / total_cost",
    "( RLV - ACQ ) / ( TOTAL_COST )",
    "g=(rlv-acq)/cost",
    "(RLV - acquisition) / total development cost",
    "(RLV - acq) / total__cost",
    "(RLV - acq) / total-cost",
    "(RLV - acq) / costs",
    "(rlv - acq) / dev_cost",
    "(rlv - acq) / (hard + soft cost)",
    "(RLV - acq.) / cost",
    "(RLV - acquisition price) / cost",
]
_NAME_TEXTS = [
    "old_g",
    "surplus_over_cost",
    "rlv_minus_acq_over_cost",
    "rlv_minus_acq_over_total_cost",
    "rlvMinusAcqOverTotalCost",
    "RlvMinusAcqOverCost",
    "rlv_less_acq_per_cost",
    "rlvMinusAcquisitionOverCost",
    "oldG",
    "OldG",
]
_OTHER_TEXTS = [
    "take_up_rate_adu",
    "take_up_rate_sfr",
    "takeUpRate",
    "TakeUpRateAdu",
    "take-up rate",
    "take up rate",
    "TAKE_UP_RATE_X",
    "veto",
    "local_veto",
    "vetoProbability",
    "VETO_RATE",
    "veto keys",
    "carry_balance",
    "carry balance",
    "carryBalance",
    "CarryBalance",
    "carry-balance",
    "carry on a 55-60% balance",
    "55 to 60 % balance",
    "55–60% balance",
    "55—60% balance",
    "55%-60% balance",
    "55% to 60% of the loan",
    "0.55 x loan",
    "0.6 * loan",
    "0.575 × loan",
    "55 - 60 percent balance",
    "0.60x loan",
]
_ALL_FIELDS = ("id", "fn", "formula", "gloss", "contract")
_PLANTS = (
    [(t, f) for t in _MARGIN_TEXTS for f in ("formula", "gloss", "contract")]
    + [(t, f) for t in _NAME_TEXTS for f in ("id", "fn")]
    + [(t, f) for t in _OTHER_TEXTS for f in _ALL_FIELDS]
)


def _named(name: str) -> object:
    def fn(*a: object) -> None:
        return None

    fn.__qualname__ = fn.__name__ = name
    return fn


@pytest.mark.parametrize(("text", "field"), _PLANTS)
@pytest.mark.parametrize("label", ["cited", "design"])
def test_deny_list_refuses_every_planted_spelling(
    text: str, field: str, label: str
) -> None:
    """A2-M14, the checker's 458 planted entries (229 x cited and design choice)."""
    base = methods.REGISTRY["option_rule"]["max_g"]
    cites: object = base.citation_ids if label == "cited" else methods.DESIGN_CHOICE
    change: dict[str, object] = {"citation_ids": cites}
    if field == "fn":
        change["fn"] = _named(text)
    elif field == "contract":
        change["contract"] = base.contract + " " + text
    else:
        change[field] = text
    planted = dataclasses.replace(base, **change)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="refused: .*retired"):
        methods.check_registry({"option_rule": {planted.id: planted}})


@pytest.mark.parametrize(
    "text",
    [
        "g = RLV / acquisition - 1",
        "g_ADU = RLV / total ADU cost",
        "carry = 0.5 x rate x loan x (months + 2) / 12",
        "the loan is at most 80% or 85% of value; loan-to-cost 55% is a draw",
        "the cost per unit; hard and soft cost; total cost of 60 units",
        "threshold g; folded gains; bold growth",
    ],
)
@pytest.mark.parametrize("field", ["formula", "gloss", "contract"])
def test_deny_list_does_not_refuse_text_that_is_not_retired(
    text: str, field: str
) -> None:
    base = methods.REGISTRY["option_rule"]["max_g"]
    planted = dataclasses.replace(base, **{field: text})  # type: ignore[arg-type]
    methods.check_registry({"option_rule": {"max_g": planted}})


# --- WP2 first commit: deny-list normalize patch (recheck at ed2ceab) -----------------

_FRESH = [
    ("rlv-minus-acq-over-cost", ("id", "fn")),  # kebab
    ("rlv minus minus acq over cost", ("formula", "gloss", "contract")),
    ("carry–balance", ("formula", "gloss", "contract")),  # en dash
    ("Take–up rate", ("formula", "gloss", "contract")),
    ("carry  balance", ("formula", "gloss", "contract")),  # double space
    ("take  up rate", ("formula", "gloss", "contract")),
    ("55-to-60% balance", ("formula", "gloss", "contract")),
    ("between 55 and 60 percent of the loan", ("formula", "gloss", "contract")),
    ("55/60% balance", ("formula", "gloss", "contract")),
    ("carrying balance", ("formula", "gloss", "contract")),
]


@pytest.mark.parametrize(
    ("text", "field"), [(t, f) for t, fields in _FRESH for f in fields]
)
def test_deny_list_refuses_the_fresh_spellings(text: str, field: str) -> None:
    base = methods.REGISTRY["option_rule"]["max_g"]
    if field == "fn":
        change: dict[str, object] = {"fn": _named(text)}
    elif field == "contract":
        change = {"contract": base.contract + " " + text}
    else:
        change = {field: text}
    planted = dataclasses.replace(base, **change)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="refused: .*retired"):
        methods.check_registry({"option_rule": {planted.id: planted}})


@pytest.mark.parametrize(
    "text",
    [
        "RLV / acquisition - 1",
        "g = RLV / acquisition - 1",
        "g_ADU = RLV / total ADU cost",
        "cost per unit",
        "take over rate",
        "loan balance carried at the HUD rate",
        "carry cost on the loan",
        "55% loan-to-value",
        "60% of AMI",
        "holdGain",
        "oldGrowthTrees",
        "overcost",
        "RLV minus total cost",
        "(RLV - cost) / acquisition",
        "acquisition / cost",
        "rlv over cost",
        "the bold gain",
    ],
)
def test_deny_list_accepts_the_checkers_legitimate_probes(text: str) -> None:
    base = methods.REGISTRY["option_rule"]["max_g"]
    planted = dataclasses.replace(base, gloss=text)
    methods.check_registry({"option_rule": {"max_g": planted}})
