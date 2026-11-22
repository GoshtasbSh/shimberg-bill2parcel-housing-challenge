# These tests check rules/livelocal-session-laws.yaml and its plain-English twin
# rules/livelocal-session-laws.md: every law, provision and year-table cell cites an
# official Florida host with page and section, or says NOT FOUND or estimate with a
# reason. Session V15 (DT-6) made them; they read repo files only, with no network.
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[2]
YAML_PATH = ROOT / "rules" / "livelocal-session-laws.yaml"
MD_PATH = ROOT / "rules" / "livelocal-session-laws.md"
ALLOWED_HOSTS = {
    "laws.flrules.org",
    "flsenate.gov",
    "www.flsenate.gov",
    "leg.state.fl.us",
    "www.leg.state.fl.us",
    "myfloridahouse.gov",
    "www.myfloridahouse.gov",
}
LAW_IDS = ["baseline-2022", "sb102-2023", "sb328-2024", "sb1730-2025", "ch2026-179"]
YEARS = [str(y) for y in range(2020, 2027)]
PROVISION_KEYS = {
    "allowable_uses",
    "max_density",
    "height_max",
    "affordability_share",
    "affordability_term_years",
    "parking_cut_transit_stop",
    "parking_elimination_tod",
    "exempt_military_installation_buffer",
    "exempt_historic",
}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EM_DASH = "—"
OPENED = "opened"
OTHER_STATUSES = ("NOT FOUND", "estimate")


@pytest.fixture(scope="module")
def doc() -> dict[str, Any]:
    return read_yaml(YAML_PATH)


def _iso(value: object) -> bool:
    if isinstance(value, date):
        return True
    if not isinstance(value, str) or not ISO.match(value):
        return False
    date.fromisoformat(value)
    return True


def _official(url: object) -> bool:
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS


def _check_cited(item: dict[str, Any], where: str) -> None:
    status = item.get("status")
    assert isinstance(status, str), f"{where}: no status"
    if status == OPENED:
        assert _official(item.get("url")), f"{where}: url not on an official host"
        assert str(item.get("page") or "").strip(), f"{where}: no page"
        assert str(item.get("section") or "").strip(), f"{where}: no section"
        assert _iso(item.get("accessed")), f"{where}: accessed is not an ISO date"
    else:
        assert status.startswith(OTHER_STATUSES), f"{where}: bad status {status!r}"
        assert len(str(item.get("reason") or "").strip()) > 10, f"{where}: no reason"
    quote = item.get("quote")
    if quote:
        assert len(str(quote).split()) < 40, f"{where}: quote is 40 words or more"


