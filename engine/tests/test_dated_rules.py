# These tests check the version-date choice of the dated Live Local rules files
# (D-1.38, D-4.11): which file is in force on a date and the weights of a year with
# two versions. Session V19 (WP1) made them from rules/livelocal-session-laws.yaml.
import datetime as dt

import pytest
from b2p.dated_rules import file_on, files_for_year, segments, version_on

D = dt.date


@pytest.mark.parametrize(
    ("day", "file"),
    [
        (D(2020, 1, 1), "livelocal-baseline-2020-2022"),
        (D(2022, 6, 8), "livelocal-baseline-2020-2022"),
        (D(2023, 6, 30), "livelocal-baseline-2020-2022"),
        (D(2023, 7, 1), "livelocal-sb102-2023"),  # ch. 2023-17 effective July 1, 2023
        (D(2024, 5, 15), "livelocal-sb102-2023"),
        (D(2024, 5, 16), "livelocal-sb328-2024"),  # ch. 2024-188 approved May 16
        (D(2025, 6, 30), "livelocal-sb328-2024"),
        (D(2025, 7, 1), "livelocal-sb1730-2025"),  # ch. 2025-172 effective July 1
        (D(2026, 6, 30), "livelocal-sb1730-2025"),
        (D(2026, 7, 1), "livelocal"),
    ],
)
def test_the_file_in_force_on_each_boundary_date(day: dt.date, file: str) -> None:
    assert file_on(day) == file


def test_dates_outside_the_table_are_refused() -> None:
    for day in (D(2019, 12, 31), D(2027, 1, 1)):
        with pytest.raises(ValueError):
            version_on(day)


def test_segments_tile_2020_to_2026_without_gaps() -> None:
    s = segments()
    assert s[0][0] == D(2020, 1, 1) and s[-1][1] == D(2026, 12, 31)


def test_2023_weights_sb102_at_half_a_year_with_full_and_none_sensitivities() -> None:
    base, law = "livelocal-baseline-2020-2022", "livelocal-sb102-2023"
    assert files_for_year(2023) == ((base, 0.5), (law, 0.5))
    assert files_for_year(2023, "full") == ((law, 1.0),)
    assert files_for_year(2023, "none") == ((base, 1.0),)
    with pytest.raises(ValueError):
        files_for_year(2023, "most")  # type: ignore[arg-type]


def test_other_years_weight_versions_by_days() -> None:
    assert files_for_year(2021) == (("livelocal-baseline-2020-2022", 1.0),)
    got = dict(files_for_year(2024))
    assert got["livelocal-sb102-2023"] == pytest.approx(136 / 366)
    assert got["livelocal-sb328-2024"] == pytest.approx(230 / 366)
    got = dict(files_for_year(2025))
    assert got["livelocal-sb328-2024"] == pytest.approx(181 / 365)
    assert got["livelocal-sb1730-2025"] == pytest.approx(184 / 365)
    for year in range(2020, 2027):
        assert sum(w for _, w in files_for_year(year)) == pytest.approx(1.0)


def test_a_fit_year_never_reads_a_later_file() -> None:
    order = [
        "livelocal-baseline-2020-2022",
        "livelocal-sb102-2023",
        "livelocal-sb328-2024",
        "livelocal-sb1730-2025",
        "livelocal",
    ]
    for year in range(2020, 2026):
        for name, _ in files_for_year(year, "full"):
            assert order.index(name) <= max(0, year - 2022)


def test_a_gap_or_overlap_in_the_segments_is_refused(tmp_path: object) -> None:
    from pathlib import Path

    head = "rule_file_versions:\n"
    gap = (
        "- {id: b2022, from: '2020-01-01', to: '2023-06-29'}\n"
        "- {id: sb102, from: '2023-07-01', to: '2024-05-15'}\n"
    )
    overlap = (
        "- {id: b2022, from: '2020-01-01', to: '2023-07-01'}\n"
        "- {id: sb102, from: '2023-07-01', to: '2024-05-15'}\n"
    )
    for body in (gap, overlap):
        path = Path(str(tmp_path)) / "laws.yaml"
        path.write_text(head + body)
        with pytest.raises(ValueError, match="gap or overlap"):
            segments(path)
