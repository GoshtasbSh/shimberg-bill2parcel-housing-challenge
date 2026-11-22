# These tests check the deterministic pipeline and the b2p run command on the clearly
# synthetic store sample: the files it writes, that a rerun gives the same bytes, and
# the step timings it logs. Session 04 made them; every layer is synthetic.
import json
import logging
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import b2p.pipeline as b2p_pipeline
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from b2p.assumptions import load_assumptions
from b2p.cli import main
from b2p.eligibility import eligibility, settings_for
from b2p.options import BUILD_OPTIONS
from b2p.pipeline import (
    COLUMNS,
    DEFAULT_SCENARIOS,
    TODAY_COLUMNS,
    RunSettings,
    _keys,
    _rules_column,
    git_commit,
    read_parcels,
    run_deterministic,
    table_hash,
)
from b2p.proforma import default_settings
from b2p.rules import load_rules
from b2p.scenario import load_baseline, pro_forma_params, resolve
from b2p.store import build_store
from synth_parcels import write_new_layers
from synth_store import CITY_A, CITY_B, write_attributes, write_places, write_polygons

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ["adu-benchmark", "missing-middle-benchmark"]
NON_KEEP = tuple(o for o in BUILD_OPTIONS if o != "transit_multifamily")
BRIEF_COLUMNS = (
    "allowed_today",
    "allowed_under_bill",
    "status_today",
    "status_bill",
    "reason",
    "units_today",
    "units_bill",
    "cost_hard_soft",
    "cost_fees",
    "cost_parking",
    "cost_review",
    "insurance",
    "cost_total",
    "value",
    "residual",
    "threshold",
    "feasible_today",
    "feasible_under_bill",
    "breakeven_cost_multiplier",
    "breakeven_rent_multiplier",
    "clip_flag_cost",
    "clip_flag_rent",
    "proxy_flag",
    "missing",
    "causing_rules",
)


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    """V12: runs here read the per-class test baseline (conftest)."""
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sample") / "data"
    write_polygons(folder)
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    build_store(folder)
    return folder


