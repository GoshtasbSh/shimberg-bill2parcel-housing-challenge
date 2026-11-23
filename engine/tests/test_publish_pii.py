"""Tests of the personal-data gate of the judged static site (gate audit 4.6, D-2.3:
name fields dropped, phy_addr1 and parcel ids internal only, outputs keep derived
values): make publish refuses any published file that holds an email address, a
phone number, a Florida parcel id, a street address or a key named like an owner,
parcel id, situs or mailing column, and never prints the value it found. Session V27
made them before the code; every planted value is invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from b2p.grid_export import ExportRefused, dumps
from b2p.publish import SOURCE_FILE, personal_data, publish_site

RUN = "run-a1"


def _ws(tmp: Path, title: str = "A bill") -> Path:
    ws = tmp / "workspace"
    folder = ws / "projects" / "a-bill"
    (folder / "runs" / RUN).mkdir(parents=True)
    (folder / "runs" / RUN / "manifest.json").write_text("{}", encoding="utf-8")
    project = {"id": "a-bill", "title": title, "label": "planted",
               "published_run_id": RUN, "archived_run_ids": []}  # fmt: skip
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    return ws


def _config(tmp: Path) -> Path:
    path = tmp / "publish.yaml"
    path.write_text("k: null\n", encoding="utf-8")
    return path


PLANTED = {
    "email": {"note": "write to jane.doe@example.org for the data"},
    "phone": {"note": "call (352) 555-0147"},
    "phone-dashes": {"note": "call 352-555-0147"},
    "parcel_id": {"rows": [{"id": "06041-001-000", "units": 1}]},
    "street": {"note": "the lot at 3609 NW 108TH BLVD"},
    "street-plain": {"note": "503 MAIN ST is the example"},
    "owner-key": {"rows": [{"owner_name": "x"}]},
    "own-key": {"rows": [{"OWN_ADDR1": "x"}]},
    "parcel-key": {"rows": [{"parcel_id": "x"}]},
    "situs-key": {"situs": "x"},
    "phy-key": {"phy_addr1": "x"},
    "mail-key": {"mail_zip": "x"},
}


@pytest.mark.parametrize("case", sorted(PLANTED))
def test_a_published_file_with_personal_data_is_refused(
    tmp_path: Path, case: str
) -> None:
    body = dumps(PLANTED[case])

    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id}), "run.json": body}

    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="personal data") as err:
        publish_site(_ws(tmp_path), out, _config(tmp_path), run_files=files)
    assert "run.json" in str(err.value)
    for value in ("jane.doe", "555-0147", "06041-001-000", "108TH", "MAIN ST"):
        assert value not in str(err.value)  # the gate never prints what it found
    assert not out.exists()


def test_a_bill_title_with_personal_data_is_refused(tmp_path: Path) -> None:
    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id})}

    out = tmp_path / "site"
    with pytest.raises(
        ExportRefused, match=r"bills\.json of the site holds personal data"
    ):
        publish_site(
            _ws(tmp_path, "Ask jane.doe@example.org"), out, _config(tmp_path),
            run_files=files,
        )  # fmt: skip
    assert not out.exists()


@pytest.mark.parametrize(
    "text",
    [
        "smooth_max@2.0.0 and bebr_identity@1.0.0",  # method ids, not emails
        "s. 166.04151(7)(a)1., text lines 94-94",  # statute citations
        "12001 and 12003 counties, 2025-07-01 to 2026-06-30",  # fips and dates
        "heights up to 4 stories, 150 percent of the highest density",
        "a run_hash 656c391f3ae1c232b18576ef1ca644986787cf4f8c4368fc9ae99920c2edefd9",
        "p10 1.5, p90 3093.0, parcel_count 109374",
    ],
)
def test_ordinary_site_text_is_not_personal_data(text: str) -> None:
    assert personal_data(dumps({"note": text, "parcel_count": 1})) is None


def test_the_report_names_the_kind_never_the_value() -> None:
    found = personal_data(dumps({"note": "jane.doe@example.org"}))
    assert found is not None and "email" in found and "jane" not in found
