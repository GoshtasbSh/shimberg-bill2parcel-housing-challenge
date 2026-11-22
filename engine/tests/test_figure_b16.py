"""Tests of the B16 Figure fields (06-DESIGN D-3.1, D-3.5, D-3.9, D-3.16): the
meaningful-effect threshold read from protocol.yaml at run time, the per-draw
statistics of a difference Figure, the per-draw outcome file and its paired difference,
and the run manifest's rule list (drift S01). Session V30 (WP1) made them; every number
is planted test data, not a result."""

from pathlib import Path

import numpy as np
import pytest
from b2p import outcome_draws as od
from b2p.figure import MeaningfulEffect, difference_stats, meaningful_effect
from b2p.manifests import RunManifest, footer_line
from pydantic import ValidationError

PROTOCOL = """\
thresholds:
  meaningful_effect:
    value: {share_of_today_5yr_total_per_draw: %s, min_homes_county_or_district: %s}
    label: estimate
    source: "06-DESIGN D-3.16"
"""


def planted_protocol(path: Path, share: float = 0.01, floor: int = 10) -> Path:
    path.write_text(PROTOCOL % (share, floor), encoding="utf-8")
    return path


def test_the_threshold_is_read_from_protocol_yaml_never_a_copy(tmp_path: Path) -> None:
    effect = meaningful_effect(planted_protocol(tmp_path / "p.yaml", 0.02, 7))
    assert effect == MeaningfulEffect(share=0.02, min_homes=7)


