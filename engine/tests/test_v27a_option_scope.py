# These tests check the V27a-FIX option scope (LEAD DECISION 2026-11-16, STATUS row
# "V27a scope fix"). s.166.04151(7) and s.125.01055(7) reach "multifamily and
# mixed-use residential" development only, so rules/livelocal.yaml names an allow-list
# of in-scope options (scope.options). Every other option keeps today's rules under
# the bill, labelled "not multifamily per statute text; counsel may differ". The
# parcels come from the synthetic sample store; no number here is real.
import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import pytest
import yaml
from b2p.options import BUILD_OPTIONS
from b2p.pipeline import RUN_OPTIONS, load_scenarios, run_deterministic
from b2p.rules import Scope, load_rules, rules_hash

ROOT = Path(__file__).resolve().parents[2]
LIVELOCAL = ROOT / "rules" / "livelocal.yaml"
IN_SCOPE = ["triplex_fourplex", "small_apartments", "transit_multifamily"]
QUOTE = (
    "A municipality must authorize multifamily and mixed-use residential as "
    "allowable uses"
)


def test_the_live_local_file_names_its_in_scope_options() -> None:
    rf = load_rules(LIVELOCAL)
    assert rf.scope.options == IN_SCOPE
    note = rf.scope.options_note or ""
    assert QUOTE in note
    assert "not multifamily per statute text; counsel may differ" in note
    assert "statute silent; FBC R101.2 treats 3+ units as multiple-family" in note
    assert "detached one- and two-family dwellings and townhouses" in note


@pytest.mark.parametrize(
    ("option", "inside"),
    [
        ("triplex_fourplex", True),
        ("small_apartments", True),
        ("transit_multifamily", True),
        ("duplex", False),
        ("townhouse", False),
        ("adu", False),
        ("single_family_detached", False),  # V11e; not on main yet, out by default
    ],
)
def test_each_option_is_in_or_out_of_the_live_local_scope(
    option: str, inside: bool
) -> None:
    from b2p.pipeline import out_of_scope_options

    rf = load_rules(LIVELOCAL)
    assert (option in (rf.scope.options or [])) is inside
    if option in BUILD_OPTIONS:
        assert (option in out_of_scope_options(rf)) is not inside


def test_the_scope_note_quotes_the_statute_fixture_verbatim() -> None:
    text = (
        ROOT / "engine/tests/fixtures/compiler/statutes/166.04151-2026.txt"
    ).read_text("utf-8")
    assert QUOTE in text


def test_no_rule_changed_and_the_file_hash_is_pinned() -> None:
    # encoding only: the rules list equals L0b; the file hash moves with the scope
    import hashlib

    rf = load_rules(LIVELOCAL)
    rules = [r.model_dump(mode="json") for r in rf.rules]
    digest = hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()
    assert digest == "4bf1b59cba4baf799722e47f94aebdd2e8e7ed5492cc3d70fd2acaefe8fd4ca0"
    assert rules_hash(rf) == PINNED


PINNED = "2bb52501b66b7d6b248062249d1cef43a2bbf18665efe27f34af110343209b24"


def test_a_scope_without_options_dumps_as_before() -> None:
    s = Scope(applies_to="state", jurisdictions=["12"])
    assert "options" not in s.model_dump() and "options_note" not in s.model_dump()
    for name in ("adu-benchmark", "parking-benchmark", "transit-benchmark"):
        assert load_rules(ROOT / "rules" / f"{name}.yaml").scope.options is None


def test_an_unknown_option_in_the_scope_is_refused(tmp_path: Path) -> None:
    data = yaml.safe_load(LIVELOCAL.read_text("utf-8"))
    data["scope"]["options"] = ["small_apartments", "skyscraper"]
    path = tmp_path / "livelocal.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(ValueError, match="skyscraper"):
        load_scenarios([str(path)])


def test_options_note_needs_options() -> None:
    with pytest.raises(ValueError, match="options_note"):
        Scope(applies_to="state", jurisdictions=["12"], options_note="x")


