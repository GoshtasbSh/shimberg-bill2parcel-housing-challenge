# These tests check Gainesville Sec. 30-4.8 development compatibility (V11e WP3 rest,
# lead decision "V11e WP3 rest", 2026-11-16): the store keeps each Gainesville lot's
# edge-to-edge distance to the nearest parcel of a neighbour district (SF, U1), and a
# lot within the rule's distance takes, today, multi-family only in the small-scale
# form (D.1: "Multi-family, small-scale (2-4 units per building)") and at most 3
# stories (C: "3 stories and 36'"); the numbers come from the baseline's rule
# (layers/zoning-rules/rules.yaml). Session V11e made them; shapes and lots are
# synthetic.
from typing import Any

import numpy as np
import pyarrow as pa
import shapely
from b2p.baseline_build import OUT
from b2p.eligibility import eligibility
from b2p.parcels import COMPAT_FIELD, compat_distance_m
from b2p.scenario import BaselineTable, load_baseline, resolve
from test_not_found_missing import switched
from test_per_lot_cap import _code_table, _u6, coded

RULES = [("0103", ("SF", "U1"))]


def _square(x: float, size: float = 30.0) -> Any:
    return shapely.box(x, 0.0, x + size, size).wkb


def test_the_store_keeps_the_edge_to_edge_distance_to_the_nearest_neighbour() -> None:
    wkb = np.array(
        [_square(0.0), _square(50.0), _square(100.0), _square(45.0), None,
         _square(160.0)], dtype=object,
    )  # fmt: skip
    codes = ["0103SF", "0103RMF8", "0103RMF8", "0100R-2", "0103U9", "0103SF"]
    got = compat_distance_m(wkb, 1.0, codes, RULES)
    # 50 is 20 m from the SF square at 0; 100 is 30 m from the SF square at 160.
    # SF lots, lots of another jurisdiction (0100) and lots without a shape: NaN.
    assert np.isnan(got[[0, 3, 4, 5]]).all()
    assert got[1] == 20.0 and got[2] == 30.0
    feet = np.array([_square(0.0), _square(125.0)], dtype=object)
    assert compat_distance_m(feet, 0.3048, ["0103SF", "0103U9"], RULES)[1] == (
        95.0 * 0.3048
    )
    assert np.isnan(compat_distance_m(wkb, 1.0, codes, [])).all()  # no rule


def _table() -> BaselineTable:
    (rule,) = load_baseline(OUT).compatibility
    data = _code_table([_u6()]).model_dump(mode="json")
    data["compatibility"] = [rule.model_dump(mode="json") | {"jurisdiction": "11-A"}]
    return BaselineTable.model_validate(data)


def _run(dist: float | None, table: BaselineTable | None = None) -> Any:
    parcels = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6",
         "use_code": "001", "living_area": 1200},
    )  # fmt: skip
    if dist is not None:
        parcels = parcels.append_column(COMPAT_FIELD, pa.array([dist], pa.float64()))
    r = resolve(None, table or _table(), parcels)
    return r, eligibility(r, parcels, "today", switched(True))


def test_a_lot_within_100_ft_takes_small_scale_multi_family_and_three_stories() -> None:
    r, e = _run(20.0)  # 20 m <= 30.48 m
    assert r.today["max_units_per_building"][0] == 4.0
    for name in ("height_max_stories", "mm_max_stories", "transit_max_stories"):
        assert r.today[name][0] <= 3.0, name
    assert e["small_apartments"].status[0] == "not_allowed"
    assert e["small_apartments"].reason[0] == (
        "Sec. 30-4.8 D.1 and C; Sec. 30-4.12 Table V-1; Sec. 30-4.16 Table V-4; "
        "Sec. 30-4.1: within 100 ft of SF or U1 multi-family is at most 4 units per "
        "building today; small_apartments needs 5"
    )
    assert "per building" not in e["triplex_fourplex"].reason[0]


def test_a_lot_farther_or_an_old_store_is_unchanged() -> None:
    far, _ = _run(31.0)
    old, _ = _run(None)
    plain, _ = _run(None, _code_table([_u6()]))
    for name in ("max_units_per_building", "height_max_stories"):
        assert np.array_equal(far.today[name], plain.today[name], equal_nan=True)
        assert np.array_equal(old.today[name], plain.today[name], equal_nan=True)
