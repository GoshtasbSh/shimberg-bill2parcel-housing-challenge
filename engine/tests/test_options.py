# These tests check the option registry (b2p.options, ARCH-9): every option list in the
# engine derives from it, no second hard-coded option tuple remains, and the townhouse
# option carries its BPS class map and labels. Session V13 made them.
import re
from pathlib import Path

import pytest
from b2p import draws, eligibility, envelope, pipeline, proforma, scenario, simulate
from b2p.options import (
    ALL_OPTIONS,
    BPS_CLASSES,
    BUILD_OPTIONS,
    COST_GROUPS,
    R_DEV_CLASSES,
    REGISTRY,
    UNIT_OPTIONS,
    spec,
)

ENGINE = Path(__file__).resolve().parents[1] / "b2p"


def test_townhouse_is_in_the_registry_with_its_class_map() -> None:
    t = spec("townhouse")
    assert t.bps_class == "1-unit"  # Census BPS: townhouses count as 1-unit
    assert t.cost_group == "classes_1_4"
    assert t.r_dev_class == "1-unit and townhouse"
    assert t.valuation == "for_sale" and "V14a" in t.valuation_note  # D-1.44
    assert t.fee_housing_type is None and "NOT FOUND" in t.fee_type_note


def test_every_option_maps_class_fee_type_valuation_r_dev_and_cost_group() -> None:
    want = {
        "adu": (None, "ADU", "adu"),
        "duplex": ("2-units", "2", "classes_1_4"),
        "triplex_fourplex": ("3-4 units", "3-4", "classes_1_4"),
        "small_apartments": ("5+ units", "5+", "class_5plus"),
        "transit_multifamily": ("5+ units", "5+", "class_5plus"),
        "townhouse": ("1-unit", "1-unit and townhouse", "classes_1_4"),
        # V11e WP2b (D-1.13): the detached house, same 1-unit class as the townhouse
        "single_family_detached": ("1-unit", "1-unit and townhouse", "classes_1_4"),
    }
    assert {
        o.name: (o.bps_class, o.r_dev_class, o.cost_group) for o in REGISTRY
    } == want
    for o in REGISTRY:
        # V14a D-1.44: the 1-unit class options are for-sale, the rest rent cap.
        assert o.valuation == ("for_sale" if o.bps_class == "1-unit" else "rent_cap")
        assert o.fee_housing_type is not None or o.fee_type_note.startswith("NOT FOUND")
        assert o.r_dev_class in R_DEV_CLASSES and o.cost_group in COST_GROUPS
        assert o.bps_class is None or o.bps_class in BPS_CLASSES


def test_every_option_consumer_reads_the_registry() -> None:
    assert proforma.PRO_FORMA_OPTIONS is BUILD_OPTIONS
    assert eligibility.OPTIONS is ALL_OPTIONS
    assert pipeline.RUN_OPTIONS == BUILD_OPTIONS
    assert scenario.SETTING_OPTIONS is BUILD_OPTIONS
    assert tuple(draws.LAG_KEYS) == BUILD_OPTIONS
    assert simulate.OPTIONS == BUILD_OPTIONS
    assert tuple(eligibility.UNIT_CAP_FIELDS) == UNIT_OPTIONS
    assert envelope.UNIT_OPTIONS == UNIT_OPTIONS


def test_no_hard_coded_option_list_remains_in_engine_code() -> None:
    """A literal that lists two or more option names in a row is a second list."""
    names = "|".join(re.escape(f'"{o}"') for o in BUILD_OPTIONS)
    pair = re.compile(rf"({names})\s*,\s*({names})")
    hits = [
        f"{path.name}:{n}"
        for path in sorted(ENGINE.rglob("*.py"))
        if path.name != "options.py"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pair.search(line)
    ]
    multi = re.compile(rf"^\s*({names}),?\s*(#.*)?$")
    for path in sorted(ENGINE.rglob("*.py")):
        if path.name == "options.py":
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        for n in range(len(lines) - 1):
            if multi.match(lines[n]) and multi.match(lines[n + 1]):
                hits.append(f"{path.name}:{n + 1}")
    assert hits == []


@pytest.mark.parametrize("name", ["keep", "nope"])
def test_unknown_option_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match="registry"):
        spec(name)
