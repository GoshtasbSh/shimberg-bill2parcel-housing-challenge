# These tests check that the V11e WP3-rest values are edited in the rules file, not
# in Python (team lead, relayed 2026-11-16: "write in a way that be easy to modify
# and edit"): Gainesville Sec. 30-4.8 (100 ft, 2-4 units per building, 3 stories and
# 36 ft, the neighbour districts) and the feet-per-story estimate (10 ft, 12 ft
# sensitivity) live in layers/zoning-rules/rules.yaml, reach
# assumptions/baseline-zoning.yaml, and an edit there changes the result. Session
# V11e made them; the edited tables are synthetic copies.
import copy
import datetime as dt
from typing import Any

import numpy as np
import pyarrow as pa
from b2p import baseline_build, parcels, scenario
from b2p.baseline_build import RULES, stories
from b2p.rules import read_yaml
from b2p.scenario import BaselineTable, resolve
from test_per_lot_cap import _code_table, _u6, coded, zr

GNV = "https://library.municode.com/fl/gainesville/codes/code_of_ordinances?nodeId=PTIICOOR_CH30LADECO_ARTIVZO_DIV1GE_S30-4.8DECO"


def test_the_rules_file_holds_every_value_with_its_source() -> None:
    raw: Any = read_yaml(RULES)
    (c,) = raw["compatibility"]
    assert c["jurisdiction"] == "0103"
    assert c["neighbour_codes"] == ["SF", "U1"]
    assert (c["distance_ft"], c["units_per_building_max"]) == (100, 4)
    assert (c["stories_max"], c["height_ft_max"]) == (3, 36)
    assert c["url"] == GNV and "within 100 feet" in c["quote"]
    s = raw["story_height_ft"]
    assert (s["value"], s["sensitivity"], s["kind"]) == (10, 12, "estimate")
    assert "assumed" in s["note"]


def test_no_python_constant_holds_them() -> None:
    for name in ("COMPAT_DISTANCE_M", "COMPAT_NEIGHBOURS", "COMPAT_JURISDICTION"):
        assert not hasattr(parcels, name), name
    for name in ("COMPAT_UNITS_PER_BUILDING", "COMPAT_STORIES"):
        assert not hasattr(scenario, name), name
    for name in ("FEET_PER_STORY", "FEET_PER_STORY_SENSITIVITY"):
        assert not hasattr(baseline_build, name), name


def _rule(value: str) -> Any:
    return zr.Rule.model_validate(
        {
            "status": "cited",
            "value": value,
            "number": None,
            "unit": "ft",
            "section": "Table 1 (synthetic)",
            "url": "https://example.org/x",
            "access_date": dt.date(2026, 11, 16),
        }  # fmt: skip
    )


def test_an_edited_story_height_changes_the_stories() -> None:
    assert stories(_rule("35"), "x", story=(10.0, 12.0))["value"] == 3.0
    assert stories(_rule("35"), "x", story=(12.0, 14.0))["value"] == 2.0
    assert stories(_rule("35"), "x")["value"] is None  # no estimate given: unread


def test_the_baseline_carries_the_rule_and_an_edit_moves_the_flag() -> None:
    base = scenario.load_baseline(baseline_build.OUT)
    (rule,) = base.compatibility
    assert rule.distance_ft == 100.0 and rule.units_per_building_max == 4.0
    t = _code_table([_u6()])
    data = t.model_dump(mode="json")
    data["compatibility"] = [rule.model_dump(mode="json") | {"jurisdiction": "11-A"}]
    t = BaselineTable.model_validate(data)
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6",
         "use_code": "001", "living_area": 1200},
    )  # fmt: skip
    table = table.append_column("compat_dist_m", pa.array([20.0], pa.float64()))
    near = resolve(None, t, table).today
    assert near["max_units_per_building"][0] == 4.0
    edited = copy.deepcopy(data)
    edited["compatibility"][0]["distance_ft"] = 50.0  # 15.24 m < 20 m: not near
    far = resolve(None, BaselineTable.model_validate(edited), table).today
    assert np.isnan(far["max_units_per_building"][0])


def test_a_distance_beyond_the_store_search_bound_is_refused() -> None:
    # The store keeps distances only up to parcels.COMPAT_SEARCH_M (a speed bound);
    # a rule asking for more would undercount silently, so it is refused.
    import pytest

    base = scenario.load_baseline(baseline_build.OUT)
    data = base.model_dump(mode="json")
    bound_ft = parcels.COMPAT_SEARCH_M / scenario.FT_TO_M
    data["compatibility"][0]["distance_ft"] = bound_ft + 1.0
    with pytest.raises(ValueError, match="compat_dist_m search bound"):
        BaselineTable.model_validate(data)
    data["compatibility"][0]["distance_ft"] = bound_ft - 1.0
    BaselineTable.model_validate(data)


def test_the_store_records_its_search_bound(tmp_path: Any) -> None:
    import pyarrow.parquet as pq
    from b2p.store import build_store
    from synth_parcels import write_new_layers
    from synth_store import (
        CITY_A,
        CITY_B,
        write_attributes,
        write_counties,
        write_places,
        write_polygons,
    )

    data = tmp_path / "data"
    write_polygons(data)
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_counties(data)
    write_new_layers(data)
    build_store(data)
    parts = sorted((data / "store" / "parcel_joins").glob("co_no=*/part.parquet"))
    assert parts
    part = parts[0]
    meta = pq.read_schema(part).metadata or {}
    assert float(meta[b"compat_search_m"]) == parcels.COMPAT_SEARCH_M
