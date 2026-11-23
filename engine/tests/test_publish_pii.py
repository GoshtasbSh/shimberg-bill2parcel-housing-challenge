"""Tests of the personal-data gate of the judged static site (gate audit 4.6, D-2.3:
name fields dropped, phy_addr1 and parcel ids internal only, outputs keep derived
values): make publish refuses any published file that holds an email address, a
phone number, a Florida parcel id, a street address or a key named like an owner,
parcel id, situs or mailing column, and never prints the value it found. Session V27
made them before the code; every planted value is invented."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from b2p import publish as _publish
from b2p.grid_export import ExportRefused, dumps
from b2p.publish import SOURCE_FILE, personal_data


def publish_site(*args: Any, **kwargs: Any) -> Any:
    """The site gate on the synthetic fixtures: V23-label refuses a synthetic run
    without allow_synthetic, so these personal-data cases pass it (V27 + V23 merge)."""
    return _publish.publish_site(*args, allow_synthetic=True, **kwargs)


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


# Lead checker on e372e4a (2026-11-22): the gaps below. Session V27 added these tests
# before the fixes.
MORE_PLANTED = {
    "phone-1-prefix": {"note": "call 1-352-555-0147"},
    "phone-plus1": {"note": "call +1-352-555-0147"},
    "phone-no-space": {"note": "call (352)555-0147 today"},
    "phone-bare": {"note": "call 3525550147 today"},
    "parcel-suffix": {"note": "lot 06041-001-000A"},
    "parcel-prefixed": {"note": "see id_06041-001-000"},
    "parcel-nodash-key": {"rows": [{"parcel": "06041001000"}]},
    "street-mixed": {"note": "the lot at 3609 NW 108th Blvd"},
    "street-word": {"note": "send to 100 MAIN STREET"},
    "street-drive": {"note": "near 12 OAK DRIVE"},
    "key-dash": {"rows": [{"parcel-id": "x"}]},
    "key-phyaddr": {"rows": [{"phyaddr": "x"}]},
    "key-spaced": {"rows": [{"Owner Name": "x"}]},
    "key-mailing-address": {"mailing_address": "x"},
}


@pytest.mark.parametrize("case", sorted(MORE_PLANTED))
def test_more_personal_data_forms_are_found(case: str) -> None:
    assert personal_data(dumps(MORE_PLANTED[case])) is not None, case


@pytest.mark.parametrize(
    "body",
    [
        b"fips,owner_name,units\n12001,x,3\n",  # a CSV header
        b'{"units": 1}\n{"parcel_id": "x"}\n',  # JSON lines
    ],
)
def test_keys_of_csv_and_json_lines_are_checked(body: bytes) -> None:
    assert personal_data(body) is not None


@pytest.mark.parametrize(
    "key",
    ["owner_occupied", "ownership_share", "renter_vs_owner", "mailing", "gmail",
     "Owner-Occupied units", "owner_occupied_share"],
)  # fmt: skip
def test_a_tenure_or_ordinary_key_is_not_personal_data(key: str) -> None:
    # ACS owner-occupied tenure is a published figure, never a person
    assert personal_data(dumps({"rows": [{key: 0.62}]})) is None


@pytest.mark.parametrize(
    "text",
    [
        "20 PERCENT OF THE AREA ST",
        "within a 5 MILE WAY of the stop",
        "values 352, 555, 0147 and 123 456 7890",
        "sha256 3525550147a9e1f0c3525550147b",
        "epoch 1763769600 and fips 12001",
        "2025-07-01 to 2026-06-30",
        "smooth_max@2.0.0",
        "a 4 lane road and 2 story building",
        "count 06041001000 of nothing",
    ],
)
def test_more_ordinary_text_is_not_personal_data(text: str) -> None:
    assert personal_data(dumps({"note": text})) is None


def test_personal_data_in_publish_json_is_refused(tmp_path: Path) -> None:
    # publish.json lists each run file by name; a name holding an email is refused
    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id}),
                "jane.doe@example.org.json": dumps({"units": 1})}  # fmt: skip

    out = tmp_path / "site"
    with pytest.raises(
        ExportRefused, match=r"publish\.json of the site holds personal data"
    ):
        publish_site(_ws(tmp_path), out, _config(tmp_path), run_files=files)
    assert not out.exists()


def _store(data: Path, ids: list[str], addrs: list[str]) -> None:
    import duckdb

    nal = data / "current" / "nal-dor" / "co_no=11"
    nal.mkdir(parents=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t (parcel_id VARCHAR, phy_addr1 VARCHAR)")
    con.executemany("INSERT INTO t VALUES (?, ?)", list(zip(ids, addrs, strict=True)))
    con.execute(f"COPY t TO '{nal / 'part.parquet'}' (FORMAT parquet)")
    con.close()


@pytest.mark.parametrize(
    "note",
    ["the plot 99887766554 here", "at 77 QUIET HOLLOW, said the note"],
)
def test_a_value_of_the_parcel_store_is_refused_when_the_store_is_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, note: str
) -> None:
    # neither form matches a pattern (no dash, no street suffix): only the store knows
    data = tmp_path / "data"
    _store(data, ["99887766554", "11122233344"], ["77 QUIET HOLLOW", "5 ELM"])
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    assert personal_data(dumps({"note": note})) is None

    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id}),
                "run.json": dumps({"note": note})}  # fmt: skip

    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="parcel store") as err:
        publish_site(_ws(tmp_path), out, _config(tmp_path), run_files=files)
    assert "99887766554" not in str(err.value) and "QUIET" not in str(err.value)
    assert not out.exists()


def test_no_store_skips_the_exact_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "no-data"))

    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id}),
                "run.json": dumps({"note": "the plot 99887766554 here"})}  # fmt: skip

    out = tmp_path / "site"
    publish_site(_ws(tmp_path), out, _config(tmp_path), run_files=files)
    assert (out / "publish.json").is_file()


def test_the_store_is_read_once_while_its_files_are_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # performance: a warm publish (make bench, a repeat publish) never re-reads the
    # store; a changed store file is read again, so the check never goes stale
    import duckdb
    from b2p import personal

    data = tmp_path / "data"
    _store(data, ["99887766554"], ["77 QUIET HOLLOW"])
    calls = 0
    real = duckdb.connect

    def counted(*a: Any, **k: Any) -> Any:
        nonlocal calls
        calls += 1
        return real(*a, **k)

    monkeypatch.setattr(duckdb, "connect", counted)
    first = personal.store_values(data)
    assert personal.store_values(data) == first and calls == 1
    part = data / "current" / "nal-dor" / "co_no=11" / "part.parquet"
    part.unlink()
    _store(tmp_path / "other", ["11122233344"], ["5 OAK HOLLOW"])
    (tmp_path / "other" / "current" / "nal-dor" / "co_no=11" / "part.parquet").rename(
        part
    )
    calls = 0  # the planted store above opened a connection of its own
    second = personal.store_values(data)
    assert calls == 1 and second is not None and "11122233344" in second.long_ids


# Lead delta checker on e372e4a..67bed95 (2026-11-22): two false-positive blocks.
# Session V27 added these tests before the fixes.
@pytest.mark.parametrize(
    "text",
    [
        "Section 5 Home Rule Way", "Table 4 County Hwy",
        "Figure 3 Median Home Value Ave", "Chapter 163 Part II Place",
        "Table 12 Housing Court", "8 Hour Place", "2 Bed Rd", "For 2 Family Dr",
        "the 4 Week Loop", "Policy 3 Land Use Ct",
        # each held back by one guard only: a label word, the mixed-case suffix list,
        # the mixed-case house number rule, the measure words (upper case)
        "Table 120 Median Home Value Ave", "since 2025 Housing Court",
        "about 12 County Hwy", "8 HOUR PLACE", "2 BED RD", "a 4 WEEK LOOP",
    ],
)  # fmt: skip
def test_capitalized_bill_text_is_not_a_street_address(text: str) -> None:
    assert personal_data(dumps({"title": text})) is None


@pytest.mark.parametrize(
    "text",
    ["3609 NW 108th Blvd", "1200 Main Street", "12 SE Oak Dr", "100 MAIN STREET"],
)
def test_a_mixed_case_address_with_a_direction_or_a_long_number_is_still_found(
    text: str,
) -> None:
    assert personal_data(dumps({"note": f"the lot at {text}"})) is not None


STORE = (
    ["920625", "06041-001-000", "06041001000"],
    ["13450 NE 26", "7000 I 75", "3609 NW 108TH BLVD"],
)


def _hit(body: object) -> str | None:
    from b2p import personal

    return personal.store_hit(dumps(body), personal.store_sets(*STORE))


@pytest.mark.parametrize(
    "body",
    [
        {"median_sqft": 920625},  # a short id as a plain number
        {"v": 920625.5},
        {"note": "920625.5 units"},
        {"note": "count 920625 homes"},  # a short id outside a parcel key
        {"note": "between 13450 NE 26TH ST and the road"},  # a store address prefix
        {"note": "7000 I 75 percent"},
        {"rows": [{"units": 6041001000}]},
        {"note": "06041001000.5 units"},  # a long id followed by .digit
    ],
)
def test_store_values_out_of_context_are_not_hits(body: object) -> None:
    assert _hit(body) is None


@pytest.mark.parametrize(
    "body",
    [
        {"rows": [{"parcel": "920625"}]},  # a short id under a parcel key
        {"rows": [{"parcel_no": 920625}]},
        {"note": "lot 06041-001-000 sold"},  # a long id anywhere
        {"note": "06041001000"},
        {"note": "at 3609 NW 108TH BLVD, near"},  # a full store address
    ],
)
def test_store_values_in_context_are_hits(body: object) -> None:
    assert _hit(body) is not None
