"""Tests of the D-1.40 ADU local-option statement and its counts (V25 row 10,
2026-11-23). Session V25 wrote them before the code. The run counts, per county, the
eligible lots (the assumption set's base_use_codes_adu, DOR 001) and, for the today
ADU statuses "not allowed" and "unknown" of assumptions/baseline-zoning.yaml, the lots
and the jurisdictions they lie in; every adu-benchmark Figure prints "Florida ADUs are
a local option (s.163.31771(3)); ... ADUs not allowed in n jurisdictions covering x%
of eligible lots, unknown in m covering y%". The store is the clearly synthetic
sample with the real baseline file, every number illustrative.
"""

from pathlib import Path

import numpy as np
import pyarrow.compute as pc
import pytest
from b2p import figure
from b2p.figure import answers_from_run
from b2p.manifests import load_run_manifest
from b2p.pipeline import read_parcels
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

BILL = "adu-benchmark"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    base = tmp_path_factory.mktemp("adu-statement")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    folder = run_simulation(
        [11, 12], [BILL], base / "runs", draws=16, seed=7,
        metric="permits_authorized", data=data, assumptions=a,
    )  # fmt: skip
    return folder, data


def test_the_counts_are_the_eligible_lots_of_each_county(
    run: tuple[Path, Path],
) -> None:
    folder, data = run
    m = load_run_manifest(folder / "manifest.json")
    assert m.adu_baseline is not None
    parcels = read_parcels(data, [11, 12])
    fips = np.asarray(parcels.column("county_fips").to_pylist())
    eligible = np.asarray(
        pc.fill_null(pc.equal(parcels.column("use_code"), "001"), False)
    )  # independent of the run: DOR use code 001 (base_use_codes_adu [1])
    assert set(m.adu_baseline) == {"12001", "12003"}
    for f, c in m.adu_baseline.items():
        assert c.use_codes == ["001"]
        assert c.eligible_lots == int((eligible & (fips == f)).sum()), f
        for s in (c.not_allowed, c.unknown):
            assert 0 <= s.lots <= c.eligible_lots
            assert (s.lots == 0) == (s.jurisdictions == [])
            assert s.jurisdictions == sorted(set(s.jurisdictions))
        assert c.not_allowed.lots + c.unknown.lots <= c.eligible_lots


def test_every_adu_benchmark_figure_prints_the_statement(
    run: tuple[Path, Path],
) -> None:
    folder, _ = run
    m = load_run_manifest(folder / "manifest.json")
    rows = m.adu_baseline or {}
    figs = [f.root for f in answers_from_run(folder).figures if f.root.scenario == BILL]
    assert figs
    for fig in figs:
        want = figure.adu_statement(
            [rows[fig.county_fips]] if fig.level == "county" else list(rows.values())
        )
        assert fig.cannot_say.count(want) == 1, fig


def test_the_statement_words_and_not_found() -> None:
    from b2p.manifests import AduBaseline

    one = AduBaseline.model_validate({
        "use_codes": ["001"], "eligible_lots": 200,
        "not_allowed": {"lots": 50, "jurisdictions": ["11-0100", "11-0200"]},
        "unknown": {"lots": 25, "jurisdictions": ["11-0100"]},
    })  # fmt: skip
    assert figure.adu_statement([one]) == (
        "Florida ADUs are a local option (s.163.31771(3)); today = the local "
        "ordinance where found, else unknown, shown both ways; ADUs not allowed in 2 "
        "jurisdictions covering 25.0% of eligible lots, unknown in 1 covering 12.5% "
        "(eligible lots: DOR use codes 001; a jurisdiction counts when any of its "
        "eligible lots has that status)"
    )
    none = one.model_copy(update={"eligible_lots": 0})
    assert figure.adu_statement([none]).endswith(
        "ADUs not allowed in n jurisdictions covering x% of eligible lots, unknown "
        "in m covering y%: NOT FOUND (no eligible lots in the run)"
    )
    assert figure.adu_statement([]).endswith(
        "NOT FOUND (the run predates the count; re-run it)"
    )