# The probe is a copy of the missing-middle benchmark (its rules change the status of
# every option on the sample), run with and without the allow-list.
PROBE: dict[str, Any] = yaml.safe_load(
    (ROOT / "rules" / "missing-middle-benchmark.yaml").read_text("utf-8")
)
PROBE["id"] = "scope-probe"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    from synth_store import build_sample

    data = build_sample(tmp_path_factory.mktemp("scope") / "data")
    folder = tmp_path_factory.mktemp("rules")
    scoped = dict(PROBE, id="scope-probe-in")
    scoped["scope"] = {**PROBE["scope"], "options": IN_SCOPE, "options_note": "probe"}
    (folder / "scope-probe.yaml").write_text(yaml.safe_dump(PROBE, sort_keys=False))
    (folder / "scope-probe-in.yaml").write_text(yaml.safe_dump(scoped, sort_keys=False))
    out = run_deterministic(
        [11],
        [
            "livelocal",
            str(folder / "scope-probe.yaml"),
            str(folder / "scope-probe-in.yaml"),
        ],
        tmp_path_factory.mktemp("runs"),
        data,
    )
    return {
        "scoped": pq.read_table(out / "scope-probe-in" / "options.parquet"),
        "wide": pq.read_table(out / "scope-probe" / "options.parquet"),
        "today": pq.read_table(out / "today.parquet"),
        "run": json.loads((out / "run.json").read_text()),
    }


def _col(t: Any, name: str) -> np.ndarray:
    return np.asarray(t.column(name).to_pylist(), dtype=object)


def _same(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    nan = np.array(
        [isinstance(x, float) and isinstance(y, float) and x != x and y != y
         for x, y in zip(a, b, strict=True)], dtype=bool,
    )  # fmt: skip
    return (a == b) | nan


def test_out_of_scope_options_get_no_rule_and_equal_today(run: dict[str, Any]) -> None:
    opts, today = run["scoped"], run["today"]
    out = ~np.isin(_col(opts, "option"), IN_SCOPE)
    assert set(_col(opts, "option")[out]) == set(RUN_OPTIONS) - set(IN_SCOPE)
    assert set(_col(opts, "causing_rules")[out]) == {""}
    for bill, now in [
        ("units_bill", "units_today"),
        ("feasible_under_bill", "feasible_today"),
        ("allowed_under_bill", "allowed_today"),
        ("status_bill", "status_today"),
    ]:
        assert _same(_col(opts, bill)[out], _col(opts, now)[out]).all(), bill
    for name in ("cost_total", "parking_spaces", "value", "residual"):
        a, b = _col(opts, name)[out], _col(today, f"{name}_today")[out]
        assert _same(a, b).all(), name


def test_in_scope_options_equal_the_unscoped_run(run: dict[str, Any]) -> None:
    scoped, wide = run["scoped"], run["wide"]
    keep = np.isin(_col(scoped, "option"), IN_SCOPE)
    for name in scoped.schema.names:
        assert _same(_col(scoped, name)[keep], _col(wide, name)[keep]).all(), name
    assert any(r for r in _col(scoped, "causing_rules")[keep])


def test_without_the_allow_list_the_rule_reaches_every_option(
    run: dict[str, Any],
) -> None:
    wide = run["wide"]
    out = ~np.isin(_col(wide, "option"), IN_SCOPE)
    hit = {
        o
        for o, r in zip(
            _col(wide, "option")[out], _col(wide, "causing_rules")[out], strict=True
        )
        if r
    }
    assert hit  # the gap V11e found, on a synthetic rule


def test_run_json_labels_the_option_scope(run: dict[str, Any]) -> None:
    s = next(x for x in run["run"]["scenarios"] if x["id"] == "livelocal")
    assert s["scope"]["options"] == IN_SCOPE
    assert "counsel may differ" in s["scope"]["options_note"]


def test_every_build_option_not_listed_is_out_of_scope() -> None:
    # an allow-list: a new option (V11e single_family_detached) is out by default
    from b2p.pipeline import out_of_scope_options

    rf = load_rules(LIVELOCAL)
    assert out_of_scope_options(rf) == frozenset(BUILD_OPTIONS) - set(IN_SCOPE)
    bench = load_rules(ROOT / "rules" / "adu-benchmark.yaml")
    assert out_of_scope_options(bench) == frozenset()


# ------------------------------------------- lead gaps after the checker (2026-11-16)


def test_a_misspelled_option_is_refused_by_the_model() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="triplex_fourplx"):
        Scope(applies_to="state", jurisdictions=["12"], options=["triplex_fourplx"])


