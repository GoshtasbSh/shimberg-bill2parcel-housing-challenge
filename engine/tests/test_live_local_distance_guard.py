# These tests guard the Live Local transit parking rules (D-1.29; rules/livelocal.yaml
# r005, r006, r019, r020): they must read the walking-network columns named by
# b2p.transit_classes.LIVE_LOCAL_DISTANCE_COLUMNS, never transit_dist_m, which keeps
# the pre-V22 straight-line rule for the benchmark scenarios. No engine path consumes
# those rules yet (V27a wires them), so the tests fail as soon as one maps them to the
# straight-line columns. Session V22 (fix round) made them; they read repo files only.
import re
from pathlib import Path

import yaml
from b2p import runnames, transit_classes
from b2p.parcels_view import CLASS_COLUMNS

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine" / "b2p"
STRAIGHT = ("transit_dist_m", "transit_within_1mi")
LIVE_LOCAL = re.compile(
    r"livelocal|live[_ ]local|parking_cut|parking_reduction|\br0(05|06|19|20)\b",
    re.IGNORECASE,
)


def test_every_live_local_distance_column_is_a_walk_column_of_the_view() -> None:
    walk = {c for c, _ in CLASS_COLUMNS}
    for rule, columns in transit_classes.LIVE_LOCAL_DISTANCE_COLUMNS.items():
        assert set(columns) <= walk, rule
        assert not set(columns) & set(STRAIGHT), rule
    assert set(transit_classes.LIVE_LOCAL_HUB_SENSITIVITY) <= walk


def test_the_mapping_covers_the_transit_distance_rules_by_their_clause() -> None:
    rules = yaml.safe_load((ROOT / "rules" / "livelocal.yaml").read_text("utf-8"))
    by_id = {r["id"]: r for r in rules["rules"]}
    for rule, (dist, flag) in transit_classes.LIVE_LOCAL_DISTANCE_COLUMNS.items():
        found = by_id[rule]
        # V19 WP3 (D-1.27): the rule writes parking_cut_transit_m and reads the
        # mapped walking-distance column
        assert found["field"] == "parking_cut_transit_m", rule
        assert found["distance_column"] == dist, rule
        clause = found["citation"]["clause"]
        if clause.endswith("(7)(f)1.a."):  # a transit stop, one-quarter mile
            assert (dist, flag) == ("walk_dist_m", "transit_stop_quarter_mi"), rule
        else:  # a major transportation hub, one-half mile
            assert clause.endswith("(7)(f)1.b."), rule
            assert (dist, flag) == ("hub_dist_m", "hub_half_mi"), rule


def test_no_engine_module_maps_live_local_rules_to_the_straight_line_columns() -> None:
    bad = []
    for path in sorted(ENGINE.rglob("*")):
        if path.suffix not in {".py", ".sql", ".yaml"} or path.name == (
            "transit_classes.py"  # holds the mapping and names the columns it avoids
        ):
            continue
        text = path.read_text(encoding="utf-8")
        if LIVE_LOCAL.search(text) and any(c in text for c in STRAIGHT):
            bad.append(path.relative_to(ROOT).as_posix())
    assert bad == [], (
        "a module names Live Local and the straight-line transit columns; read "
        "transit_classes.LIVE_LOCAL_DISTANCE_COLUMNS instead"
    )


def test_no_live_local_scenario_runs_through_the_straight_line_envelope() -> None:
    # envelope.transit_multifamily reads transit_dist_m (benchmark 3, pre-V22 rule).
    # A Live Local scenario added to the run set must not reach it unchanged: V27a
    # routes Live Local through LIVE_LOCAL_DISTANCE_COLUMNS and updates this guard.
    assert '_column(parcels, "transit_dist_m")' in (ENGINE / "envelope.py").read_text(
        encoding="utf-8"
    )
    assert not [s for s in runnames.DEFAULT_SCENARIOS if LIVE_LOCAL.search(s)]
