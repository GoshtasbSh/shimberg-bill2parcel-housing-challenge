"""Run the shared invalid-Figure table (engine/tests/fixtures/figure-invalid-cases.json)
against the pydantic Figure; the app runs the same table against validate.ts, so the
engine and the app refuse the same Figures. Session V09 made it (project-lead gate)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from b2p.figure import FIGURE

CASES_FILE = Path(__file__).parent / "fixtures" / "figure-invalid-cases.json"
DOC: dict[str, Any] = json.loads(CASES_FILE.read_text(encoding="utf-8"))


def _build(case: dict[str, Any]) -> dict[str, Any]:
    figure = copy.deepcopy(DOC["base"][case["base"]])
    figure.update(case["set"])
    for key in case["unset"]:
        figure.pop(key, None)
    return figure


@pytest.mark.parametrize("level", ["county", "state"])
def test_the_base_figures_pass(level: str) -> None:
    FIGURE.validate_python(DOC["base"][level])
    FIGURE.validate_json(json.dumps(DOC["base"][level]))


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: c["name"])
def test_the_engine_refuses_every_shared_invalid_case(case: dict[str, Any]) -> None:
    figure = _build(case)
    with pytest.raises(ValidationError):
        FIGURE.validate_python(figure)
    with pytest.raises(ValidationError):
        FIGURE.validate_json(json.dumps(figure))
