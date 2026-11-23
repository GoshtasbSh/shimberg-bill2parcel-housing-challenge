"""These tests pin the code facts docs/method.md states that the code can check (lead
doc audit, 2026-11-22): the option list, the parcels-view column count, the evidence
library version, counts and reform types, the run id and the financing keys. A doc
edit or a code change that breaks one of them fails here. Session V20-docaudit made
them.
"""

from __future__ import annotations

import re
import typing
from pathlib import Path

import yaml
from b2p import evidence, pipeline

ROOT = Path(__file__).resolve().parents[2]
METHOD = (ROOT / "docs/method.md").read_text(encoding="utf-8")
MODEL = (ROOT / "docs/MODEL_AND_ASSUMPTIONS.md").read_text(encoding="utf-8")


def test_the_options_sentence_and_the_tie_order_name_every_run_option() -> None:
    line = next(x for x in METHOD.splitlines() if x.startswith("Options: keep,"))
    tie = METHOD[METHOD.index("A full tie keeps the earlier option") :][:400]
    for name in pipeline.RUN_OPTIONS:
        assert name in line, name
        assert name in tie, name


def test_the_parcels_view_column_count_is_the_code_count() -> None:
    n = len(pipeline.PARCEL_COLUMNS)
    lines = [
        x for x in METHOD.splitlines() if "parcels view" in x or "DOR counties" in x
    ]
    stated = {int(x) for line in lines for x in re.findall(r"(\d+) columns", line)}
    assert stated == {n}, (stated, n)


def test_the_evidence_library_line_matches_studies_yaml() -> None:
    d = yaml.safe_load((ROOT / "evidence/studies.yaml").read_text(encoding="utf-8"))
    st = d["studies"]
    ver = sum(1 for s in st if s["tag"] == "verified")
    est = sum(1 for s in st if s["tag"] == "estimate")
    lim = len(d["limitations"])
    assert f"(version {d['version']})" in METHOD
    want = (
        f"Library {d['version']}: {len(st)} studies ({ver} verified, {est} estimate) "
        f"and {lim} limitations"
    )
    assert want in METHOD


def test_the_reform_types_are_the_code_literal() -> None:
    names = typing.get_args(evidence.ReformType)
    assert f"reform type ({', '.join(names)})" in METHOD.replace("\n  ", " ")


def test_no_doc_says_the_run_id_holds_a_time_or_that_interest_rate_is_unused() -> None:
    for text in (METHOD, MODEL):
        assert "holds the start time" not in text
        assert "UTC start time plus" not in text
        assert "`interest_rate` is not read" not in text
        assert "drawn but not consumed" not in text


def test_the_three_omissions_are_documented() -> None:
    # V20-judgetext (lead, 2026-11-22): the state_pack manifest role, calibrate's
    # ceiling-changed refusal and the rounding-noise snap, each named as in the code.
    from b2p import calibrate, rqmc

    assert "`state_pack`" in METHOD
    assert "the store's demand ceiling changed since the run" in METHOD
    assert "rqmc.sign_tol" in METHOD and "1e-9 x" in METHOD
    assert rqmc.SIGN_TOL_REL == 1e-9
    assert hasattr(calibrate, "CalibrateError")
