# These tests check the licence gate (06-DESIGN D-2.4, D-4.9): classify_licence puts a
# licence text in one class, refused patterns first, share-alike before the bare cc-by
# match; license_problem refuses NonCommercial and NoDerivatives even with a free path,
# and only permissive and attribution data ships. Session V03 made them.
import pytest
from b2p.manifests import classify_licence, license_problem, ships

# BTS NTAD ArcGIS items 3e2023ee and b9c32a2b quote this licence text (D-2.4 test).
BTS_NC = "Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)"


@pytest.mark.parametrize(
    "text",
    [
        BTS_NC,
        "CC BY-NC 4.0",
        "CC_BY_NC",
        "cc-by-nc-sa 4.0",
        "CC BY-NC-ND 4.0",
        "Non-Commercial use only",
        "noncommercial",
        "Creative Commons Attribution-NoDerivatives 4.0 International",
        "CC-BY-ND 4.0",
        "cc by-nd",
        "No Derivative Works",
        "NoDerivs",
        "proprietary",
        "Copyright 2026. All rights reserved.",
        "Data available by request only",
        "Login required",
    ],
)
def test_refused_texts_land_in_refused(text: str) -> None:
    assert classify_licence(text) == "refused"


@pytest.mark.parametrize(
    "text",
    [
        "CC-BY-SA 4.0",
        "Creative Commons Attribution-ShareAlike 4.0",
        "CC BY-SA",
        "share alike",
        "Open Database License (ODbL) v1.0",
        "ODbL",
    ],
)
def test_share_alike_texts_never_land_in_permissive_or_attribution(text: str) -> None:
    assert classify_licence(text) == "share-alike"
    assert not ships(classify_licence(text))


@pytest.mark.parametrize(
    "text",
    ["CC-BY-3.0 US", "CC-BY 4.0", "Creative Commons Attribution 4.0 International"],
)
def test_plain_cc_by_lands_in_attribution(text: str) -> None:
    assert classify_licence(text) == "attribution"
    assert ships("attribution")


@pytest.mark.parametrize(
    "text",
    ["public domain (US government work)", "CC0 1.0", "MIT License", "Apache-2.0"],
)
def test_permissive_texts(text: str) -> None:
    assert classify_licence(text) == "permissive"


def test_public_record_texts() -> None:
    assert classify_licence("public record (Florida DOR roll)") == "public-record"
    assert classify_licence("open for copying under s.119.01(1), F.S.") == (
        "public-record"
    )


def test_no_redistribution_texts_are_fetch_only() -> None:
    assert classify_licence("Free to use; not for redistribution") == "fetch-only"
    assert classify_licence("public domain, but do not redistribute") == "fetch-only"
    assert not ships("fetch-only")


def test_unknown_text_is_unclassified_and_does_not_ship() -> None:
    assert classify_licence("no license stated by publisher") == "unclassified"
    assert classify_licence("") == "unclassified"
    assert not ships("unclassified")


def test_only_permissive_and_attribution_ship() -> None:
    shipped = {
        c
        for c in (
            "refused",
            "share-alike",
            "public-record",
            "attribution",
            "permissive",
            "fetch-only",
            "unclassified",
        )
        if ships(c)
    }
    assert shipped == {"permissive", "attribution"}


def test_cc_by_inside_a_longer_name_is_not_attribution() -> None:
    assert classify_licence("cc-by-sa") != "attribution"
    assert classify_licence("cc-by-nc") != "attribution"
    assert classify_licence("cc-by-nd") != "attribution"


@pytest.mark.parametrize("text", [BTS_NC, "CC-BY-ND 4.0", "proprietary"])
def test_refused_licence_stays_refused_with_a_free_path(text: str) -> None:
    problem = license_problem(text, "Anyone can download it from the portal for free.")
    assert problem is not None
    assert problem.startswith("refused:")


def test_unknown_licence_with_a_free_path_is_still_accepted() -> None:
    free = "Anyone can download it from the portal for free."
    assert license_problem("no license stated by publisher", free) is None
    assert "free_path" in (
        license_problem("no license stated by publisher", None) or ""
    )


def test_share_alike_and_public_record_are_accepted_without_free_path() -> None:
    assert license_problem("CC-BY-SA 4.0", None) is None
    assert license_problem("public record", None) is None


# Review round 1 (V03 WP1): every punctuation form, glued form and URL form of a
# NonCommercial or NoDerivatives licence is refused, and a commercial-use restriction
# wins over any permissive word in the same text.
@pytest.mark.parametrize(
    "text",
    [
        "CC-BY-NC4.0",
        "CC BY 4.0 NC",
        "CC BY (NC)",
        "CC-BY/NC",
        "CC BY, NC",
        "Creative Commons Attribution (NC)",
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        "https://creativecommons.org/licenses/by-nc-nd/4.0/",
        "by-nc-nd",
        "BY-NC",
        "by-nc 4.0",
        "CCBYNC",
        "CC/BY/NC",
        "CC.BY.NC",
        "ccbync",
        "ccbynd",
        "creativecommons.org/licenses/by-nd/4.0",
        "by-nd",
        "CC BY 4.0 (ND)",
        "derivative works are prohibited",
        "you may not create derivative works",
    ],
)
def test_every_spelling_of_nc_and_nd_is_refused(text: str) -> None:
    assert classify_licence(text) == "refused"
    assert not ships(classify_licence(text))
    problem = license_problem(text, "Anyone can download it from the portal for free.")
    assert problem is not None
    assert problem.startswith("refused:")