def test_the_schema_lists_the_build_options_as_an_enum() -> None:
    schema = Scope.model_json_schema()
    prop = schema["properties"]["options"]
    items = next(a for a in prop["anyOf"] if a.get("type") == "array")["items"]
    assert items["enum"] == list(BUILD_OPTIONS)


def test_validate_refuses_a_misspelled_option(tmp_path: Path) -> None:
    from b2p import cli

    data = yaml.safe_load(LIVELOCAL.read_text("utf-8"))
    data["scope"]["options"] = ["triplex_fourplx"]
    path = tmp_path / "livelocal.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    assert cli.main(["validate", str(path)]) != 0


@pytest.fixture(scope="module")
def based(
    tmp_path_factory: pytest.TempPathFactory, class_baseline_module: Path
) -> dict[str, Any]:
    # fee basis (benchmark 5) and developer parking (benchmark 4) files with an
    # allow-list: their out-of-scope options must keep plain today on both the
    # scenario's own today and the bill side
    from synth_store import build_sample

    data = build_sample(tmp_path_factory.mktemp("based") / "data")
    folder = tmp_path_factory.mktemp("rules")
    names = []
    for src in ("fees-benchmark",):
        raw = yaml.safe_load((ROOT / "rules" / f"{src}.yaml").read_text("utf-8"))
        raw["id"] = f"{src}-scoped"
        raw["scope"] = {**raw["scope"], "options": ["small_apartments"]}
        path = folder / f"{src}-scoped.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False))
        names.append(str(path))
    out = run_deterministic([11], names, tmp_path_factory.mktemp("runs"), data)
    return {"out": out}


@pytest.mark.parametrize("sid", ["fees-benchmark-scoped"])
def test_out_of_scope_rows_keep_plain_today_with_a_basis_or_r_dev(
    based: dict[str, Any], sid: str
) -> None:
    out = based["out"]
    opts = pq.read_table(out / sid / "options.parquet")
    plain = pq.read_table(out / "today.parquet")
    own_path = out / sid / "today.parquet"
    own = pq.read_table(own_path) if own_path.is_file() else plain
    keep = ~np.isin(_col(opts, "option"), ["small_apartments"])
    # the fixture baseline makes options buildable, so prices are not all empty
    assert (np.asarray(_col(plain, "units_today")[keep], float) > 0).any()
    assert set(_col(opts, "causing_rules")[keep]) == {""}
    for name in ("cost_total", "cost_fees", "parking_spaces", "value", "residual"):
        bill = _col(opts, name)[keep]
        assert _same(bill, _col(own, f"{name}_today")[keep]).all(), (sid, name)
        assert _same(bill, _col(plain, f"{name}_today")[keep]).all(), (sid, name)


def test_scope_options_with_developer_parking_is_refused(tmp_path: Path) -> None:
    # the draws (b2p.histograms) re-price r_dev for every option from rdev.json, so
    # an out-of-scope option would take it: refused at load, never wrong output
    raw = yaml.safe_load((ROOT / "rules" / "parking-benchmark.yaml").read_text("utf-8"))
    raw["id"] = "parking-scoped"
    raw["scope"] = {**raw["scope"], "options": ["small_apartments"]}
    path = tmp_path / "parking-scoped.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ValueError, match="developer_parking is not supported"):
        load_scenarios([str(path)])
