# These tests check that every provisional default the engine uses comes from the
# assumption set fl-2026q3.yaml, never from a constant or dataclass default in engine
# code, and that a set lacking one of those keys makes the engine fail loudly.
# Session 04 made them.
import re
from dataclasses import replace
from pathlib import Path

import pytest
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.eligibility import EligibilitySettings
from b2p.envelope import EnvelopeSettings
from b2p.proforma import ProFormaSettings
from b2p.scenario import SETTING_KEYS, default_assumptions, setting_values

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SET = ROOT / "assumptions" / "fl-2026q3.yaml"
BUILDERS = (EligibilitySettings, EnvelopeSettings, ProFormaSettings)


def without(key: str) -> AssumptionSet:
    s = load_assumptions(DEFAULT_SET)
    kept = [a for a in s.assumptions if a.key != key]
    return s.model_copy(update={"assumptions": kept})


def with_value(key: str, value: object) -> AssumptionSet:
    s = load_assumptions(DEFAULT_SET)
    items = [
        a.model_copy(update={"value": value}) if a.key == key else a
        for a in s.assumptions
    ]
    return s.model_copy(update={"assumptions": items})


@pytest.mark.parametrize("key", sorted(SETTING_KEYS))
def test_the_engine_fails_loudly_when_a_setting_key_is_missing(key: str) -> None:
    with pytest.raises(ValueError, match=key):
        setting_values(without(key))


@pytest.mark.parametrize("builder", BUILDERS, ids=lambda b: b.__name__)
def test_settings_built_from_a_set_without_a_key_name_that_key(builder: type) -> None:
    with pytest.raises(ValueError, match="adu_per_lot"):
        builder.from_assumptions(without("adu_per_lot"))


@pytest.mark.parametrize("builder", BUILDERS, ids=lambda b: b.__name__)
def test_settings_have_no_default_values_in_engine_code(builder: type) -> None:
    with pytest.raises(TypeError):
        builder()


def test_every_setting_key_in_the_default_set_is_a_provisional_default() -> None:
    s = load_assumptions(DEFAULT_SET)
    notes = {a.key: a.note or "" for a in s.assumptions}
    cited = {
        a.key
        for a in s.assumptions
        if a.source.kind == "citation" and a.source.verified
    }
    for key in SETTING_KEYS:  # V13 adds the townhouse settings the same way
        if key in cited:  # V29: residential_use_codes cites the FDOR guide instead
            continue
        assert re.search(
            r"provisional default, user to review \((S04|V13|V11e)\)", notes[key]
        ), key


def test_eligibility_settings_take_use_codes_and_minimum_units_from_the_set() -> None:
    cfg = EligibilitySettings.from_assumptions(load_assumptions(DEFAULT_SET))
    assert cfg.base_use_codes["adu"] == ("001",)
    assert cfg.base_use_codes["small_apartments"] == ("000", "001", "002", "008")
    assert cfg.vacant_use_codes == ("000",)
    assert cfg.min_units == {
        "duplex": 2,
        "triplex_fourplex": 3,
        "small_apartments": 5,
        "transit_multifamily": 5,
        "townhouse": 2,
        "single_family_detached": 1,  # V11e WP2b
    }


def test_a_changed_use_code_list_in_the_set_reaches_the_settings() -> None:
    cfg = EligibilitySettings.from_assumptions(with_value("base_use_codes_adu", [1, 2]))
    assert cfg.base_use_codes["adu"] == ("001", "002")


def test_envelope_settings_take_their_values_from_the_set() -> None:
    cfg = EnvelopeSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    assert cfg.max_units["duplex"] == 2.0
    assert cfg.max_units["small_apartments"] == 9.0
    assert cfg.coverage_not_found == 1.0
    assert cfg.stories_not_found == 1.0
    assert cfg.existing_stories == 1.0
    assert cfg.adu_per_lot == 1


def test_a_zero_option_maximum_in_the_set_means_no_option_maximum() -> None:
    cfg = EnvelopeSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    assert cfg.max_units["transit_multifamily"] == float("inf")


def test_a_changed_envelope_value_in_the_set_reaches_the_settings() -> None:
    cfg = EnvelopeSettings.from_assumptions(with_value("coverage_not_found", 0.4))
    assert cfg.coverage_not_found == 0.4


def test_pro_forma_settings_take_their_values_from_the_set() -> None:
    cfg = ProFormaSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    assert cfg.structured_parking == {
        "adu": False,
        "duplex": False,
        "triplex_fourplex": False,
        "small_apartments": True,
        "transit_multifamily": True,
        "townhouse": False,
        "single_family_detached": False,  # V11e WP2b
    }
    assert cfg.parking_not_found == 0.0
    assert cfg.rent_bedrooms is None


def test_the_adu_fee_setting_is_gone() -> None:
    # V13 D-1.20: no default fee lives in the settings or the set.
    cfg = ProFormaSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    assert not hasattr(cfg, "adu_fee_per_unit_usd")


def test_a_use_code_that_is_not_a_whole_number_from_0_to_99_is_refused() -> None:
    with pytest.raises(ValueError, match="base_use_codes_adu"):
        setting_values(with_value("base_use_codes_adu", [1.5]))
    with pytest.raises(ValueError, match="vacant_use_codes"):
        setting_values(with_value("vacant_use_codes", [100]))


def test_a_setting_key_of_the_wrong_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="structured_parking_adu"):
        setting_values(with_value("structured_parking_adu", 1.0))
    with pytest.raises(ValueError, match="adu_per_lot"):
        setting_values(with_value("adu_per_lot", True))
    with pytest.raises(ValueError, match="min_units_duplex"):
        setting_values(with_value("min_units_duplex", [2.0]))


def test_settings_with_an_option_left_out_are_refused() -> None:
    cfg = EnvelopeSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    with pytest.raises(ValueError, match="max_units"):
        replace(cfg, max_units={"duplex": 2.0})
    pf = ProFormaSettings.from_assumptions(load_assumptions(DEFAULT_SET))
    with pytest.raises(ValueError, match="structured_parking"):
        replace(pf, structured_parking={"adu": False})
    el = EligibilitySettings.from_assumptions(load_assumptions(DEFAULT_SET))
    with pytest.raises(ValueError, match="base_use_codes"):
        replace(el, base_use_codes={"adu": ("001",)})


def test_the_default_assumption_set_is_read_from_the_yaml_file() -> None:
    assert default_assumptions() == load_assumptions(DEFAULT_SET)
