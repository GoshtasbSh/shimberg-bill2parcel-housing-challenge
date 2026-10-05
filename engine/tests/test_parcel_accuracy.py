# These tests check proxy accuracy: how often the zoning proxy class matches the
# verified class in the parcel joins, with and without verified class other, and the
# two family note. Session 03 made them; moved out of test_parcels.py to keep it short.
from pathlib import Path

import pyarrow as pa
import pytest
from b2p.cli import main
from b2p.parcel_accuracy import proxy_accuracy
from synth_store import write_part
from test_parcels import data

__all__ = ["data"]  # pytest fixture used by name below


def write_joins(data: Path, pairs: list[tuple[str | None, str | None]]) -> None:
    n = len(pairs)
    write_part(
        data,
        "store/parcel_joins",
        11,
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "parcel_id": [f"P{i}" for i in range(n)],
            "zoning_verified_class": pa.array([p[0] for p in pairs], pa.string()),
            "zoning_proxy_class": pa.array([p[1] for p in pairs], pa.string()),
        },
    )


PAIRS: list[tuple[str | None, str | None]] = [
    ("single_family", "single_family"),
    ("single_family", "single_family"),
    ("single_family", "multifamily"),
    ("commercial", "commercial"),
    (None, "single_family"),  # no verified class: not compared
    ("other", None),  # no proxy class (basis none): not compared
]


def test_proxy_accuracy_counts_matches_and_mismatches(data: Path) -> None:
    write_joins(data, PAIRS)
    got = proxy_accuracy(data, 11)
    assert (got["compared"], got["matches"]) == (4, 3)
    assert got["share"] == pytest.approx(0.75)
    assert got["confusion"] == {
        "single_family": {"single_family": 2, "multifamily": 1},
        "commercial": {"commercial": 1},
    }


def test_proxy_accuracy_refuses_a_county_without_joins(data: Path) -> None:
    with pytest.raises(ValueError, match="no parcel joins for county 12"):
        proxy_accuracy(data, 12)


def test_proxy_accuracy_command_prints_the_share(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_joins(data, PAIRS)
    assert main(["data", "proxy-accuracy", "--county", "11"]) == 0
    out = capsys.readouterr().out
    assert "county 11: 3 of 4 parcels match (75.0%)" in out
    assert "single_family -> multifamily: 1" in out


OTHER_PAIRS: list[tuple[str | None, str | None]] = [
    *PAIRS,
    ("other", "single_family"),
    ("other", "other"),
    ("two_family", "multifamily"),
]


def test_proxy_accuracy_also_reports_parcels_whose_verified_class_is_not_other(
    data: Path,
) -> None:
    write_joins(data, OTHER_PAIRS)
    got = proxy_accuracy(data, 11)
    assert (got["compared"], got["matches"]) == (7, 4)
    kept = got["excluding_other"]
    assert (kept["compared"], kept["matches"]) == (5, 3)
    assert kept["share"] == pytest.approx(0.6)


def test_proxy_accuracy_excluding_other_is_null_when_every_verified_class_is_other(
    data: Path,
) -> None:
    write_joins(data, [("other", "single_family")])
    kept = proxy_accuracy(data, 11)["excluding_other"]
    assert (kept["compared"], kept["matches"], kept["share"]) == (0, 0, None)


def test_proxy_accuracy_notes_that_the_proxy_never_predicts_two_family(
    data: Path,
) -> None:
    write_joins(data, OTHER_PAIRS)
    note = proxy_accuracy(data, 11)["two_family_note"]
    assert note.startswith("1 parcel verified two_family")
    assert "no duplex code" in note and "never predicts two_family" in note


def test_proxy_accuracy_has_no_two_family_note_without_two_family_parcels(
    data: Path,
) -> None:
    write_joins(data, PAIRS)
    assert proxy_accuracy(data, 11)["two_family_note"] is None


def test_proxy_accuracy_command_prints_the_share_without_other_and_the_note(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_joins(data, OTHER_PAIRS)
    assert main(["data", "proxy-accuracy", "--county", "11"]) == 0
    out = capsys.readouterr().out
    assert "4 of 7 parcels match (57.1%)" in out
    assert "verified class not other: 3 of 5 parcels match (60.0%)" in out
    assert "never predicts two_family" in out
