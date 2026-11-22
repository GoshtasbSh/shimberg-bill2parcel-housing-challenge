# These tests check the feet-to-stories estimate (V11e WP3 rest, lead decision
# "V11e WP3 rest", 2026-11-16): a height cited in feet only becomes stories =
# floor(feet / 10), labelled "estimate: 10 ft per residential story (assumed),
# sensitivity 12 ft", with the 12 ft result as the sweep low; a text that states its
# stories stays cited. Session V11e made them; the rules are synthetic.
import datetime as dt
from typing import Any

from b2p.baseline_build import stories
from test_per_lot_cap import zr

URL = "https://example.org/synthetic-code"
STORY = (10.0, 12.0)  # rules.yaml story_height_ft value and sensitivity


def _rule(value: str, unit: str = "ft", number: float | None = None) -> Any:
    return zr.Rule.model_validate(
        {
            "status": "cited",
            "value": value,
            "number": number,
            "unit": unit,
            "section": "Table 1 (synthetic)",
            "url": URL,
            "access_date": dt.date(2026, 11, 16),
        }  # fmt: skip
    )


def test_feet_become_stories_at_ten_ft_with_the_twelve_ft_sweep() -> None:
    got = stories(_rule("35", number=35.0), "0100 R-2", STORY)
    assert got["value"] == 3.0
    src = got["source"]
    assert src["kind"] == "estimate"
    assert (src["low"], src["high"]) == (2.0, 3.0)  # floor(35 / 12), floor(35 / 10)
    assert (
        "estimate: 10 ft per residential story (assumed), sensitivity 12 ft"
        in (src["note"])
    )
    assert src["url"] == URL and src["section"] == "Table 1 (synthetic)"


def test_the_by_right_feet_come_first() -> None:
    got = stories(_rule("65 (up to 200 by special exception)"), "0101 CI", STORY)
    assert got["value"] == 6.0
    assert (got["source"]["low"], got["source"]["high"]) == (5.0, 6.0)


def test_a_low_height_still_allows_one_story() -> None:
    assert stories(_rule("8", number=8.0), "x", STORY)["value"] == 1.0


def test_stated_stories_and_unreadable_texts_are_unchanged() -> None:
    stated = stories(_rule("45 (3 stories)"), "x")
    assert stated["value"] == 3.0 and stated["source"]["kind"] == "citation"
    none = stories(_rule("see note"), "x")
    assert none["value"] is None
    in_stories = stories(_rule("3 (5 with height bonus)", unit="stories"), "x")
    assert in_stories["value"] == 3.0 and in_stories["source"]["kind"] == "citation"
