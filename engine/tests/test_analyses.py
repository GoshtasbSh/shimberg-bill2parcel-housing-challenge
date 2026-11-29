"""Tests of b2p.analyses, the post-run analysis registry (AMENDMENT-A2 A2-M11; D-1.25).

They check that every entry has an id, a semver, a citation row that exists (or the
design-choice label) and an input contract; that an entry without a citation row is
refused; the Saltelli first-order and Jansen total-order estimators on the Ishigami
function (known indices); group indices; replicate SEs; MASE against the naive
forecast; and the cache key (run_hash, id@version). Session V26 (WP3) made this file.
"""

from pathlib import Path

import numpy as np
import pytest
from b2p import analyses, methods

# Ishigami a = 7, b = 0.1 (inputs uniform on [-pi, pi]): analytic indices.
S_TRUE = np.array([0.3139, 0.4424, 0.0])
ST_TRUE = np.array([0.5576, 0.4424, 0.2437])


def ishigami(x: np.ndarray) -> np.ndarray:
    a, b = 7.0, 0.1
    y: np.ndarray = (
        np.sin(x[:, 0]) + a * np.sin(x[:, 1]) ** 2 + b * x[:, 2] ** 4 * np.sin(x[:, 0])
    )
    return y


def run_design(d: int, n: int, r: int, groups: list[list[int]]) -> analyses.SobolResult:
    design = analyses.saltelli_design(d, n, r, groups, seed=5)
    f = {k: ishigami(np.pi * (2 * u - 1)) for k, u in design.points().items()}
    return analyses.sobol_saltelli_jansen(design, f)


def test_registry_entries_are_complete_and_cited() -> None:
    reg = analyses.REGISTRY
    assert set(reg) == {
        "tornado_oat",
        "sobol_saltelli_jansen",
        "mase_vs_naive",
        "binomial_coverage",
        "residual_moran",
    }  # Step 2 D
    analyses.check(reg)
    assert reg["sobol_saltelli_jansen"].citation_ids == ("A1-5a-8b",)
    assert reg["mase_vs_naive"].citation_ids == ("A1-5a-10",)
    assert reg["tornado_oat"].citation_ids == methods.DESIGN_CHOICE
    for e in reg.values():
        assert e.contract and e.version == "1.0.0"


def test_pit_is_not_registered_and_binomial_cites_kupiec_only() -> None:
    # Czado 2009 not opened (A2-M11); Kupiec 1995 opened in Step 2 D, Christoffersen
    # 1998 not opened, so never cited.
    assert "pit" not in analyses.REGISTRY
    assert analyses.REGISTRY["binomial_coverage"].citation_ids == ("S2D-kupiec",)
    assert all("Christoffersen" not in v for v in methods.CITATIONS.values())


def test_an_entry_without_a_citation_row_is_refused() -> None:
    bad = analyses.Analysis("x", "1.0.0", ("no-such-row",), "per-draw array")
    with pytest.raises(ValueError, match="citation"):
        analyses.check({"x": bad})
    with pytest.raises(ValueError, match="citation"):
        analyses.check({"x": analyses.Analysis("x", "1.0.0", (), "contract")})
    with pytest.raises(ValueError, match="semver"):
        analyses.check({"x": analyses.Analysis("x", "1.0", ("A1-5a-10",), "c")})


def test_saltelli_jansen_recovers_the_ishigami_indices() -> None:
    res = run_design(3, 1024, 16, [[0], [1], [2]])
    assert res.first == pytest.approx(S_TRUE, abs=0.03)
    assert res.total == pytest.approx(ST_TRUE, abs=0.03)
    assert (res.first_se > 0).all() and (res.total_se > 0).all()
    # The replicate SE is about the spread seen around the truth.
    assert (np.abs(res.first - S_TRUE) < 5 * res.first_se + 0.01).all()


def test_group_indices_sum_their_members() -> None:
    res = run_design(3, 1024, 16, [[0, 2], [1]])
    # S_{1,3} closed = S1 + S3 + S13 = 1 - ST2; total of {1} as a group = 1 - S2.
    assert res.first[0] == pytest.approx(1 - ST_TRUE[1], abs=0.03)
    assert res.total[1] == pytest.approx(ST_TRUE[1], abs=0.03)


def test_design_is_deterministic_and_counts_model_runs() -> None:
    a = analyses.saltelli_design(3, 64, 4, [[0], [1, 2]], seed=1)
    b = analyses.saltelli_design(3, 64, 4, [[0], [1, 2]], seed=1)
    pa, pb = a.points(), b.points()
    assert pa.keys() == pb.keys()
    assert all(np.array_equal(pa[k], pb[k]) for k in pa)
    assert a.model_runs == 64 * 4 * (2 + 2)
    # AB_g takes the group's columns from B and the rest from A.
    ab = pa[("AB", 1)]
    assert np.array_equal(ab[:, 0], pa[("A",)][:, 0])
    assert np.array_equal(ab[:, 1:], pa[("B",)][:, 1:])


def test_zero_variance_output_is_refused() -> None:
    design = analyses.saltelli_design(2, 16, 2, [[0], [1]], seed=1)
    flat = {k: np.ones(len(v)) for k, v in design.points().items()}
    with pytest.raises(ValueError, match="variance"):
        analyses.sobol_saltelli_jansen(design, flat)


def test_mase_is_mean_abs_error_over_the_naive_in_sample_scale() -> None:
    train = np.array([10.0, 12.0, 11.0, 15.0])  # naive abs diffs 2, 1, 4 -> 7/3
    actual = np.array([14.0, 16.0])
    forecast = np.array([15.0, 13.0])  # abs errors 1, 3 -> 2
    assert analyses.mase(actual, forecast, train) == pytest.approx(2 / (7 / 3))
    with pytest.raises(ValueError, match="naive"):
        analyses.mase(actual, forecast, np.array([5.0, 5.0, 5.0]))


def test_cache_key_and_store(tmp_path: Path) -> None:
    key = analyses.cache_key("ab" * 32, "mase_vs_naive")
    assert key == ("ab" * 32, "mase_vs_naive@1.0.0")
    assert analyses.cached(tmp_path, key) is None
    analyses.store(tmp_path, key, {"mase": 0.8})
    assert analyses.cached(tmp_path, key) == {"mase": 0.8}
    with pytest.raises(ValueError, match="run_hash"):
        analyses.cache_key("../x", "mase_vs_naive")
    with pytest.raises(KeyError):
        analyses.cache_key("ab" * 32, "pit")  # not registered


def test_ref_names_a_registered_analysis_at_its_version() -> None:
    # Session F7 (Q2): the run manifest's analyses list holds analyses.ref ids.
    assert analyses.ref("sobol_saltelli_jansen") == "sobol_saltelli_jansen@1.0.0"
    with pytest.raises(KeyError):
        analyses.ref("not_registered")


def test_a_manifest_without_analyses_reads_as_none_computed() -> None:
    # Session F7 (Q2): a manifest written before the field reads as [] (none
    # computed), and a value that is not id@semver is refused.
    from b2p.manifests import AnalysisRef, RunManifest
    from pydantic import TypeAdapter, ValidationError

    field = RunManifest.model_fields["analyses"]
    assert field.get_default(call_default_factory=True) == []
    check = TypeAdapter(AnalysisRef)
    assert check.validate_python("tornado_oat@1.0.0") == "tornado_oat@1.0.0"
    for bad in ("tornado_oat", "Tornado@1.0.0", "tornado_oat@1.0"):
        with pytest.raises(ValidationError):
            check.validate_python(bad)
