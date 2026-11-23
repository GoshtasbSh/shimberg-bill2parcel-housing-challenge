"""D-1.32 (lead queue, 2026-11-23): a run folds its rule patterns to at most
PATTERN_CAP per scenario ("other" takes the rest) on the merged atoms the hazard
reads, so the run, its beta sweep and a reproduce read the same atoms; the fold keeps
every county and state number (additive) and the split cost terms of the atom table.
Session V20-complete made these tests; the store and the fit are synthetic.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import pytest
from b2p import atoms as atoms_module
from b2p import runs
from b2p.atoms import PATTERN_OTHER, AtomSet, fold_once, fold_patterns
from test_chunks import pattern_set
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    go,
    reg,
    run,
    sha,
)


def _with_split(found: AtomSet, seed: int = 5) -> AtomSet:
    """found with split cost terms per atom: one value per (row, small id), so atoms
    that share a row may differ in their terms and must then stay apart."""
    import dataclasses

    rng = np.random.default_rng(seed)
    n = found.atoms.size
    slots = np.asarray(found.atoms.units).shape[1]
    split = rng.integers(0, 3, (n, slots, 3)).astype(np.float64)
    adu = rng.integers(0, 3, (n, 3)).astype(np.float64)
    return dataclasses.replace(found, split=split, adu_split=adu)


def _weighted(found: AtomSet) -> dict[tuple[str, str, str], np.ndarray]:
    """Per (scenario, side, county) the parcel-weighted sum of the split terms."""
    assert found.split is not None and found.adu_split is not None
    w = np.asarray(found.atoms.parcels, np.float64)
    out: dict[tuple[str, str, str], np.ndarray] = {}
    for i, r in enumerate(np.asarray(found.atoms.row)):
        k = found.rows[int(r)]
        key = (k.scenario, k.side, k.county_fips)
        terms = np.concatenate([found.split[i].ravel(), found.adu_split[i]])
        out[key] = out.get(key, 0.0) + w[i] * terms
    return out


def test_the_fold_keeps_the_split_cost_terms_of_every_lot() -> None:
    found = _with_split(pattern_set())
    folded = fold_patterns(found)
    assert any(k.pattern == PATTERN_OTHER for k in folded.rows)
    assert folded.split is not None and folded.adu_split is not None
    assert len(folded.split) == folded.atoms.size == len(folded.adu_split)
    before, after = _weighted(found), _weighted(folded)
    assert before.keys() == after.keys()
    for key in before:
        np.testing.assert_allclose(after[key], before[key], rtol=1e-12)


def test_fold_once_does_not_fold_folded_atoms_again_and_refuses_too_many() -> None:
    folded = fold_patterns(pattern_set())
    assert fold_once(folded) is folded  # reloaded atoms (reproduce) are kept
    with pytest.raises(ValueError, match="other"):
        fold_once(folded, cap=1)  # folded to 2, so 2 named patterns exceed a cap of 1
    fresh = pattern_set()
    assert fold_once(fresh).rows == fold_patterns(fresh).rows


def _rows_of(folder: Path) -> set[str]:
    table = pq.read_table(folder / "atoms" / "12001.parquet", columns=["pattern"])
    return {str(p) for p in table.column("pattern").to_pylist()}


@pytest.fixture(scope="module")
def folded_run(
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    reg: dict[str, Path],  # noqa: F811
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    """The fixture run made again with the cap at 0, so every named rule pattern of
    the sample folds into "other" (the sample's bills name fewer than 3)."""
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    mp.setattr(atoms_module, "PATTERN_CAP", 0)
    try:
        return go(tmp_path_factory.mktemp("folded"), data, assumptions, sha)
    finally:
        mp.undo()


def test_a_run_over_the_cap_folds_to_other_and_keeps_every_number(
    run: Path,  # noqa: F811
    folded_run: Path,
) -> None:
    named = _rows_of(run) - {""}
    assert named and PATTERN_OTHER not in named  # the sample names rule patterns
    assert _rows_of(folded_run) - {""} == {PATTERN_OTHER}
    for name in ("state.json", "counties.json", runs.OUTCOME_DRAWS_FILE):
        assert (folded_run / name).read_bytes() == (run / name).read_bytes(), name


def test_a_folded_run_reproduces_from_its_atoms(
    folded_run: Path,
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    report = runs.reproduce_from_atoms(folded_run, data, out=tmp_path / "again")
    assert report.matches, report.mismatched
    body: Any = json.loads((folded_run / "manifest.json").read_text(encoding="utf-8"))
    assert "atoms/12001.parquet" in body["outputs"]


def test_the_fold_keeps_the_parking_terms_and_the_transit_class() -> None:
    """Two latent losses found when the fold was wired (V20-complete): the rebuilt
    atoms dropped rdev (developer parking, V21 WP2) and the folded row keys dropped
    transit (V23). Both now move with their atom and row."""
    import dataclasses

    from b2p.hazard import RDevTerms

    found = pattern_set()
    n = found.atoms.size
    slots = np.asarray(found.atoms.units).shape[1]
    rng = np.random.default_rng(9)
    rdev = RDevTerms(
        base=rng.integers(0, 3, (n, slots)).astype(np.float64),
        fees=np.zeros((n, slots)), review=np.zeros((n, slots)),
        dep=rng.integers(0, 2, (n, slots)).astype(bool),
        cps=np.ones(slots), rcls=np.zeros(slots, dtype=np.int64),
        adu_base=np.zeros(n), adu_fees=np.zeros(n), adu_review=np.zeros(n),
        adu_dep=np.zeros(n, dtype=bool), adu_cps=1.0, adu_rcls=0,
    )  # fmt: skip
    rows = [dataclasses.replace(k, transit=3) for k in found.rows]
    found = dataclasses.replace(
        found, atoms=dataclasses.replace(found.atoms, rdev=rdev), rows=rows
    )
    folded = fold_patterns(found)
    assert folded.atoms.rdev is not None
    assert {k.transit for k in folded.rows} == {3}

    def base_sum(f: AtomSet) -> float:
        """The parcel-weighted base of the dependent slots, the only ones the hazard
        reads (group_atoms ignores base where dep is False, as evaluate does)."""
        assert f.atoms.rdev is not None
        w = np.asarray(f.atoms.parcels, np.float64)[:, None]
        dep = np.asarray(f.atoms.rdev.dep, bool)
        return float((w * np.where(dep, np.asarray(f.atoms.rdev.base), 0.0)).sum())

    assert base_sum(folded) == pytest.approx(base_sum(found), rel=1e-12)
