# These tests check that zoning confidence 1.0 rests only on a passage of an adopting
# zoning code: classes.yaml flags each source, and a class from the Waldo plan file or
# from the layer's name gets NULL with a reason. Session 03 made them after a review.
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.manifests import load_layer
from b2p.registry import fetch_function
from synth import REAL_LAYERS

CLASSES_YAML = REAL_LAYERS / "zoning-verified" / "classes.yaml"
MANIFEST = REAL_LAYERS / "zoning-verified" / "manifest.yaml"
DATA_MD = REAL_LAYERS.parent / "docs" / "data.md"
WALDO_HOUSING = ["0109AG", "0109CC", "0109COMM", "0109LIND", "0109RESLOW", "0109RESMED"]
NOT_ADOPTING = "class from a comprehensive plan file whose adoption was not confirmed"


def confidence(path: Path = CLASSES_YAML) -> Any:
    module = fetch_function("zoning-verified", REAL_LAYERS).__globals__
    return module["code_confidence"](path)


def table() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    return loaded


@pytest.mark.parametrize("code", WALDO_HOUSING)
def test_a_waldo_code_classed_from_the_plan_file_has_no_confidence(code: str) -> None:
    value, reason = confidence()[code]
    assert value is None
    assert reason.startswith(NOT_ADOPTING)


def test_every_class_table_source_states_whether_it_is_an_adopting_code() -> None:
    sources = table()["sources"]
    unflagged = [
        n for n, s in sources.items() if type(s.get("adopting_code")) is not bool
    ]
    assert unflagged == []
    assert {n for n, s in sources.items() if not s["adopting_code"]} == {
        "waldo_plan",
        "layer",
    }


def test_code_confidence_refuses_a_source_without_the_adopting_code_flag(
    tmp_path: Path,
) -> None:
    data = table()
    del data["sources"]["county"]["adopting_code"]
    path = tmp_path / "classes.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="source 'county' needs adopting_code"):
        confidence(path)


def test_manifest_names_the_codes_that_do_not_cite_the_adopting_code() -> None:
    limits = list(load_layer(MANIFEST).known_limits)
    assert not any(
        "each citing a verbatim passage of the adopting code" in k for k in limits
    )
    table_limit = next(k for k in limits if k.startswith("zclass comes from"))
    for code in [*WALDO_HOUSING, "0109PUB", "0109REC", "0109W301"]:
        assert code in table_limit
    for code in ["0000ND", "0103RH1", "0103RH2"]:
        assert code in table_limit


def test_docs_do_not_say_every_code_cites_the_adopting_code() -> None:
    text = DATA_MD.read_text(encoding="utf-8")
    assert "each citing a verbatim passage of the adopting code" not in text
    assert "0109RESLOW" in text and "0103RH1" in text
