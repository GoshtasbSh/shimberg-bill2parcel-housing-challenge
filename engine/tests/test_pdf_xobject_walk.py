# These tests check that b2p.pdf_forms.page_cost walks each /XObject dictionary once per
# page, charges every visit of one against the content cap and stops at a deadline,
# and that the income-limits-fhfc and millage-dor readers refuse a PDF whose many
# forms share one long /XObject dictionary. Session 03 made them after a review found
# such a 1.26 MB file read for 28.7 s and passed. The tests count work, not time.
import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from b2p.pdf_forms import TooSlow, page_cost
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from synth import REAL_LAYERS
from synth_pdf import shared_xobjects_pdf


def _load(layer: str, script: str) -> ModuleType:
    path = REAL_LAYERS / layer / script
    spec = importlib.util.spec_from_file_location(f"syn_walk_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _load("income-limits-fhfc", "fetch.py")
TACD = _load("millage-dor", "pdf_text.py")
READERS = [(FHFC, FHFC.page_texts), (TACD, TACD.pages_of)]


class _Counted(DictionaryObject):
    """An /XObject dictionary that counts every entry a caller reads by values()."""

    visits = 0

    def values(self) -> Iterator[Any]:  # type: ignore[override]
        for value in super().values():
            _Counted.visits += 1
            yield value


class _Page(dict[str, Any]):
    """A page with no content stream and the given /Resources."""

    def get_contents(self) -> None:
        return None


def _shared(junk: int, forms: int) -> _Page:
    """Return a page whose resources and forms share one counted /XObject dictionary."""
    _Counted.visits = 0
    image = DictionaryObject({NameObject("/Subtype"): NameObject("/Image")})
    xobjects = _Counted({NameObject(f"/J{n}"): image for n in range(junk)})
    resources = DictionaryObject({NameObject("/XObject"): xobjects})
    for n in range(forms):
        form = DecodedStreamObject()
        form[NameObject("/Subtype")] = NameObject("/Form")
        form[NameObject("/Resources")] = resources
        xobjects[NameObject(f"/X{n}")] = form
    return _Page({"/Resources": resources})


def test_a_shared_xobject_dictionary_is_walked_once_per_page() -> None:
    page = _shared(5_000, 200)
    page_cost(page, 10**12, 1_000, 10)
    assert _Counted.visits == 5_000 + 200


def test_every_visit_of_a_shared_xobject_dictionary_counts_against_the_cap() -> None:
    page = _shared(50_000, 1_000)
    limit = 5_000_000
    assert page_cost(page, limit, 1_000, 10) > limit
    assert _Counted.visits <= 50_000 + 1_000


def test_page_cost_charges_each_xobject_entry_it_reads() -> None:
    # The page's own /XObject names 3 images and no form: 3 units, nothing else.
    page = _shared(3, 0)
    assert page_cost(page, 10**12, 10, 10) == 3


def test_page_cost_stops_at_its_deadline_inside_a_long_xobject_dictionary() -> None:
    page = _shared(50_000, 0)
    with pytest.raises(TooSlow):
        page_cost(page, 10**12, 10, 10, deadline=0.0)
    assert 0 < _Counted.visits < 50_000


@pytest.mark.parametrize(("module", "read"), READERS)
def test_many_forms_sharing_one_long_xobject_dictionary_are_refused(
    tmp_path: Path, module: ModuleType, read: Any
) -> None:
    pdf = tmp_path / "walk.pdf"
    pdf.write_bytes(shared_xobjects_pdf(20_000, 300))  # 301 x 20,300 entries read
    assert pdf.stat().st_size < 1_000_000
    refused = f"^walk.pdf has more than {module.MAX_CONTENT}"
    with pytest.raises(ValueError, match=refused):
        read(pdf)


@pytest.mark.parametrize(("module", "read"), READERS)
def test_both_readers_give_page_cost_their_deadline_and_refuse_when_it_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module: ModuleType, read: Any
) -> None:
    deadlines: list[Any] = []

    def late(*args: Any, deadline: Any = None) -> int:
        deadlines.append(deadline)
        raise TooSlow("took longer than the reading time cap")

    monkeypatch.setattr(module, "page_cost", late)
    pdf = tmp_path / "walk.pdf"
    pdf.write_bytes(shared_xobjects_pdf(3, 1))
    with pytest.raises(ValueError, match=f"longer than {module.MAX_SECONDS} seconds"):
        read(pdf)
    assert len(deadlines) == 1 and isinstance(deadlines[0], float)