@pytest.fixture(scope="module")
def run(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("runs")
    return run_deterministic([11], SCENARIOS, out, data)


def options(run: Path, scenario: str = "missing-middle-benchmark") -> pa.Table:
    return pq.read_table(run / scenario / "options.parquet")


def run_json(run: Path) -> dict[str, Any]:
    loaded = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_pipeline_writes_options_and_funnel_for_each_scenario_on_the_synthetic_sample(
    run: Path,
) -> None:
    for scenario in SCENARIOS:
        table = options(run, scenario)
        assert table.num_rows == 40 * len(BUILD_OPTIONS)  # 40 county 11 parcels
        assert set(BRIEF_COLUMNS) <= set(table.column_names)
        funnel = json.loads((run / scenario / "funnel.json").read_text("utf-8"))
        names = [s["name"] for s in funnel["bill"]["all"]]
        assert names[0] == "all parcels" and names[-1] == "no estimate"
        assert set(funnel["bill"]["by_option"]) == {*NON_KEEP, "transit_multifamily"}
        assert "today" in funnel


def test_pipeline_output_is_byte_identical_on_rerun(data: Path, tmp_path: Path) -> None:
    first = run_deterministic([11], ["missing-middle-benchmark"], tmp_path / "a", data)
    second = run_deterministic([11], ["missing-middle-benchmark"], tmp_path / "b", data)
    assert first != second and first.name == second.name  # V04: named by run hash
    for name in ("options.parquet", "funnel.json"):
        a = (first / "missing-middle-benchmark" / name).read_bytes()
        b = (second / "missing-middle-benchmark" / name).read_bytes()
        assert a == b
    assert (first / "today.parquet").read_bytes() == (
        second / "today.parquet"
    ).read_bytes()


def test_a_rerun_into_the_same_folder_reuses_it(data: Path, tmp_path: Path) -> None:
    """V04: the folder is the run hash, so the same run again finds it there and,
    once verified (b2p.reuse), returns it (ARCH-4 FA2'); nothing is written."""
    first = run_deterministic([11], ["adu-benchmark"], tmp_path, data)
    before = sorted(p.name for p in tmp_path.iterdir())
    assert run_deterministic([11], ["adu-benchmark"], tmp_path, data) == first
    assert sorted(p.name for p in tmp_path.iterdir()) == before == [first.name]


def test_parcel_id_dictionary_has_no_duplicate_ids_when_two_counties_share_an_id(
    data: Path, tmp_path: Path
) -> None:
    # Parcel id 00042 is in county 11 and in county 12 (synthetic sample).
    folder = run_deterministic([11, 12], ["fees-benchmark"], tmp_path, data)
    column = pq.read_table(folder / "fees-benchmark" / "options.parquet")
    ids = read_parcels(data, [11, 12]).column("parcel_id")
    assert len(pc.unique(ids)) < len(ids)
    written = _keys(read_parcels(data, [11, 12]))["parcel_id"]
    assert len(pc.unique(written.dictionary)) == len(written.dictionary)
    assert column.column("parcel_id").to_pylist() == ids.to_pylist() * len(
        BUILD_OPTIONS
    )


def test_two_county_pipeline_output_is_byte_identical_on_six_reruns(
    data: Path, tmp_path: Path
) -> None:
    names = ("fees-benchmark/options.parquet", "today.parquet")
    seen: set[tuple[bytes, ...]] = set()
    for i in range(6):
        folder = run_deterministic(
            [11, 12], ["fees-benchmark"], tmp_path / str(i), data
        )
        seen.add(tuple((folder / name).read_bytes() for name in names))
    assert len(seen) == 1


def test_pipeline_logs_step_timings(
    data: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="b2p.pipeline"):
        folder = run_deterministic([11], ["adu-benchmark"], tmp_path, data)
    timings = run_json(folder)["timings_s"]
    for step in ("load inputs", "read parcels", "today", "total"):
        assert timings[step] >= 0.0
    steps = ("resolve and scope", "eligibility", "envelope", "pro forma", "write")
    for step in steps:
        assert timings[f"adu-benchmark: {step}"] >= 0.0
    assert any("read parcels" in r.getMessage() for r in caplog.records)


def test_cli_run_deterministic_exits_zero_on_the_synthetic_sample(
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    argv = ["run", "deterministic", "--counties", "11", "--scenarios", "adu-benchmark"]
    code = main([*argv, "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "adu-benchmark" in out
    assert len(list(tmp_path.glob("*/adu-benchmark/options.parquet"))) == 1


def test_cli_run_deterministic_refuses_a_scenario_with_pending_rules(
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # V19 L0b approved rules/livelocal.yaml, so the refusal runs on a copy whose
    # first rule is pending again (same review gate, D-4.11 G252).
    import yaml

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    doc = yaml.safe_load((ROOT / "rules" / "livelocal.yaml").read_text("utf-8"))
    doc["rules"][0]["status"] = "pending"
    rules = tmp_path / "rules" / "livelocal-pending.yaml"
    rules.parent.mkdir()
    rules.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    out = tmp_path / "runs"
    argv = ["run", "deterministic", "--counties", "11", "--scenarios", str(rules)]
    code = main([*argv, "--out", str(out)])
    assert code == 1
    assert "pending" in capsys.readouterr().err
    assert not out.exists() or not any(out.iterdir())


def test_pipeline_refuses_an_unknown_scenario(data: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no rules file"):
        run_deterministic([11], ["no-such-bill"], tmp_path, data)


def test_pipeline_refuses_a_county_without_parcels(data: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no parcels"):
        run_deterministic([40], ["adu-benchmark"], tmp_path, data)


def test_pipeline_refuses_county_numbers_outside_dor_range(
    data: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="11 to 77"):
        run_deterministic([5], ["adu-benchmark"], tmp_path, data)


def test_default_scenarios_are_the_five_benchmarks() -> None:
    assert DEFAULT_SCENARIOS == (
        "adu-benchmark",
        "fees-benchmark",
        "missing-middle-benchmark",
        "parking-benchmark",
        "transit-benchmark",
    )


def test_a_parcel_with_a_null_use_code_is_missing_inputs_never_feasible(
    run: Path,
) -> None:
    table = options(run).to_pylist()
    rows = [r for r in table if r["parcel_id"] == "SYN-11005"]
    assert len(rows) == len(BUILD_OPTIONS)
    for row in rows:
        assert row["status_bill"] == "missing_inputs"
        assert "use_code" in row["missing"]
        assert row["feasible_under_bill"] is False
        assert row["feasible_today"] is False
    funnel = json.loads((run / "missing-middle-benchmark" / "funnel.json").read_text())
    stages = {s["name"]: s["count"] for s in funnel["bill"]["all"]}
    assert stages["missing inputs"] >= 1


def test_numbers_in_the_options_file_are_never_inf_or_nan(run: Path) -> None:
    table = options(run)
    for name in table.column_names:
        column = table.column(name)
        if pa.types.is_floating(column.type):
            assert pc.all(pc.is_finite(column)).as_py(), name


def test_today_columns_match_eligibility_computed_from_the_scenario(
    data: Path, run: Path
) -> None:
    parcels = read_parcels(data, [11])
    params = pro_forma_params(load_assumptions(ROOT / "assumptions/fl-2026q3.yaml"))
    rf = load_rules(ROOT / "rules" / "missing-middle-benchmark.yaml")
    resolved = resolve(rf, load_baseline(b2p_pipeline.BASELINE), parcels)
    direct = eligibility(resolved, parcels, "today", settings_for(rf, params))
    # V11e WP1 FIX: the run also turns a NOT FOUND that cannot bind into a known 0.
    from b2p.envelope import cannot_bind

    direct = {
        o: cannot_bind(o, e, resolved.today, parcels, params) for o, e in direct.items()
    }
    table = options(run)
    for option in NON_KEEP:
        rows = pc.equal(table.column("option"), option)
        got = table.filter(rows).column("status_today").to_pylist()
        assert got == direct[option].status.tolist()


def test_bill_columns_are_the_unsuffixed_cost_lines_and_today_has_a_suffix(
    run: Path,
) -> None:
    assert set(options(run).column_names) == set(COLUMNS)
    today = pq.read_table(run / "today.parquet")
    assert set(today.column_names) == set(TODAY_COLUMNS)
    for name in ("cost_total", "value", "residual", "breakeven_rent_multiplier"):
        assert name in COLUMNS
        assert f"{name}_today" in TODAY_COLUMNS


def test_today_file_is_row_for_row_with_every_options_file(run: Path) -> None:
    today = pq.read_table(run / "today.parquet")
    for scenario in SCENARIOS:
        table = options(run, scenario)
        for name in ("co_no", "parcel_id", "option"):
            assert today.column(name).equals(table.column(name)), name
        for name in ("allowed_today", "status_today", "units_today", "feasible_today"):
            assert today.column(name).equals(table.column(name)), name


def test_causing_rules_name_the_rules_only_where_the_option_changed(run: Path) -> None:
    today = pq.read_table(run / "today.parquet").to_pylist()
    table = [{**r, **t} for r, t in zip(options(run).to_pylist(), today, strict=True)]
    changed = [
        r
        for r in table
        if r["status_today"] != r["status_bill"] or r["units_today"] != r["units_bill"]
    ]
    assert changed
    assert all(r["causing_rules"] for r in changed)
    same = [
        r
        for r in table
        if r["status_today"] == r["status_bill"]
        and r["units_today"] == r["units_bill"]
        and r["cost_total"] == r["cost_total_today"]
        and r["value"] == r["value_today"]
        and r["feasible_today"] == r["feasible_under_bill"]
    ]
    assert all(r["causing_rules"] == "" for r in same)


def test_rules_column_reuses_the_empty_text_and_keeps_every_value() -> None:
    # A dictionary holding "" twice makes pyarrow write 4 uninitialized bytes into
    # the dictionary page, so options.parquet bytes vary and b2p reproduce can fail.
    changed = np.array([True, True, False, False])
    with_empty = _rules_column(changed, (np.array([0, 1]), ["", "mm-max-units"]), 2)
    assert with_empty.dictionary.to_pylist() == ["", "mm-max-units"]
    assert with_empty.to_pylist() == ["", "mm-max-units", "", ""]
    without = _rules_column(changed, (np.array([0, 0]), ["a, b"]), 2)
    assert without.dictionary.to_pylist() == ["a, b", ""]
    assert without.to_pylist() == ["a, b", "a, b", "", ""]


def test_run_json_records_inputs_hashes_counties_and_settings(run: Path) -> None:
    got = run_json(run)
    assert got["counties"] == [11]
    assert got["assumptions"]["id"] == "fl-2026q3"
    assert len(got["assumptions"]["hash"]) == 64
    assert [s["id"] for s in got["scenarios"]] == SCENARIOS
    assert all(len(s["hash"]) == 64 for s in got["scenarios"])
    assert len(got["baseline"]["hash"]) == 64
    assert got["parcels"]["rows"] == 40
    assert len(got["parcels"]["hash"]) == 64
    assert "provisional default" in got["settings"]["note"]
    assert got["insurance_source"] == "insurance: not modeled"
    outputs = got["outputs"]["missing-middle-benchmark"]
    assert len(outputs["options.parquet"]) == 64
    assert len(got["outputs"]["today"]["today.parquet"]) == 64


def test_run_settings_change_one_value_without_code(data: Path, tmp_path: Path) -> None:
    base = run_deterministic([11], ["adu-benchmark"], tmp_path / "a", data)
    # V13: the ADU fee setting is gone (fees come from b2p.fees); the pro forma rent
    # bedrooms setting is the one value changed here.
    studio = replace(default_settings(), rent_bedrooms={"adu": 0})
    cheap = RunSettings(proforma=studio)
    other = run_deterministic([11], ["adu-benchmark"], tmp_path / "b", data, cheap)
    rows = pc.equal(options(base, "adu-benchmark").column("option"), "adu")
    value_a = options(base, "adu-benchmark").filter(rows).column("value")
    value_b = options(other, "adu-benchmark").filter(rows).column("value")
    assert value_a != value_b
    assert run_json(other)["settings"]["proforma"]["rent_bedrooms"] == {"adu": 0}


def test_baseline_overrides_in_run_settings_reach_the_today_side(
    data: Path, tmp_path: Path
) -> None:
    closed = RunSettings(baseline_overrides={"single_family": {"adu_allowed": False}})
    folder = run_deterministic([11], ["adu-benchmark"], tmp_path, data, closed)
    table = options(folder, "adu-benchmark").to_pylist()
    single = [
        r for r in table if r["option"] == "adu" and r["parcel_id"] == "SYN-11010"
    ]
    assert single[0]["status_today"] == "not_allowed"


def test_run_folder_is_written_whole_or_not_at_all(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p.pipeline as pipeline

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "_write_funnel", broken)
    with pytest.raises(OSError, match="disk full"):
        run_deterministic([11], ["adu-benchmark"], tmp_path, data)
    assert list(tmp_path.iterdir()) == []


def test_units_bill_are_zero_where_the_option_is_not_eligible(run: Path) -> None:
    table = options(run)
    not_eligible = pc.invert(table.column("allowed_under_bill"))
    units = table.filter(not_eligible).column("units_bill")
    assert pc.max(units).as_py() == 0
    fits = np.asarray(table.column("units_bill")) > 0
    assert np.all(np.asarray(table.column("allowed_under_bill"))[fits])


def test_run_json_names_the_checked_out_commit(run: Path) -> None:
    # Ask git itself, so this holds in a normal checkout and in a worktree
    # (where .git is a file pointing at the shared repository). An absolute
    # executable, close_fds=False and no cwd let CPython use posix_spawn
    # instead of fork: a forked child can crash on macOS once pyarrow and
    # DuckDB have started threads (see b2p.pipeline.git_commit).
    git = shutil.which("git")
    assert git is not None, "git is not on PATH"
    head = subprocess.run(  # noqa: S603 - fixed git argv, no user input
        [git, "-C", str(ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
        close_fds=False,
    ).stdout.strip()
    got = run_json(run)["git_commit"]
    assert isinstance(got, str) and len(got) == 40
    assert got == head


def test_git_commit_is_read_from_loose_packed_and_detached_heads(
    tmp_path: Path,
) -> None:
    sha_a, sha_b = "a" * 40, "b" * 40
    git = tmp_path / "loose" / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "refs" / "heads" / "main").write_text(sha_a + "\n")
    assert git_commit(tmp_path / "loose") == sha_a
    packed = tmp_path / "packed" / ".git"
    packed.mkdir(parents=True)
    (packed / "HEAD").write_text("ref: refs/heads/main\n")
    (packed / "packed-refs").write_text(f"# pack-refs\n{sha_b} refs/heads/main\n")
    assert git_commit(tmp_path / "packed") == sha_b
    detached = tmp_path / "detached" / ".git"
    detached.mkdir(parents=True)
    (detached / "HEAD").write_text(sha_b + "\n")
    assert git_commit(tmp_path / "detached") == sha_b


def test_git_commit_follows_a_worktree_to_the_shared_refs(tmp_path: Path) -> None:
    sha = "c" * 40
    main = tmp_path / "main" / ".git"
    (main / "refs" / "heads").mkdir(parents=True)
    (main / "refs" / "heads" / "topic").write_text(sha + "\n")
    wt = main / "worktrees" / "wt"
    wt.mkdir(parents=True)
    (wt / "HEAD").write_text("ref: refs/heads/topic\n")
    (wt / "commondir").write_text("../..\n")
    tree = tmp_path / "wt"
    tree.mkdir()
    (tree / ".git").write_text(f"gitdir: {wt}\n")
    assert git_commit(tree) == sha


def test_git_commit_is_none_outside_a_repository_or_with_an_unknown_ref(
    tmp_path: Path,
) -> None:
    assert git_commit(tmp_path) is None
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/gone\n")
    assert git_commit(tmp_path) is None


def _with_garbage_under_nulls(fill: int) -> pa.Table:
    # The same logical values each time; only the bytes under the null slots, the
    # padding after the last value and the slice offsets differ, as DuckDB leaves them.
    ints = np.array([7, fill, 9, fill], dtype=np.int64).tobytes() + bytes([fill]) * 32
    validity = pa.py_buffer(bytes([0b0101]))
    num = pa.Array.from_buffers(pa.int64(), 3, [validity, pa.py_buffer(ints)])
    text = pa.array(["x" * fill, "ab", None, "cd"], pa.string()).slice(1)
    flag = pa.array([fill % 2 == 0, True, None, False]).slice(1)
    return pa.table({"num": num, "text": text, "flag": flag})


def test_parcels_hash_ignores_bytes_under_nulls_padding_and_slicing() -> None:
    first, second = _with_garbage_under_nulls(1), _with_garbage_under_nulls(200)
    assert first.equals(second)
    assert table_hash(first) == table_hash(second)
    chunked = pa.concat_tables([first.slice(0, 1), first.slice(1)])
    assert table_hash(chunked) == table_hash(first)


def test_parcels_hash_changes_when_a_value_or_a_null_changes() -> None:
    base = pa.table({"num": pa.array([1, None, 3], pa.int64()), "s": ["a", "b", ""]})
    changed_value = base.set_column(0, "num", pa.array([1, None, 4], pa.int64()))
    changed_null = base.set_column(1, "s", pa.array(["a", "b", None]))
    renamed = base.rename_columns(["num", "t"])
    hashes = {table_hash(t) for t in (base, changed_value, changed_null, renamed)}
    assert len(hashes) == 4


@pytest.fixture(scope="module")
def fee_run(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("fee-runs")
    return run_deterministic([11], ["fees-benchmark", "adu-benchmark"], out, data)


def test_options_carry_fee_complete_and_the_missing_fee_parts(fee_run: Path) -> None:
    # V13 D-1.20: no ordinance housing type for the duplex, so its fee is NOT FOUND,
    # flagged, known_sum 0; the option stays computed (team lead 2026-11-08).
    table = options(fee_run, "adu-benchmark")
    assert {"fee_complete", "fee_missing"} <= set(table.column_names)
    today = pq.read_table(fee_run / "today.parquet")
    assert {"fee_complete_today", "fee_missing_today"} <= set(today.column_names)
    duplex = table.filter(pc.equal(table.column("option"), "duplex"))
    assert not any(duplex.column("fee_complete").to_pylist())
    texts = set(duplex.column("fee_missing").to_pylist())
    assert all("housing type NOT FOUND for duplex" in t or "no place code" in t
               for t in texts), texts  # fmt: skip
    assert pc.max(duplex.column("cost_fees")).as_py() == 0.0


def test_fees_benchmark_prices_both_sides_at_the_handbook_basis(fee_run: Path) -> None:
    # D-1.20 benchmark 5 with FI-14: today $50,000 per unit, bill half of it, review
    # cost folded into the basis on both sides; its own today.parquet holds that today.
    own = pq.read_table(fee_run / "fees-benchmark" / "today.parquet")
    bill = options(fee_run, "fees-benchmark")
    basis = load_rules(ROOT / "rules" / "fees-benchmark.yaml").rules[0].value
    units_t = np.asarray(own.column("units_today").to_pylist(), float)
    units_b = np.asarray(bill.column("units_bill").to_pylist(), float)
    fees_t = np.asarray(own.column("cost_fees_today").to_pylist())
    fees_b = np.asarray(bill.column("cost_fees").to_pylist())
    ok_t = np.asarray(own.column("computed_today").to_pylist())
    ok_b = np.asarray(bill.column("computed").to_pylist())
    assert ok_t.any() and ok_b.any()
    np.testing.assert_array_equal(fees_t[ok_t], basis * units_t[ok_t])
    np.testing.assert_array_equal(fees_b[ok_b], basis * 0.5 * units_b[ok_b])
    assert pc.max(own.column("cost_review_today")).as_py() == 0.0
    assert pc.max(bill.column("cost_review")).as_py() == 0.0
    shared = pq.read_table(fee_run / "today.parquet")
    assert pc.max(shared.column("cost_fees_today")).as_py() < basis
    assert run_json(fee_run)["fees"]["own_today"] == ["fees-benchmark"]
    assert not (fee_run / "adu-benchmark" / "today.parquet").exists()


def test_histograms_read_the_fees_benchmark_own_today(
    fee_run: Path, data: Path
) -> None:
    from b2p.histograms import TODAY, HistogramSettings, build

    s = load_assumptions(ROOT / "assumptions" / "fl-2026q3.yaml")
    h = build(fee_run, ["fees-benchmark", "adu-benchmark"],
              HistogramSettings.from_assumptions(s), data)  # fmt: skip
    keys = {(t.scenario, t.side) for t in h.strata}
    assert ("fees-benchmark", "today") in keys and (TODAY, "today") in keys
    assert ("adu-benchmark", "today") not in keys


def test_a_state_pack_edit_makes_a_new_deterministic_run(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Gate round 1 (lead ruling, 2026-11-09): same pack bytes, same run; an edit, new.
    from b2p import states  # noqa: PLC0415

    monkeypatch.delenv(states.STATE_ENV, raising=False)
    text = (states.STATES_DIR / "fl.yaml").read_text(encoding="utf-8")
    ids = []
    for name, body in (
        ("a", text),
        ("b", text),
        ("c", text.replace("intangible_tax_mills: 2.0", "intangible_tax_mills: 2.5")),
    ):
        folder = tmp_path / "packs" / name
        folder.mkdir(parents=True)
        (folder / "fl.yaml").write_text(body, encoding="utf-8")
        monkeypatch.setattr(states, "STATES_DIR", folder)
        ids.append(
            run_deterministic([11], ["adu-benchmark"], tmp_path / "out", data).name
        )
    assert ids[0] == ids[1] != ids[2]


def test_run_json_names_the_envelope_known_limits(run: Path) -> None:
    # V11d (lead check of WP2, 2026-11-15): the setbacks label reaches run.json.
    from b2p.envelope import KNOWN_LIMITS

    got = run_json(run)["envelope_known_limits"]
    assert got == list(KNOWN_LIMITS)
    # V11e replaced it: setbacks now bound the footprint where they are known.
    assert any(t.startswith("setbacks bound the footprint only where") for t in got)


def test_run_json_counts_the_setback_basis(run: Path) -> None:
    # V11e: every parcel has one basis; the synthetic store has no setbacks cited.
    from b2p.envelope import SETBACK_BASIS

    got = run_json(run)["envelope_setbacks"]
    assert set(got["parcels"]) == set(SETBACK_BASIS)
    assert sum(got["parcels"].values()) > 0
    assert all(n >= 0 for n in got["binding"].values())
    # V11e WP3a: rows whose footprint is the whole lot (coverage none, no setbacks).
    assert set(got["whole_lot"]) == set(got["binding"]) | {"adu"}


def test_run_json_counts_parcels_on_the_class_pick(run: Path) -> None:
    # V11d WP4 part 2: values from the D-1.40 class pick are PROXY; run.json counts
    # them per jurisdiction and class, naming the picked district.
    got = run_json(run)["baseline_sources"]
    assert got["note"].startswith("PROXY")
    for row in got["cells"]:
        assert set(row) == {
            "jurisdiction",
            "zoning_class",
            "picked_district",
            "own_district",
            "own_code_rows",
            "class_pick_proxy",
        }
        assert (
            min(row["own_district"], row["own_code_rows"], row["class_pick_proxy"]) >= 0
        )
