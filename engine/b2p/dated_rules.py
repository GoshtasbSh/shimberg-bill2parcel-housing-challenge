"""This module picks the dated Live Local rules file in force on a date or in a year
(D-1.38, D-4.11): the pre-Live-Local baseline for 2020 to mid-2023, then SB 102 (2023),
SB 328 (2024) and SB 1730 (2025). Session V19 (WP1) made it from the dated segments of
rules/livelocal-session-laws.yaml (V15, DT-6), so a fit year or backtest origin reads
the rules of its own year, never later ones.

A year with two versions weights each by its share of the year's days, except 2023,
whose SB 102 share is the design's half year (D-1.38) with "full" and "none" as
sensitivity runs. The runs refuse a pending file (rules.runnable_problems), so a dated
file is usable only after the team lead approves it. Session V27a (B11b, D-1.30) added
the forecast "today" rules: forecast_file and forecast_rules (today's law, ch. 2026-179,
from 2026-07-01 until the (7)(p) sunset).
"""

from __future__ import annotations

import datetime as dt
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from b2p.rules import read_yaml

if TYPE_CHECKING:
    from b2p.rules import RulesFile

RULES_DIR = Path(__file__).resolve().parents[2] / "rules"
SESSION_LAWS = RULES_DIR / "livelocal-session-laws.yaml"
# Session-law version label (rule_file_versions[].id) -> dated rules file id. The
# sb962 window (2026-06-25 to 2026-06-30) differs from sb1730 only in the (7)(n) farm
# definitions, which no engine field reads; hb1389 (2026-07-01 on) is rules/livelocal.
FILE_OF_VERSION: dict[str, str] = {
    "pre2020": "livelocal-baseline-2020-2022",
    "b2020": "livelocal-baseline-2020-2022",
    "b2022": "livelocal-baseline-2020-2022",
    "sb102": "livelocal-sb102-2023",
    "sb328": "livelocal-sb328-2024",
    "sb1730": "livelocal-sb1730-2025",
    "sb962": "livelocal-sb1730-2025",
    "hb1389": "livelocal",
}
DATED_FILES = (
    "livelocal-baseline-2020-2022",
    "livelocal-sb102-2023",
    "livelocal-sb328-2024",
    "livelocal-sb1730-2025",
)
Sb102Mode = Literal["half", "full", "none"]
SB102_MODES: tuple[Sb102Mode, ...] = ("half", "full", "none")


@cache
def segments(path: Path = SESSION_LAWS) -> tuple[tuple[dt.date, dt.date, str], ...]:
    """The (from, to, version) segments of the session-law file, in date order,
    checked to tile the covered dates with no gap or overlap."""
    data = read_yaml(path)
    rows = data["rule_file_versions"]
    if not isinstance(rows, list):
        raise ValueError("rule_file_versions is a list")
    out = []
    for r in rows:
        start = dt.date.fromisoformat(str(r["from"]))
        end = dt.date.fromisoformat(str(r["to"]))
        if end < start or str(r["id"]) not in FILE_OF_VERSION:
            raise ValueError(f"bad rule_file_versions row: {r['id']}")
        out.append((start, end, str(r["id"])))
    out.sort()
    for (_, a_end, a), (b_start, _, b) in zip(out, out[1:], strict=False):
        if b_start != a_end + dt.timedelta(days=1):
            raise ValueError(f"segments {a} and {b} leave a gap or overlap")
    return tuple(out)


def version_on(day: dt.date) -> str:
    """Return the session-law version label in force on day; ValueError outside."""
    for start, end, version in segments():
        if start <= day <= end:
            return version
    raise ValueError(f"no Live Local rule version covers {day.isoformat()}")


def file_on(day: dt.date) -> str:
    """Return the dated rules file id in force on day."""
    return FILE_OF_VERSION[version_on(day)]


