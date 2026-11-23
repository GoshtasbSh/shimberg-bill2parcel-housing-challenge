# These tests check B11b (Session V27a): today's law (ch. 2026-179, CS/CS/HB 1389,
# effective 2026-07-01, D-1.30) is the forecast "today" rules and the Live Local bill
# scenario; the parking-cut rules read the V22 walking-distance columns in a real run
# (D-1.27); a run refuses while rules/livelocal.yaml is pending; and the bill-side
# preemption of a local per-building unit limit (s.166.04151(7)(b) and s.125.01055
# (7)(b), the density floor) on the land the density rule covers. Every parcel and
# baseline number here is a synthetic fixture, never a real value.
import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import yaml
from b2p import dated_rules
from b2p.reftables import RefRow, RefTable
from b2p.rules import Rule, load_rules, read_yaml
from b2p.scenario import BaselineTable, resolve, rule_parcel_columns
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
LIVELOCAL = ROOT / "rules" / "livelocal.yaml"


def _rule(**kw: Any) -> Rule:
    base: dict[str, Any] = {
        "id": "t1",
        "kind": "principle",
        "field": "max_density_du_per_acre",
        "value": None,
        "unit": "du per acre",
        "op": "reference",
        "reference": "dens",
        "citation": {"clause": "166.04151(7)(b)"},
        "confidence": 1.0,
        "status": "approved",
    }
    base.update(kw)
    return Rule.model_validate(base)


def _rules_file(*rules: Rule) -> Any:
    from b2p.rules import RulesFile

    return RulesFile.model_validate(
        {
            "id": "t",
            "title": "t",
            "version": "0.0.1",
            "changelog": [{"version": "0.0.1", "date": "2026-11-15", "note": "t"}],
            "source": {"kind": "synthetic", "status": "synthetic"},
            "scope": {"applies_to": "state", "jurisdictions": ["12"]},
            "scenario_type": "bill",
            "baseline": "local_zoning",
            "rules": [r.model_dump() for r in rules],
        }
    )


def _parcels(classes: list[str], **cols: list[Any]) -> pa.Table:
    n = len(classes)
    data: dict[str, Any] = {
        "parcel_id": [f"P{i}" for i in range(n)],
        "use_code": ["001"] * n,
        "zoning_class": classes,
        "co_no": [11] * n,
        "place_geoid": pa.array(["1225175"] * n, pa.string()),
    }
    data.update(cols)
    return pa.table(data)


# ---------------------------------------------------------------- D-1.30 rule tests


def test_today_law_effective_date_is_the_ch_2026_179_date() -> None:
    # D-1.30: livelocal.yaml:51 effective_date null -> 2026-07-01, the s. 13 date of
    # ch. 2026-179 (laws.flrules.org/2026/179 p. 11) recorded in the session-law file
    rf = load_rules(LIVELOCAL)
    laws = read_yaml(ROOT / "rules" / "livelocal-session-laws.yaml")
    law = next(x for x in laws["laws"] if x["id"] == "ch2026-179")
    assert str(rf.source.effective_date) == law["effective"] == "2026-07-01"
    assert rf.source.session_year == 2026
    start = next(s for s, _, v in dated_rules.segments() if v == "hb1389")
    assert start == dt.date(2026, 7, 1)


def test_the_file_header_no_longer_says_every_rule_is_pending() -> None:
    # V19 LOW: the header comment said every rule is pending; L0b approved them
    head = LIVELOCAL.read_text("utf-8").split("\nid: livelocal", 1)[0]
    assert "pending until" not in head
    assert "approved" in head


@pytest.mark.parametrize(
    ("day", "want"),
    [
        (dt.date(2026, 6, 30), "livelocal-sb1730-2025"),
        (dt.date(2026, 7, 1), "livelocal"),
        (dt.date(2027, 1, 1), "livelocal"),
        (dt.date(2033, 9, 30), "livelocal"),
    ],
)
def test_forecast_today_is_the_law_in_force_on_the_day(day: dt.date, want: str) -> None:
    assert dated_rules.forecast_file(day) == want


def test_forecast_today_refuses_on_and_after_the_sunset_date() -> None:
    # (7)(p) "expires October 1, 2033" (r060/r091): what applies after is not modelled
    with pytest.raises(ValueError, match="2033-10-01"):
        dated_rules.forecast_file(dt.date(2033, 10, 1))