def _provisions(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for law in doc["laws"]:
        for prov in law["provisions"]:
            assert prov["id"] not in out, f"duplicate provision id {prov['id']}"
            out[prov["id"]] = prov
    return out


def _cell_cites(cell: dict[str, Any]) -> list[str]:
    cites = list(cell.get("cite") or [])
    for seg in cell.get("segments") or []:
        assert seg.get("cite"), f"segment without cite: {seg}"
        cites += list(seg["cite"])
    return cites


def test_the_yaml_file_exists_and_loads_through_the_repo_loader(doc: dict) -> None:
    assert doc["id"] == "livelocal-session-laws"
    assert isinstance(doc["laws"], list) and isinstance(doc["year_table"], dict)


def test_every_law_entry_is_present_once_with_iso_dates(doc: dict) -> None:
    ids = [law["id"] for law in doc["laws"]]
    assert ids == LAW_IDS
    for law in doc["laws"]:
        for key in ("bill", "chapter", "approved", "effective"):
            assert law.get(key), f"{law['id']}: no {key}"
        assert _iso(law["approved"]) and _iso(law["effective"]), law["id"]
        assert _iso(law["accessed"]), law["id"]
        eff = law["effective_cite"]
        _check_cited(eff, f"{law['id']} effective_cite")
        assert law["provisions"], f"{law['id']}: no provisions"


def test_every_law_url_is_on_an_official_host(doc: dict) -> None:
    for law in doc["laws"]:
        urls = law["urls"]
        assert urls, law["id"]
        for name, url in urls.items():
            assert _official(url), f"{law['id']} {name}: {url}"
        if law["id"] != "baseline-2022":
            assert "chapter_pdf" in urls and "enrolled_bill" in urls, law["id"]


def test_every_provision_is_cited_or_marked(doc: dict) -> None:
    for pid, prov in _provisions(doc).items():
        assert prov.get("statute") and prov.get("key"), pid
        assert prov.get("value") is not None or prov.get("summary"), pid
        _check_cited(prov, pid)


def test_ids_are_unique_across_laws_provisions_and_sources(doc: dict) -> None:
    ids = [law["id"] for law in doc["laws"]]
    ids += list(_provisions(doc))
    ids += [s["id"] for s in doc.get("sources", [])]
    assert len(ids) == len(set(ids))


def test_year_table_covers_every_provision_key_and_year(doc: dict) -> None:
    table = doc["year_table"]
    missing = PROVISION_KEYS - set(table)
    assert missing == set(), missing
    for key, row in table.items():
        assert [str(y) for y in row] == YEARS, f"{key}: years {list(row)}"


def test_every_year_table_cell_cites_known_provisions(doc: dict) -> None:
    known = _provisions(doc)
    for key, row in doc["year_table"].items():
        for year, cell in row.items():
            where = f"year_table.{key}.{year}"
            assert "value" in cell or cell.get("segments"), where
            cites = _cell_cites(cell)
            assert cites, f"{where}: no citation id"
            missing = [c for c in cites if c not in known]
            assert missing == [], f"{where}: unknown ids {missing}"
            status = cell.get("status", OPENED)
            if status != OPENED:
                assert str(status).startswith(OTHER_STATUSES), where
                assert len(str(cell.get("reason") or "").strip()) > 10, where
            for seg in cell.get("segments") or []:
                assert _iso(seg["from"]) and _iso(seg["to"]), where


def test_access_dates_are_iso_everywhere(doc: dict) -> None:
    for src in doc.get("sources", []):
        assert _official(src["url"]), src["id"]
        assert _iso(src["accessed"]), src["id"]


@pytest.mark.parametrize("path", [YAML_PATH, MD_PATH])
def test_no_em_dash_in_either_file(path: Path) -> None:
    assert EM_DASH not in path.read_text(encoding="utf-8")


def test_markdown_names_every_law_and_chapter(doc: dict) -> None:
    text = MD_PATH.read_text(encoding="utf-8")
    for law in doc["laws"]:
        assert law["id"] in text, law["id"]
        assert str(law["chapter"]).split()[0] in text, law["chapter"]


def _day(value: object) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _effective_dates(doc: dict[str, Any]) -> set[date]:
    """Return every date a law or a provision takes effect (its `effective` field)."""
    found = {_day(law["effective"]) for law in doc["laws"]}
    for prov in _provisions(doc).values():
        if prov.get("effective"):
            found.add(_day(prov["effective"]))
    return found


def test_segments_tile_the_year_and_share_matches_the_days(doc: dict) -> None:
    """Legal check round 1 (V15): segments are contiguous, cover Jan 1 to Dec 31, and
    share_of_year equals the segment's days over the year's days (4 decimals)."""
    for key, row in doc["year_table"].items():
        for year, cell in row.items():
            segs = cell.get("segments") or []
            if not segs:
                continue
            where = f"year_table.{key}.{year}"
            y = int(year)
            days = (date(y, 12, 31) - date(y, 1, 1)).days + 1
            assert _day(segs[0]["from"]) == date(y, 1, 1), where
            assert _day(segs[-1]["to"]) == date(y, 12, 31), where
            for a, b in zip(segs, segs[1:], strict=False):
                assert (_day(b["from"]) - _day(a["to"])).days == 1, where
            for seg in segs:
                n = (_day(seg["to"]) - _day(seg["from"])).days + 1
                assert abs(float(seg["share_of_year"]) - n / days) < 5e-5, (
                    f"{where} {seg['from']}: share {seg['share_of_year']} != {n}/{days}"
                )


def test_every_segment_starts_on_an_effective_date(doc: dict) -> None:
    """A segment after January 1 starts on the day a law or provision took effect."""
    starts = _effective_dates(doc)
    for key, row in doc["year_table"].items():
        for year, cell in row.items():
            for seg in (cell.get("segments") or [])[1:]:
                assert _day(seg["from"]) in starts, (
                    f"year_table.{key}.{year}: segment from {seg['from']} is no "
                    "effective date of a law or provision"
                )


def test_the_2026_farm_exclusion_starts_june_25_and_covers_mixed_use(doc: dict) -> None:
    """Legal check round 1 (V15), error E1: ch. 2026-163 (SB 962) took effect on
    becoming law, June 25, 2026 (s. 3, p. 3), and also excludes farms from mixed use."""
    prov = _provisions(doc)["ch2026-163.definitions"]
    assert _day(prov["effective"]) == date(2026, 6, 25)
    segs = doc["year_table"]["allowable_uses"]["2026"]["segments"]
    farm = [s for s in segs if "ch2026-163.definitions" in s["cite"]]
    assert farm, "no 2026 segment cites ch2026-163.definitions"
    assert _day(farm[0]["from"]) == date(2026, 6, 25)
    for seg in farm:
        assert "mixed use" in seg["value"], seg


def test_rule_file_versions_cover_every_segment_version(doc: dict) -> None:
    """Round 2 (lead rulings 2026-11-09): one dated rule-file version per segment
    version label, contiguous, starting on the first day a segment uses it; ch. 2026-163
    has its own version sb962."""
    versions = doc["rule_file_versions"]
    ids = [v["id"] for v in versions]
    assert len(ids) == len(set(ids)), ids
    assert "sb962" in ids
    known = _provisions(doc)
    first: dict[str, date] = {}
    for row in doc["year_table"].values():
        for cell in row.values():
            for seg in cell.get("segments") or []:
                d = _day(seg["from"])
                first[seg["version"]] = min(first.get(seg["version"], d), d)
    assert set(first) == set(ids), set(first) ^ set(ids)
    for v in versions:
        assert _day(v["from"]) == first[v["id"]], v["id"]
        assert v["cite"] and all(c in known for c in v["cite"]), v["id"]
    for a, b in zip(versions, versions[1:], strict=False):
        assert (_day(b["from"]) - _day(a["to"])).days == 1, (a["id"], b["id"])
    assert _day(versions[-1]["to"]) == date(2026, 12, 31)


def test_2024_and_2025_versions_note_but_do_not_apply_the_retroactive_farm_rule(
    doc: dict,
) -> None:
    """Team lead 2026-11-09: rule files use the law in force on each date; ch. 2026-179
    s. 3 retroactivity is noted in the 2024 and 2025 versions, not applied."""
    by_id = {v["id"]: v for v in doc["rule_file_versions"]}
    for vid in ("sb328", "sb1730"):
        v = by_id[vid]
        assert v["retroactive_farm_rule"] == "noted, not applied", vid
        assert "ch2026-179.definitions_retroactive" in v["cite"], vid
    for row in doc["year_table"].values():
        for year in ("2024", "2025"):
            for seg in row[year].get("segments") or []:
                assert "farm" not in str(seg["value"]).lower(), (year, seg)