def files_for_year(
    year: int, sb102: Sb102Mode = "half"
) -> tuple[tuple[str, float], ...]:
    """Return (rules file id, weight) of the year, weights summing to 1, in date
    order. 2023 follows the sb102 mode (D-1.38); other years weight by days."""
    if sb102 not in SB102_MODES:
        raise ValueError(f"sb102 mode must be one of {SB102_MODES}: {sb102!r}")
    first, last = dt.date(year, 1, 1), dt.date(year, 12, 31)
    days: dict[str, int] = {}
    for start, end, version in segments():
        a, b = max(start, first), min(end, last)
        if a <= b:
            name = FILE_OF_VERSION[version]
            days[name] = days.get(name, 0) + (b - a).days + 1
    total = (last - first).days + 1
    if sum(days.values()) != total:
        raise ValueError(f"the session-law segments do not cover all of {year}")
    if year == 2023:
        base, law = "livelocal-baseline-2020-2022", "livelocal-sb102-2023"
        share = {"half": 0.5, "full": 1.0, "none": 0.0}[sb102]
        pairs = ((base, 1.0 - share), (law, share))
        return tuple((f, w) for f, w in pairs if w > 0.0)
    return tuple((name, n / total) for name, n in days.items())


# V27a (B11b, D-1.30): the forecast "today" rules. A forecast day reads the dated
# file in force on it; from the ch. 2026-179 effective date (2026-07-01, s. 13) the
# law is rules/livelocal.yaml, which stays in force until the subsection expires:
# s.166.04151(7)(p) and s.125.01055(7)(p), F.S. 2026, "expires October 1, 2033"
# (rules r060/r091, source.sunset_date). The session-law table ends 2026-12-31 only
# because it lists the fit and backtest years; no later amendment is known, so a day
# past its last segment and before the sunset is today's law. On or after the sunset
# the law that would apply is not modelled: refused, never guessed.
TODAY_FILE = FILE_OF_VERSION["hb1389"]


@cache
def _today_window(rules_dir: Path = RULES_DIR) -> tuple[dt.date, dt.date]:
    """(effective date, sunset date) of today's law, read from its rules file and
    checked against the session-law segment of the same version."""
    source = read_yaml(rules_dir / f"{TODAY_FILE}.yaml")["source"]
    if not isinstance(source, dict):
        raise ValueError(f"{TODAY_FILE}.yaml has no source block")
    effective, sunset = source.get("effective_date"), source.get("sunset_date")
    if not effective or not sunset:
        raise ValueError(
            f"{TODAY_FILE}.yaml needs source effective_date and sunset_date"
        )
    start = dt.date.fromisoformat(str(effective))
    end = dt.date.fromisoformat(str(sunset))
    first = next(s for s, _, v in segments() if FILE_OF_VERSION[v] == TODAY_FILE)
    if start != first or end <= start:
        raise ValueError(
            f"{TODAY_FILE}.yaml effective_date {start} must equal the session-law "
            f"start {first} and come before its sunset_date {end}"
        )
    return start, end


def forecast_file(day: dt.date, rules_dir: Path = RULES_DIR) -> str:
    """Return the rules file id a forecast reads as "today" on day (D-1.30)."""
    start, sunset = _today_window(rules_dir)
    if day >= sunset:
        raise ValueError(
            f"{day.isoformat()} is on or after the Live Local sunset "
            f"{sunset.isoformat()} ((7)(p)); the law after it is not modelled"
        )
    if day >= start:
        return TODAY_FILE
    return file_on(day)


def forecast_rules(day: dt.date, rules_dir: Path = RULES_DIR) -> RulesFile:
    """Return the runnable rules file of forecast_file(day). A file with a pending or
    unsigned rule is refused (rules.runnable_problems), so no forecast runs today's
    law before its review (L0b) is complete."""
    from b2p.rules import load_rules, runnable_problems

    name = forecast_file(day, rules_dir)
    rf = load_rules(rules_dir / f"{name}.yaml")
    problems = runnable_problems(rf)
    if problems:
        raise ValueError(f"forecast rules {name} not runnable: {'; '.join(problems)}")
    return rf