def test_forecast_today_reads_the_approved_file() -> None:
    rf = dated_rules.forecast_rules(dt.date(2027, 3, 1))
    assert rf.id == "livelocal"
    assert all(r.status in ("approved", "rejected") for r in rf.rules)


def test_forecast_today_refuses_while_livelocal_is_pending(tmp_path: Path) -> None:
    data = yaml.safe_load(LIVELOCAL.read_text("utf-8"))
    first = next(r for r in data["rules"] if r["status"] == "approved")
    first["status"] = "pending"
    (tmp_path / "livelocal.yaml").write_text(yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(ValueError, match=f"rule {first['id']} is pending review"):
        dated_rules.forecast_rules(dt.date(2027, 3, 1), rules_dir=tmp_path)


def test_the_live_local_scenario_loads_and_a_pending_copy_is_refused(
    tmp_path: Path,
) -> None:
    from b2p.pipeline import load_scenarios

    assert [rf.id for rf in load_scenarios(["livelocal"])] == ["livelocal"]
    data = yaml.safe_load(LIVELOCAL.read_text("utf-8"))
    data["rules"][0]["status"] = "pending"
    path = tmp_path / "livelocal.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(ValueError, match="is not runnable"):
        load_scenarios([str(path)])


# ------------------------------------------------- D-1.27 transit columns in a run


def test_the_scenario_names_the_walk_columns_its_parking_rules_read() -> None:
    rf = load_rules(LIVELOCAL)
    assert rule_parcel_columns(rf) == ("hub_dist_m", "walk_dist_m")
    for name in ("adu-benchmark", "parking-benchmark", "transit-benchmark"):
        assert rule_parcel_columns(load_rules(ROOT / "rules" / f"{name}.yaml")) == ()


def test_a_pending_or_rejected_parking_rule_reads_no_column() -> None:
    stop = {
        "field": "parking_cut_transit_m",
        "value": 402.336,
        "unit": "m",
        "op": "set",
        "reference": None,
        "distance_column": "walk_dist_m",
        "kind": "parameter",
    }
    assert rule_parcel_columns(_rules_file(_rule(**stop, status="rejected"))) == ()
    assert rule_parcel_columns(_rules_file(_rule(**stop))) == ("walk_dist_m",)


def test_read_with_rule_columns_keeps_the_parcel_rows_and_order(
    tmp_path: Path,
) -> None:
    from b2p.pipeline import read_parcels_and_lock
    from synth_store import build_sample

    data = build_sample(tmp_path / "data")
    plain, sha = read_parcels_and_lock(data, [11])
    wide, sha2 = read_parcels_and_lock(data, [11], extra=("walk_dist_m", "hub_dist_m"))
    assert sha == sha2
    assert wide.column_names[-2:] == ["walk_dist_m", "hub_dist_m"]
    assert wide.drop_columns(["walk_dist_m", "hub_dist_m"]).equals(plain)


def test_read_refuses_a_column_that_is_not_a_rule_column(tmp_path: Path) -> None:
    from b2p.pipeline import read_parcels_and_lock

    with pytest.raises(ValueError, match="not a rule parcel column"):
        read_parcels_and_lock(tmp_path, [11], extra=("parcel_id; DROP TABLE x",))


def test_a_live_local_run_cuts_parking_from_the_walk_column(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the consumer test V22 asked for: a real run reads walk_dist_m and the cut lands
    from b2p import pipeline

    seen: dict[str, Any] = {}
    real = pipeline.resolve

    def spy(rf: Any, baseline: Any, parcels: pa.Table, *a: Any, **k: Any) -> Any:
        out = real(rf, baseline, parcels, *a, **k)
        if rf is not None:
            seen[rf.id] = (parcels.column_names, dict(out.missing_columns))
        return out

    monkeypatch.setattr(pipeline, "resolve", spy)
    from synth_store import build_sample

    data = build_sample(tmp_path / "data")
    pipeline.run_deterministic([11], ["livelocal", "adu-benchmark"], tmp_path, data)
    names, missing = seen["livelocal"]
    assert {"walk_dist_m", "hub_dist_m"} <= set(names)
    # the transit rules read their columns; only the unbuilt 600 ft column is missing
    # V26-sobol (D-1.27): every TOD rule the missing column blocks is named.
    assert set(missing) <= {"r008", "r095", "r009", "r023", "r011", "r026"}
    assert not {"r005", "r006", "r019", "r020"} & set(missing)
    # a non-Live-Local scenario reads exactly the columns it read before
    assert "walk_dist_m" not in seen["adu-benchmark"][0]


# ------------------------------------------- preemption of a per-building unit limit


def _u2(*use_codes: str) -> tuple[BaselineTable, pa.Table]:
    # the real Gainesville U2 row (V11d: per_building_max 4, Table V-1 quote)
    from b2p.scenario import load_baseline
    from test_per_lot_cap import coded

    t = load_baseline(ROOT / "assumptions" / "baseline-zoning.yaml")
    table = coded(
        *(
            {
                "zoning_class": "multifamily",
                "place_geoid": "1225175",
                "zoning_code": "0103U2",
                "use_code": u,
            }
            for u in use_codes
        )
    )
    return t, table


def _dens() -> RefTable:
    rows = (RefRow(jurisdiction="1225175", value=100.0, value_2023_07_01=None),)
    return RefTable(
        id="dens", unit="du per acre", field="max_density_du_per_acre", rows=rows
    )


ON_008 = {"use_codes": ["008"], "zoning_classes": ["multifamily"]}


def test_the_density_floor_lifts_the_per_building_limit_on_its_land() -> None:
    # (7)(b): "may not restrict the density ... below the highest currently allowed";
    # a local units-per-building count must not cap a Live Local project there
    t, p = _u2("008", "001")
    rf = _rules_file(_rule(narrowing=ON_008))
    r = resolve(rf, t, p, references={"dens": _dens()})
    assert r.today["max_units_per_building"].tolist() == [4.0, 4.0]
    got = r.bill["max_units_per_building"]
    assert np.isnan(got[0]) and got[1] == 4.0  # use code 001 is not covered
    assert r.causing_rules["max_units_per_building"] == ["t1"]


def test_a_density_rule_with_op_set_keeps_the_per_building_limit() -> None:
    # 0 change: a benchmark that sets a density value is no Live Local preemption
    t, p = _u2("008")
    rf = _rules_file(_rule(op="set", value=50.0, reference=None))
    r = resolve(rf, t, p)
    assert r.bill["max_units_per_building"].tolist() == [4.0]
    assert "max_units_per_building" not in r.causing_rules


def test_a_density_rule_without_its_table_lifts_nothing() -> None:
    t, p = _u2("008")
    r = resolve(_rules_file(_rule()), t, p)
    assert r.bill["max_units_per_building"].tolist() == [4.0]


def test_the_preempted_limit_no_longer_refuses_a_multi_unit_option() -> None:
    from b2p.eligibility import eligibility
    from test_not_found_missing import switched

    t, p = _u2("008")
    r = resolve(_rules_file(_rule()), t, p, references={"dens": _dens()})
    today = eligibility(r, p, "today", switched(True))["small_apartments"]
    bill = eligibility(r, p, "bill", switched(True))["small_apartments"]
    assert today.status[0] == "not_allowed"
    assert "at most 4 units per building" in today.reason[0]
    assert "units per building" not in str(bill.reason[0])


# ------------------------------------------------------------------- V19 LOW fixes


@pytest.mark.parametrize(
    "kw",
    [
        {"reference": "../../etc/passwd"},
        {"reference": "Dens Table"},
        {"lookup_table": "sub/dir"},
        {"lookup_table": ""},
    ],
)
def test_a_table_name_must_be_a_slug(kw: dict[str, Any]) -> None:
    # V19 LOW: rules_dir / f"{reference}.yaml" took any string as a path
    with pytest.raises(ValidationError):
        _rule(**kw)


def test_every_table_name_in_the_rules_files_is_a_slug() -> None:
    for path in sorted((ROOT / "rules").glob("*.yaml")):
        data = yaml.safe_load(path.read_text("utf-8"))
        if not isinstance(data, dict) or "rules" not in data:
            continue
        load_rules(path)  # validates every reference and lookup_table


def test_no_rule_changed_since_the_l0b_approval() -> None:
    # wire only the approved file: the rules list equals L0b (main c07c711, 0.5.0)
    import hashlib
    import json

    rules = [r.model_dump(mode="json") for r in load_rules(LIVELOCAL).rules]
    digest = hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()
    assert digest == "4bf1b59cba4baf799722e47f94aebdd2e8e7ed5492cc3d70fd2acaefe8fd4ca0"