@pytest.mark.parametrize(
    "text",
    [
        "public domain except commercial use prohibited",
        "public domain dedication; no commercial redistribution",
        "CC BY 4.0 except for commercial use",
        "MIT License, not for commercial use",
        "public domain; personal use only",
        "Open government data, not for resale",
        "public domain, educational use only",
        "CC BY 4.0, non-profit use only",
        "public domain, nonprofit use only",
        "public domain; commercial use is prohibited",
    ],
)
def test_commercial_restrictions_are_refused_over_permissive_words(text: str) -> None:
    assert classify_licence(text) == "refused"


@pytest.mark.parametrize(
    "text",
    ["creativecommons.org/licenses/by-sa/4.0", "ccbysa", "CC BY 4.0 (SA)"],
)
def test_share_alike_spellings_are_share_alike(text: str) -> None:
    assert classify_licence(text) == "share-alike"


@pytest.mark.parametrize(
    "text", ["permitted", "submit", "admit", "emitted", "summit", "Summit County data"]
)
def test_mit_inside_a_word_is_not_permissive(text: str) -> None:
    assert classify_licence(text) != "permissive"


@pytest.mark.parametrize(
    "text",
    [
        "CC-BY 4.0",
        "CC-BY-3.0 US",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0/",
    ],
)
def test_plain_cc_by_spellings_stay_attribution(text: str) -> None:
    assert classify_licence(text) == "attribution"


# The class of every real layer manifest, pinned at review round 1 so a pattern
# change that moves a real layer shows up here (flood-nfhl, acsc-boundaries and
# property-insurance stay unclassified until the team lead rules).
REAL_CLASSES = {
    "acsc-boundaries": "unclassified",
    "bebr-projections": "fetch-only",
    "construction-cost-bps": "permissive",
    "counties-census": "permissive",
    "flood-nfhl": "unclassified",
    "impact-fees": "refused",
    "income-limits-fhfc": "refused",
    "millage-dor": "public-record",
    "nal-dor": "public-record",
    "parcels-fgio": "public-record",
    "permits-bps": "permissive",
    "places-census": "permissive",
    "property-insurance": "unclassified",
    "rents-hud": "permissive",
    "transit-gtfs": "permissive",
    "zoning-proxy": "public-record",
    "zoning-verified": "public-record",
}


def test_real_layer_manifest_classes_are_pinned() -> None:
    from pathlib import Path

    from b2p.rules import read_yaml

    layers = Path(__file__).resolve().parents[2] / "layers"
    found = {
        p.parent.name: classify_licence(read_yaml(p)["license"])
        for p in sorted(layers.glob("*/manifest.yaml"))
    }
    assert found == REAL_CLASSES


# Review round 2 (V03 WP1): a structural, fail-closed restriction rule. Any word that
# starts with "commerc", "resal" or "resell", the words "profit" and "nonprofit", any
# word that starts with "deriv", or a CC NC or ND token marks the text as restricted,
# and a restricted text is refused whatever other class words it has, unless every
# such word sits inside one of the short allow phrases. Texts are NFKC-normalised
# first, so fullwidth letters and dashes read as their plain forms (BUG-B2, BUG-D).
ROUND_2_REFUSED = [
    "CC BY 4.0; commercial use requires permission",
    "CC BY 4.0, may not be used for commercial purposes",
    "CC BY 4.0; commercial use restricted",
    "CC BY 4.0 - commercial users must obtain a license",
    "CC BY 4.0, only for non-profit purposes",
    "Public domain; may not be used for commercial purposes",
    "Public domain. Commercial use requires permission.",
    "Public domain; commercial reuse requires written consent",
    "MIT License, not to be used commercially",
    "Public record, may not be used for commercial purposes",
    "commercial use requires permission",
    "CC BY-ＮＣ",
    "ＣＣ ＢＹ－ＮＣ",
    "ＣＣ ＢＹ 4.0, ｃｏｍｍｅｒｃｉａｌ use restricted",
    "ＭＩＴ License, not for ｒｅｓａｌｅ",
    "Public domain, no derivatives without consent",
    "CC BY 4.0; for-profit users must ask first",
    "CC BY 4.0, no commercial use permitted",
    "CC BY 4.0; commercial use is not permitted",
    "CC BY 4.0; may not resell the data",
    "Public domain; you may not create derivative works",
]


@pytest.mark.parametrize("text", ROUND_2_REFUSED)
def test_any_restriction_word_is_refused(text: str) -> None:
    assert classify_licence(text) == "refused"
    assert not ships(classify_licence(text))
    problem = license_problem(text, "Anyone can download it from the portal for free.")
    assert problem is not None
    assert problem.startswith("refused:")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CC BY 4.0, commercial use allowed", "attribution"),
        ("CC BY 4.0; commercial use is permitted", "attribution"),
        ("Public domain; use for any purpose, including commercial use", "permissive"),
        ("CC BY 4.0, derivative works are allowed", "attribution"),
        ("Public domain; you may create derivative works", "permissive"),
        ("MIT License", "permissive"),
        ("ＭＩＴ License", "permissive"),
        ("ＣＣ－ＢＹ 4.0", "attribution"),
    ],
)
def test_allow_phrases_keep_the_class(text: str, expected: str) -> None:
    assert classify_licence(text) == expected


def test_unclassified_text_with_a_restriction_word_ignores_free_path() -> None:
    free = "Anyone can download it from the portal for free."
    problem = license_problem("commercial use permitted", free)
    assert problem is not None
    assert problem.startswith("refused:")
    assert license_problem("no license stated by publisher", free) is None