def test_without_the_protocol_key_there_is_no_threshold(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text("thresholds: {}\n", encoding="utf-8")
    assert meaningful_effect(path) is None
    assert meaningful_effect(tmp_path / "missing.yaml") is None


def test_p_meaningful_counts_draws_above_their_own_threshold() -> None:
    # Per draw T = 1% of today, at least 10 homes for a county: T = 10, 10, 20, 30.
    diff = np.array([5.0, 11.0, 25.0, 30.0])
    today = np.array([100.0, 900.0, 2000.0, 3000.0])
    effect = MeaningfulEffect(share=0.01, min_homes=10)
    county = difference_stats(diff, today, effect, county=True)
    # 11 > 10 and 25 > 20 pass; 5 > 10 fails; 30 > 30 fails (strictly more than T).
    assert county.p_meaningful == 0.5
    assert county.threshold == 15.0  # the median per-draw T
    assert county.p_gt0 == 1.0
    assert county.mean == pytest.approx(17.75)
    # The state has no 10-home floor: T = 1, 9, 20, 30, so 5 and 11 pass too.
    state = difference_stats(diff, today, effect, county=False)
    assert state.p_meaningful == 0.75
    # A planted larger share moves it.
    big = difference_stats(diff, today, MeaningfulEffect(0.05, 10), county=True)
    assert big.p_meaningful == 0.0


def test_without_a_threshold_p_meaningful_stays_unset() -> None:
    stats = difference_stats(np.array([1.0, -2.0]), np.array([10.0, 10.0]), None, True)
    assert (stats.p_meaningful, stats.threshold) == (None, None)
    assert stats.p_gt0 == 0.5


def test_outcome_draws_round_trip_exactly(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    d = od.OutcomeDraws(
        frame_hash="f" * 64,
        diff={("s1", ""): rng.normal(size=8), ("s1", "12001"): rng.normal(size=8)},
        today={("s1", ""): rng.normal(size=8), ("today", ""): rng.normal(size=8)},
    )
    path = od.write_outcome_draws(tmp_path, d)
    assert path.name == od.OUTCOME_DRAWS_FILE
    back = od.read_outcome_draws(tmp_path)
    assert back is not None and back.frame_hash == d.frame_hash
    for mine, theirs in ((d.diff, back.diff), (d.today, back.today)):
        assert mine.keys() == theirs.keys()
        for k in mine:
            assert np.array_equal(mine[k], theirs[k])
    assert od.read_outcome_draws(tmp_path / "none") is None


def test_the_outcome_file_bytes_are_the_same_on_every_write(tmp_path: Path) -> None:
    # b2p reproduce compares output sha256s, so the same draws give the same bytes.
    import hashlib

    rng = np.random.default_rng(2)
    d = od.OutcomeDraws(frame_hash="e" * 64)
    for s in range(4):
        for c in ("", "12001"):
            d.diff[(f"s{s}", c)] = rng.normal(size=128)
            d.today[(f"s{s}", c)] = rng.normal(size=128)
    shas = set()
    for i in range(12):
        (tmp_path / str(i)).mkdir()
        body = od.write_outcome_draws(tmp_path / str(i), d).read_bytes()
        shas.add(hashlib.sha256(body).hexdigest())
    assert len(shas) == 1


def test_the_paired_band_is_the_per_draw_difference_not_percentile_subtraction() -> (
    None
):
    a = np.array([0.0, 10.0, 20.0, 30.0, 40.0])
    b = np.array([40.0, 30.0, 20.0, 10.0, 0.0])
    median, p10, p90 = od.paired_band(a, b)
    paired = np.percentile(a - b, [10, 50, 90])
    assert (p10, median, p90) == tuple(float(x) for x in paired)
    # Percentile subtraction would give a median of 0 and a p10 of 0 as well.
    assert p10 != float(np.percentile(a, 10) - np.percentile(b, 10))


def test_the_frame_hash_names_seed_draw_count_and_keys_not_benchmark_four() -> None:
    h = od.frame_hash(seed=3, draws=16, keys=["a", "b"])
    assert h == od.frame_hash(seed=3, draws=16, keys=["a", "b"])
    assert h != od.frame_hash(seed=4, draws=16, keys=["a", "b"])
    assert h != od.frame_hash(seed=3, draws=32, keys=["a", "b"])
    assert h != od.frame_hash(seed=3, draws=16, keys=["a", "c"])


RULE = {"id": "adu-benchmark", "version": "1.0.0", "hash": "a" * 64}
RULE2 = {"id": "fees-benchmark", "version": "1.2.0", "hash": "b" * 64}


def manifest(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "run_id": "run1",
        "engine_version": "0.3.1",
        "git_commit": None,
        "rules": [RULE],
        "assumptions": {"id": "fl-2026q3", "version": "1.0.0", "hash": "c" * 64},
        "layer_snapshots": [],
        "data_snapshot_date": "2026-01-01",
        "scenarios": ["adu-benchmark"],
        "geography": "county_fips 12001",
        "horizon_years": 5,
        "draws": 16,
        "seed": 3,
        "outcome_metric": "permits_authorized",
        "started_at": "2026-01-01T00:00:00",
        "duration_s": 1.0,
        "status": "unpublished",
    }
    base.update(over)
    return base


def test_the_rule_list_holds_every_rules_file_and_bumps_the_manifest_version() -> None:
    m = RunManifest.model_validate(manifest(rules=[RULE, RULE2]))
    assert [r.id for r in m.rules] == ["adu-benchmark", "fees-benchmark"]
    assert m.manifest_version == 2
    assert "rules adu-benchmark 1.0.0 (aaaaaaa) + fees-benchmark 1.2.0 (bbbbbbb)" in (
        footer_line(m)
    )


def test_an_old_single_rule_manifest_still_reads_as_a_one_item_list() -> None:
    old = manifest(rules=RULE)
    old.pop("manifest_version", None)
    m = RunManifest.model_validate(old)
    assert [r.id for r in m.rules] == ["adu-benchmark"]
    assert m.manifest_version == 1


def test_an_unknown_manifest_version_is_refused() -> None:
    with pytest.raises(ValidationError, match="manifest_version"):
        RunManifest.model_validate(manifest(manifest_version=3))
    with pytest.raises(ValidationError):
        RunManifest.model_validate(manifest(rules=[]))
