# These tests check the licence gate (06-DESIGN D-2.4, D-4.9): classify_licence gives a
# usable class only on an exact match with the reviewed ALLOW_LIST or a reviewed real
# licence text; recognisable restricted texts are refused and everything else is
# unclassified. license_problem refuses NonCommercial and NoDerivatives even with a
# free path, and only permissive and attribution data ships. Session V03 made them.
import hashlib
from pathlib import Path

import pytest
from b2p.manifests import (
    LICENCE_IDENTIFIERS,
    REVIEWED_LICENCES,
    classify_licence,
    license_problem,
    ships,
)
from b2p.rules import read_yaml

LAYERS = Path(__file__).resolve().parents[2] / "layers"
USABLE = ("permissive", "attribution", "public-record", "fetch-only")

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


# V03 round 3 (positive allowlist): public-record and fetch-only come only from the
# reviewed table, so free prose that merely mentions a public record or a
# redistribution limit is unclassified (round 2 expected public-record and fetch-only).
@pytest.mark.parametrize(
    "text",
    [
        "public record (Florida DOR roll)",
        "open for copying under s.119.01(1), F.S.",
        "Free to use; not for redistribution",
        "public domain, but do not redistribute",
    ],
)
def test_free_prose_public_record_and_fetch_only_is_unclassified(text: str) -> None:
    assert classify_licence(text) == "unclassified"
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


def test_share_alike_is_accepted_without_free_path() -> None:
    assert license_problem("CC-BY-SA 4.0", None) is None
    # Round 3: a bare "public record" is not a reviewed text, so it needs a free_path.
    assert "free_path" in (license_problem("public record", None) or "")
    assert (
        license_problem("public record", "Anyone can ask the agency for free.") is None
    )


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
    ["https://creativecommons.org/licenses/by-sa/4.0", "CC-BY-SA-3.0-IGO"],
)
def test_share_alike_spellings_are_share_alike(text: str) -> None:
    assert classify_licence(text) == "share-alike"


# Run 19: share-alike is exact-match only. These spellings were share-alike by pattern
# and are now unclassified (accepted only with a free path, by design; none is a real
# layer licence).
@pytest.mark.parametrize(
    "text",
    [
        "CC BY-SA", "share alike", "creativecommons.org/licenses/by-sa/4.0", "ccbysa",
        "CC BY 4.0 (SA)", "CC-BY-SA", "ccbysa40", "Attribution-ShareAlike 4.0",
        "ShareAlike 4.0", "BY-SA",
        "Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)",
    ],
)  # fmt: skip
def test_run_19_pattern_share_alike_spellings_are_now_unclassified(text: str) -> None:
    assert classify_licence(text) == "unclassified"
    assert license_problem(text, None) is not None
    assert license_problem(text, "Free at https://example.gov/data") is None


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
    "databook-dor": "public-record",  # V11b: the reviewed nal-dor text
    "flood-nfhl": "unclassified",
    "impact-fees": "fetch-only",  # team lead ruling 2026-11-16
    "income-limits-fhfc": "refused",
    "millage-dor": "public-record",
    "nal-dor": "public-record",
    "sdf-dor": "public-record",
    "nfip-policies": "permissive",  # V14b: OpenFEMA terms, US Government Work
    "oir-premiums": "fetch-only",  # V14b: OIR states no reuse terms (R-3.15)
    "parcels-fgio": "public-record",
    "parcels-fgio-rest": "public-record",  # V11b: the reviewed parcels-fgio text
    "parcels-mapdata-dor": "public-record",  # V11b: the reviewed nal-dor text
    "permits-bps": "permissive",
    "places-census": "permissive",
    "property-insurance": "unclassified",
    "rents-acs": "permissive",
    "census-vintages": "permissive",
    "nal-prior-dor": "public-record",  # V15: the reviewed nal-dor text
    "fit-vintages": "permissive",  # V20: Board policy + nfip-policies text
    "census-seq-vintages": "permissive",  # V20: Census quotes, sequence files
    "housing-units-pep": "permissive",  # V20 WP3: Census quotes, PEP tables
    "roads-tiger": "permissive",
    "transit-gtfs": "fetch-only",
    "transit-ntad": "attribution",
    "zoning-proxy": "attribution",
    "zoning-rules": "public-record",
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
        ("MIT License", "permissive"),
        ("ＭＩＴ License", "permissive"),
        ("ＣＣ－ＢＹ 4.0", "attribution"),
    ],
)
def test_fullwidth_identifiers_keep_the_class(text: str, expected: str) -> None:
    assert classify_licence(text) == expected


# Round 3: an allow phrase no longer gives a class; the text is not an exact
# identifier, so it is unclassified, and license_problem refuses it (restriction word).
@pytest.mark.parametrize(
    "text",
    [
        "CC BY 4.0, commercial use allowed",
        "CC BY 4.0; commercial use is permitted",
        "Public domain; use for any purpose, including commercial use",
        "CC BY 4.0, derivative works are allowed",
        "Public domain; you may create derivative works",
    ],
)
def test_allow_phrases_no_longer_give_a_class(text: str) -> None:
    assert classify_licence(text) == "unclassified"
    assert not ships(classify_licence(text))
    problem = license_problem(text, "Anyone can download it from the portal for free.")
    assert problem is not None and problem.startswith("refused:")


def test_unclassified_text_with_a_restriction_word_ignores_free_path() -> None:
    free = "Anyone can download it from the portal for free."
    problem = license_problem("commercial use permitted", free)
    assert problem is not None
    assert problem.startswith("refused:")
    assert license_problem("no license stated by publisher", free) is None


# Review round 3 (V03 WP1, BUG-E): a restriction written after an allow phrase, or any
# limit the denylist never named, must never give a usable class. The positive
# allowlist closes this: only an exact identifier or a reviewed real text is usable.
BUG_E = [
    "MIT; commercial use permitted solely for government",
    "CC BY 4.0. Commercial use permitted, prior written approval required.",
    "Public domain; may not be sold",
    "MIT; no modifications",
    "CC BY 4.0; internal use only",
    "Public record; commercial use permitted solely for agencies",
    "No redistribution; commercial use permitted solely for agencies",
    "MIT; commercial use allowed within Florida",
    "CC BY 4.0; may create derivative works; must not sell",
    "commercial use is permitted, NOT",
    "Public domain. Commercial use allowed so long as a fee is paid.",
    "Public domain; not for sale",
    "MIT; adaptations prohibited",
    "CC BY 4.0; research use only",
    "public domain; permission required",
]


@pytest.mark.parametrize("text", BUG_E)
def test_restriction_after_an_allowed_licence_is_not_usable(text: str) -> None:
    found = classify_licence(text)
    assert found in ("refused", "unclassified", "share-alike")
    assert not ships(found)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CC0-1.0", "permissive"),
        ("CC0 1.0 Universal", "permissive"),
        ("Public Domain", "permissive"),
        ("public domain", "permissive"),
        ("Public Domain Mark 1.0", "permissive"),
        ("U.S. Government Work", "permissive"),
        ("MIT", "permissive"),
        ("Apache License 2.0", "permissive"),
        ("BSD-2-Clause", "permissive"),
        ("BSD-3-Clause", "permissive"),
        ("CC-BY-4.0", "attribution"),
        ("CC-BY-3.0-US", "attribution"),
        ("Creative Commons Attribution 3.0 United States", "attribution"),
        ("https://creativecommons.org/licenses/by/3.0/us/", "attribution"),
        ("  CC BY 4.0  ", "attribution"),
    ],
)
def test_exact_identifiers_are_usable(text: str, expected: str) -> None:
    assert classify_licence(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "MIT License and more",
        "the MIT License",
        "Public Domain (with conditions)",
        "Apache",
        "BSD",
        "CC BY",
        "Open government data",
        "U.S. Government Work; may not be sold",
    ],
)
def test_near_identifiers_are_unclassified(text: str) -> None:
    assert classify_licence(text) == "unclassified"


def test_identifier_allowlist_holds_only_shipping_classes() -> None:
    assert set(LICENCE_IDENTIFIERS.values()) == {
        "permissive",
        "attribution",
        "share-alike",
    }


# The reviewed table: sha256 of the normalised text of each real manifest licence text
# whose class is usable today. Pinned so a new entry needs a test change.
# impact-fees quotes the Municode/CivicPlus terms ("strictly prohibited"), so once the
# reviewed text is altered the refused pattern names it: refused, still never usable.
REFUSED_WHEN_ALTERED = {"impact-fees"}
REVIEWED_LAYERS = {
    "bebr-projections": "fetch-only",
    "impact-fees": "fetch-only",
    "construction-cost-bps": "permissive",
    "counties-census": "permissive",
    "millage-dor": "public-record",
    "nal-dor": "public-record",
    "parcels-fgio": "public-record",
    "parcels-fgio-rest": "public-record",
    "parcels-mapdata-dor": "public-record",
    "databook-dor": "public-record",
    "nfip-policies": "permissive",
    "oir-premiums": "fetch-only",
    "permits-bps": "permissive",
    "places-census": "permissive",
    "rents-acs": "permissive",
    "census-vintages": "permissive",
    "nal-prior-dor": "public-record",
    "fit-vintages": "permissive",
    "census-seq-vintages": "permissive",
    "housing-units-pep": "permissive",
    "roads-tiger": "permissive",
    "transit-gtfs": "fetch-only",
    "transit-gtfs-flix-us": "fetch-only",
    "transit-ntad": "attribution",
    "zoning-proxy": "attribution",
    "zoning-rules": "public-record",
    "zoning-verified": "public-record",
}
# Rows the team lead approved in STATUS Decisions row "V11a licence classes"
# (2026-11-07); every other row cites "V03 reviewed layer licences".
V11A_REVIEWED = {"transit-gtfs-flix-us", "zoning-proxy", "zoning-rules"}
# The V12 row (rents-acs) is the builder's proposal until the team lead confirms it.
V12_PROPOSED = {"rents-acs"}
# Rows the team lead approved in STATUS Decisions rows "V22 roads (A3 exception)" and
# "V22 NTAD stops" (2026-11-08).
V22_REVIEWED = {"roads-tiger", "transit-ntad"}
# The V14b rows (nfip-policies, oir-premiums) are the builder's proposal until the team
# lead confirms them.
V14B_PROPOSED = {"nfip-policies", "oir-premiums"}
# The V20 row (fit-vintages): builder proposal, lead row "V20 W1-12 licences".
V20_PROPOSED = {"fit-vintages", "census-seq-vintages", "housing-units-pep"}
# Lead decision row "V11b licence tuples" (2026-11-09): the V11b layers share the
# reviewed text of an already reviewed layer of the same agency.
V11B_SHARED = {
    "parcels-fgio-rest": "parcels-fgio",
    "parcels-mapdata-dor": "nal-dor",
    "databook-dor": "nal-dor",
}


# Session V15: census-vintages shares the rents-acs text (builder proposal) and
# nal-prior-dor the nal-dor text (round 2, team lead OK of 2026-11-09).
V15_SHARED = {"census-vintages": "rents-acs", "nal-prior-dor": "nal-dor"}


def test_v15_layers_sit_in_the_reviewed_entry_of_their_shared_text() -> None:
    for layer, shared in V15_SHARED.items():
        entries = [e for e in REVIEWED_LICENCES.values() if layer in e.layers]
        assert len(entries) == 1, layer
        assert shared in entries[0].layers, layer
        assert "V15 builder" in entries[0].note, layer


def test_v11b_layers_sit_in_the_reviewed_entry_of_their_shared_text() -> None:
    for layer, shared in V11B_SHARED.items():
        entries = [e for e in REVIEWED_LICENCES.values() if layer in e.layers]
        assert len(entries) == 1, layer
        assert shared in entries[0].layers, layer
        assert "V11b licence tuples" in entries[0].note, layer


def _real_text(layer: str) -> str:
    """Return a layer's manifest licence, or a lock-only source's lock licence text."""
    manifest = LAYERS / layer / "manifest.yaml"
    if manifest.is_file():
        return str(read_yaml(manifest)["license"])
    from b2p.gtfs_licences import load_register

    texts = {
        a.lock.source: a.lock.licence_text
        for a in load_register().agencies
        if a.lock is not None
    }
    return texts[layer]


def test_reviewed_table_is_exactly_the_reviewed_real_layers() -> None:
    from b2p.manifests import _normalise

    by_layer = {
        layer: (entry.licence_class, sha)
        for sha, entry in REVIEWED_LICENCES.items()
        for layer in entry.layers
    }
    assert {k: v[0] for k, v in by_layer.items()} == REVIEWED_LAYERS
    for layer, (_, sha) in by_layer.items():
        normal = _normalise(_real_text(layer))
        assert hashlib.sha256(normal.encode()).hexdigest() == sha, layer
    # Team lead STATUS Decisions row "V03 reviewed layer licences" (2026-11-07): the
    # classes are approved, and transit-gtfs is fetch-only (lock-only, not shipped)
    # until its current licence is confirmed (D-2.3).
    for entry in REVIEWED_LICENCES.values():
        row = (
            "V11a licence classes"
            if set(entry.layers) <= V11A_REVIEWED
            else "V12 builder"
            if set(entry.layers) - set(V15_SHARED) <= V12_PROPOSED
            else "V22 roads (A3 exception)"
            if set(entry.layers) <= V22_REVIEWED
            else "V14b builder"
            if set(entry.layers) <= V14B_PROPOSED
            else "V20 builder"
            if set(entry.layers) <= V20_PROPOSED
            else "impact-fees licence"
            if set(entry.layers) == {"impact-fees"}
            else "V03 reviewed layer licences"
        )
        assert row in entry.note
        assert "pending" not in entry.note
    assert not ships(REVIEWED_LAYERS["transit-gtfs"])


@pytest.mark.parametrize("layer", sorted(REVIEWED_LAYERS))
def test_one_changed_character_drops_a_reviewed_text(layer: str) -> None:
    text = _real_text(layer)
    assert classify_licence(text) == REVIEWED_LAYERS[layer]
    i = next(i for i, ch in enumerate(text) if ch.isalpha())
    changed = text[:i] + ("x" if text[i].lower() != "x" else "y") + text[i + 1 :]
    assert classify_licence(changed) == (
        "refused" if layer in REFUSED_WHEN_ALTERED else "unclassified"
    )
    assert (
        classify_licence(text + " Commercial use only by agencies.")
        != (REVIEWED_LAYERS[layer])
    )


@pytest.mark.parametrize(
    "layer", ["acsc-boundaries", "flood-nfhl", "property-insurance"]
)
def test_pending_rulings_are_not_in_the_reviewed_table(layer: str) -> None:
    assert layer not in REVIEWED_LAYERS
    assert classify_licence(_real_text(layer)) == "unclassified"


# Review round 4, BUG-F: the token form keeps only a to z and 0 to 9, so a restriction
# written in another script ("商用禁止", "Не для коммерческого") used to vanish and the
# text kept the class of its ASCII part. A text with any letter or digit outside a to z
# and 0 to 9 (after NFKC and casefold) now never takes the identifier or reviewed path.
BUG_F = [
    "MIT 仅限非商业用途",
    "MIT (商用禁止)",
    "MIT 商用禁止",
    "CC BY 4.0 — 禁止商用",
    "Public Domain — Не для коммерческого использования",
    "Public Domain — 改変禁止",
    "Public Domain ‐ μη εμπορική χρήση",
    "CC BY 4.0 لا للاستخدام التجاري",
    "MIT ٣",
    "Public Domain café",
]


@pytest.mark.parametrize("text", BUG_F)
def test_foreign_letters_drop_the_usable_class(text: str) -> None:
    assert classify_licence(text) == "unclassified"


@pytest.mark.parametrize("text", BUG_F)
def test_foreign_letters_are_refused_even_with_a_free_path(text: str) -> None:
    for free_path in (None, "Anyone can download it from the portal for free."):
        problem = license_problem(text, free_path)
        assert problem is not None and problem.startswith("refused:"), text


@pytest.mark.parametrize("layer", sorted(REVIEWED_LAYERS))
def test_a_reviewed_text_plus_a_foreign_restriction_is_not_usable(layer: str) -> None:
    text = _real_text(layer) + " 商用禁止"
    assert classify_licence(text) == (
        "refused" if layer in REFUSED_WHEN_ALTERED else "unclassified"
    )
    assert license_problem(text, "free from the portal") is not None


def test_foreign_letters_still_meet_the_refused_rules_first() -> None:
    assert classify_licence("CC BY-NC 4.0 商用禁止") == "refused"


def test_the_lock_writer_refuses_foreign_letters(tmp_path: Path) -> None:
    import datetime as dt

    from b2p.datalock import LockError, LockRow, append_rows

    for cls in ("permissive", "unclassified"):
        bad = LockRow(
            source="syn-layer",
            county_fips="12001",
            url="https://example.org/synthetic",
            last_edit_date=dt.date(2026, 10, 1),
            rows=3,
            distinct_ids=3,
            sha256="a" * 64,
            licence_text="MIT 商用禁止",
            licence_class=cls,
            fetched_at=dt.datetime(2026, 11, 5, 12, 0, tzinfo=dt.UTC),
        )
        with pytest.raises(LockError, match="unclassified"):
            append_rows(tmp_path / "data.lock", [bad])
        assert not (tmp_path / "data.lock").exists()


# Review round 4 (V03 run 13), BUG-G: the BUG-F check flagged only letters and
# digits, but symbols with no NFKC decomposition (squared and negative squared
# letters, Braille, regional indicators, tag characters, emoji) also drop out of the
# token form, so a restriction written with them vanished. The rule is now inverted
# and fails closed: after NFKC and casefold, any non-ASCII character outside a small
# allowlist of harmless punctuation and spaces makes a text foreign.
NEG_SQ = {c: chr(0x1F170 + ord(c) - ord("A")) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}


def _neg_squared(word: str) -> str:
    return "".join(NEG_SQ.get(c, c) for c in word)


BUG_G = [
    "CC BY-\U0001f17d\U0001f172 4.0",
    "CC BY-\U0001f17d\U0001f173 4.0",
    "https://creativecommons.org/licenses/by-\U0001f15d\U0001f152/4.0/",
    "MIT " + _neg_squared("NONCOMMERCIAL"),
    "Public Domain " + _neg_squared("NOT FOR RESALE"),
    "MIT ⠎⠁⠇⠑",
    "MIT \U0001f1f3\U0001f1f4 \U0001f1e8\U0001f1f4",
    "MIT\U000e004e\U000e0043",
    "MIT \U0001f6ab\U0001f4b0",
    "Public Domain — \U0001f6ab\U0001f4b5",
]


def test_bug_g_repro_strings_use_the_intended_characters() -> None:
    assert BUG_G[3] == (
        "MIT \U0001f17d\U0001f17e\U0001f17d\U0001f172\U0001f17e\U0001f17c"
        "\U0001f17c\U0001f174\U0001f181\U0001f172\U0001f178\U0001f170\U0001f17b"
    )


@pytest.mark.parametrize("text", BUG_G)
def test_symbol_restrictions_are_not_usable(text: str) -> None:
    found = classify_licence(text)
    assert found not in USABLE, text
    assert not ships(found)
    for free_path in (None, "Anyone can download it from the portal for free."):
        problem = license_problem(text, free_path)
        assert problem is not None and problem.startswith("refused:"), text


def test_a_reviewed_text_plus_a_symbol_restriction_is_not_usable() -> None:
    text = _real_text("rents-acs") + " " + _neg_squared("NONCOMMERCIAL USE ONLY")
    assert classify_licence(_real_text("rents-acs")) == "permissive"
    assert classify_licence(text) == "unclassified"
    for free_path in (None, "free from the portal"):
        problem = license_problem(text, free_path)
        assert problem is not None and problem.startswith("refused:")


@pytest.mark.parametrize("layer", sorted(REVIEWED_LAYERS))
@pytest.mark.parametrize("tail", ["\U0001f6ab\U0001f4b0", "​", "é"])
def test_a_reviewed_text_plus_any_odd_character_is_not_usable(
    layer: str, tail: str
) -> None:
    assert classify_licence(_real_text(layer) + " " + tail) == (
        "refused" if layer in REFUSED_WHEN_ALTERED else "unclassified"
    )


@pytest.mark.parametrize("text", BUG_G)
def test_the_lock_writer_refuses_symbol_restrictions(text: str, tmp_path: Path) -> None:
    import datetime as dt

    from b2p.datalock import LockError, LockRow, append_rows

    for cls in ("permissive", "attribution", "unclassified"):
        bad = LockRow(
            source="syn-layer",
            county_fips="12001",
            url="https://example.org/synthetic",
            last_edit_date=dt.date(2026, 10, 1),
            rows=3,
            distinct_ids=3,
            sha256="a" * 64,
            licence_text=text,
            licence_class=cls,
            fetched_at=dt.datetime(2026, 11, 5, 12, 0, tzinfo=dt.UTC),
        )
        with pytest.raises(LockError):
            append_rows(tmp_path / "data.lock", [bad])
        assert not (tmp_path / "data.lock").exists()


# BUG-G changed these: a zero-width space, a combining mark and tag characters were
# ignored before (usable class) and now make the text unclassified.
@pytest.mark.parametrize(
    "text",
    [
        "MIT​License",
        "MIT́",
        "MIT License﻿",
        "MIT License\U000e0065\U000e006e",
    ],
)
def test_invisible_and_combining_characters_are_now_foreign(text: str) -> None:
    assert classify_licence(text) == "unclassified"
    problem = license_problem(text, "Anyone can download it from the portal for free.")
    assert problem is not None and problem.startswith("refused:")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ＭＩＴ License", "permissive"),
        ("MIT — License", "permissive"),
        ("MIT – License", "permissive"),
        ("“MIT”", "permissive"),
        ("‘MIT’", "permissive"),
        ("Public Domain", "permissive"),
        ("MIT License…", "permissive"),
        ("• MIT License", "permissive"),
        ("© MIT License", "permissive"),
        ("MIT® License", "permissive"),
    ],
)
def test_allowlisted_punctuation_and_spaces_are_not_foreign(
    text: str, expected: str
) -> None:
    assert classify_licence(text) == expected


def test_no_real_manifest_text_has_a_non_allowlisted_character() -> None:
    import unicodedata

    from b2p.manifests import HARMLESS_NON_ASCII

    for path in LAYERS.glob("*/manifest.yaml"):
        folded = unicodedata.normalize("NFKC", _real_text(path.parent.name)).casefold()
        odd = sorted(
            {c for c in folded if not c.isascii() and c not in HARMLESS_NON_ASCII}
        )
        assert odd == [], path.parent.name


def test_harmless_allowlist_is_pinned() -> None:
    from b2p.manifests import HARMLESS_NON_ASCII

    pinned = frozenset(
        "\u00a0\u00a9\u00ae\u2010\u2011\u2012\u2013\u2014\u2015"
        "\u2018\u2019\u201c\u201d\u2022\u2026"
    )
    assert pinned == HARMLESS_NON_ASCII


def test_foreign_check_is_every_non_allowlisted_non_ascii_code_point() -> None:
    import sys
    import unicodedata

    from b2p.manifests import HARMLESS_NON_ASCII, _fold, _has_foreign

    assert _has_foreign("plain ascii text, (c) 2026") is False
    wrong = []
    for i in range(0x80, sys.maxunicode + 1):
        ch = chr(i)
        folded = _fold("mit " + ch + " x")
        want = any(not c.isascii() and c not in HARMLESS_NON_ASCII for c in folded)
        if _has_foreign(folded) is not want:
            wrong.append(hex(i))
        # NFKC is applied first: only a character whose fold is ASCII or allowlisted
        # passes.
        if (i < 0xD800 or i > 0xDFFF) and not want:
            rest = unicodedata.normalize("NFKC", ch).casefold()
            assert all(c.isascii() or c in HARMLESS_NON_ASCII for c in rest)
    assert wrong == []
    assert _has_foreign("mit \ud800 x") is True  # a lone surrogate is foreign
    assert _has_foreign("mit é") is True
    assert _has_foreign("mit — “x” ©") is False


# Review round 5 (V03 WP1, BUG-H): NC or ND glued to SA (or to each other, or to a
# "cc" or "by" prefix) was not refused, because the refused patterns needed a word
# boundary right after "nc" or "nd" and the CC token check only saw a lone " nc " or
# " nd ". Every one of these must be refused, even with a free path (D-2.4).
BUG_H_REFUSED = [
    "CCBYNCSA4.0",
    "ccbyncsa",
    "CCBYNDSA",
    "ccbyncsa40",
    "CC BYNCSA 4.0",
    "CC-BYNCSA-4.0",
    "CC BY-NCSA 4.0",
    "cc by ncsa",
    "https://creativecommons.org/licenses/byncsa/4.0/",
    "CC BY-NDSA 4.0",
    "CC BY-SANC 4.0",
    "CC BY-NCND 4.0",
    "CC BY-NDNC 4.0",
    "ccbysanc",
    "ccbyncnd40",
    "ccncsa",
    "BY-NCSA 4.0",
    "byncsa",
    "Creative Commons Attribution NCSA 4.0",
    "CC BY 4.0 NDSA",
    "CC BY 4.0 (ncnd)",
]


@pytest.mark.parametrize("text", BUG_H_REFUSED)
def test_glued_nc_or_nd_is_refused(text: str) -> None:
    assert classify_licence(text) == "refused"
    assert license_problem(text, "free path here") is not None
    assert license_problem(text, None) is not None


@pytest.mark.parametrize(
    "text",
    [
        "CC BY-SA 4.0",
        "ODbL",
        "Open Database License (ODbL) v1.0",
    ],
)
def test_bug_h_fix_keeps_share_alike(text: str) -> None:
    assert classify_licence(text) == "share-alike"


@pytest.mark.parametrize(
    "text",
    [
        "Data provided by Rhode Island and Sand County",
        "University of Illinois/NCSA Open Source License",
        "NCSA survey of sand and nand gate counts in NC",
        "CC BY 4.0, sand and gravel pits",
        "Creative Commons Attribution 4.0, sandpit survey",
    ],
)
def test_bug_h_fix_does_not_refuse_plain_words(text: str) -> None:
    assert classify_licence(text) == "unclassified"
    assert license_problem(text, "free path here") is None


# Review round 6 (V03 WP1, BUG-J): the round 5 glued NC or ND rules backtracked over
# every split of one long token, so one form submission of "cc by " + "nc" * 16000 +
# "x" took about 13 s (quadratic). Each hostile shape must now scale linearly in
# classify_licence and in license_problem (which checks the add-layer form field).
# Project lead fix 2026-11-14 (team lead OK): a fixed wall-clock limit failed when other
# work loaded the Mac, so the check is a growth ratio (best of several runs at n and
# 10 n; linear gives about 10, quadratic about 100) plus a loose ceiling that still
# catches the old 13 s case.
BUG_J_N = 16000
BUG_J_BUILDERS = {
    "cc by nc": lambda n: "cc by " + "nc" * n + "x",
    "by ncsa": lambda n: "by " + "ncsa" * n + "x",
    "cc nc": lambda n: "cc " + "nc" * n + "x",
    "CC BY 4.0 nc": lambda n: "CC BY 4.0 " + "nc" * n + "x",
    "Creative Commons Attribution nd": lambda n: (
        "Creative Commons Attribution " + "nd" * n + "q"
    ),
    "by spaced": lambda n: "by " * n + "x",
    "cc spaced sa": lambda n: "cc " + "sa " * n + "x",
    "attribution glued": lambda n: "attribution" + "sa" * n + "x",
    "creativecommons glued": lambda n: "creativecommons" + "ncsa" * n + "x",
    "names spaced": lambda n: "CC BY " + "sa nc " * n + "x",
}

# Growth over a 10x larger input: linear is about 10 (measured 10.0 at load 14),
# quadratic about 100. 40 leaves room for timer noise and still fails on quadratic.
_MAX_GROWTH = 40.0


def _seconds(func, *args) -> float:  # type: ignore[no-untyped-def]
    # Lead (2026-11-22, load 165): the CPU time of this thread, not the wall clock. Wall
    # time also counts the time other programs hold the cores, which at a high load made
    # the 1 MB run 40 to 72 times the 100 KB one while each did the same work; the
    # thread's CPU time counts only the steps the regex takes.
    import time

    start = time.thread_time()
    func(*args)
    return time.thread_time() - start


def _best(func, *args, runs: int = 5) -> float:  # type: ignore[no-untyped-def]
    # The fastest of several runs: load from other programs only ever adds time.
    return min(_seconds(func, *args) for _ in range(runs))


_CALLS = (
    (classify_licence, ()),
    (license_problem, ("free path",)),
    (license_problem, (None,)),
)


def _assert_linear(build, small: int, ceiling: float, name: str, calls=_CALLS) -> None:  # type: ignore[no-untyped-def]
    short, long_ = build(small), build(small * 10)
    classify_licence("cc by nc")  # warm-up
    for func, extra in calls:
        # A floor of 20 microseconds keeps a near-zero short time from inflating
        # the ratio.
        t_short = max(_best(func, short, *extra), 2e-5)
        # The long input is timed again (up to 5 times, keeping the fastest) only
        # while it fails, so a quiet machine pays for one long run and a busy one
        # gets retries. Each retry also times the short input again, so both sizes
        # are measured under the same load (the cache and core sharing that CPU time
        # still feels).
        t_long = float("inf")
        for _ in range(5):
            t_long = min(t_long, _seconds(func, long_, *extra))
            if t_long < ceiling and t_long / t_short < _MAX_GROWTH:
                break
            t_short = max(min(t_short, _seconds(func, short, *extra)), 2e-5)
        assert t_long < ceiling, (name, func.__name__, extra, t_long)
        growth = t_long / t_short
        assert growth < _MAX_GROWTH, (name, func.__name__, extra, t_short, t_long)


def test_the_linear_time_check_fails_on_a_quadratic_regex() -> None:
    """Lead (2026-11-22): the load-robust timing must not weaken the check. A regex
    that backtracks from every start (x+y on x * n, about n * n / 2 steps; growth
    about 100 over 10 x the input) must fail it."""
    import re

    def quadratic(text: str) -> object:
        return re.search(r"x+y", text)

    with pytest.raises(AssertionError):
        _assert_linear(lambda n: "x" * n, 2000, 60.0, "quadratic", ((quadratic, ()),))


@pytest.mark.parametrize("name", sorted(BUG_J_BUILDERS))
def test_hostile_long_tokens_are_classified_in_linear_time(name: str) -> None:
    _assert_linear(BUG_J_BUILDERS[name], BUG_J_N // 10, 1.0, name)


# Review round 6 (V03 WP1, BUG-I): "Attribution" and "Creative Commons" next to NC or
# ND (separate or glued) were unclassified, so a free path let them in. They name a
# Creative Commons licence and must be refused, with or without a free path (D-2.4).
BUG_I_REFUSED = [
    "Attribution-NC-SA 4.0",
    "Attribution-NC 4.0",
    "Attribution NC",
    "Attribution-ND",
    "Creative Commons NC",
    "creativecommonsbyncsa",
    "Creative Commons AttributionNC",
    "CREATIVE COMMONS ATTRIBUTIONNCSA 4.0 INTERNATIONAL",
    "Attribution-ND-SA",
    "attributionnd",
    "ccattributionnc",
    "Creative Commons ND 4.0",
    "CreativeCommons-NC-SA",
    "Creative Commons Attribution SA NC 4.0",
    # LOW edge cases from the round 6 check.
    "CC BY-N-C",
    "CC BY 4.0 N.C.",
    "CC BY-NoComm",
    "CC BY-NonComm 4.0",
    "CCSAND",
    "CC BY 4.0 SAND",
    "CC BY 4.0SAND-4.0",
    "Creative Commons Attribution SAND 4.0 International",
    "CC BY-NCIGO",
    "ccbyncsaigo",
]


@pytest.mark.parametrize("text", BUG_I_REFUSED)
def test_attribution_or_creative_commons_next_to_nc_or_nd_is_refused(
    text: str,
) -> None:
    assert classify_licence(text) == "refused"
    for free_path in ("Anyone can download it from the portal for free.", None):
        problem = license_problem(text, free_path)
        assert problem is not None and problem.startswith("refused:"), text


@pytest.mark.parametrize(
    "text",
    [
        "Attribution: Sand County GIS",
        "Creative Commons Attribution 4.0, NCAA data",
        "CC BY 4.0, sanctioned survey",
        "Creative Commons Attribution 4.0, sand and gravel",
        "cc sand",
        "attribution required",
    ],
)
def test_bug_i_fix_does_not_refuse_plain_words(text: str) -> None:
    assert classify_licence(text) == "unclassified"
    assert license_problem(text, "free path here") is None


def test_attribution_required_with_an_allowlisted_licence_keeps_its_handling() -> None:
    # Not an exact identifier, so unclassified as before; accepted with a free path.
    assert classify_licence("CC BY 4.0, attribution required") == "unclassified"
    assert license_problem("CC BY 4.0, attribution required", "free path") is None


# The run 13 checker grid (V03 WP1 round 5): every NC or ND part set, separator,
# prefix, suffix and letter case. The full grid has 399,168 variants; a fixed stride
# keeps a spread sample of about 4,000 so the suite stays fast.
def _nc_nd_grid() -> list[str]:
    import itertools

    parts_sets = [
        ["nc"],
        ["nd"],
        ["nc", "sa"],
        ["sa", "nc"],
        ["nd", "sa"],
        ["sa", "nd"],
        ["nc", "nd"],
        ["nd", "nc"],
        ["nc", "nd", "sa"],
        ["sa", "nc", "nd"],
        ["nd", "sa", "nc"],
    ]
    seps = [
        "", "-", " ", "_", ".", "/", "+", "|", ":", "\u2013", "\u2014", "\u00a0",
        "\u2010", "\u2011", "(", ") (", "  ", "\t", "\n", ", ", "&",
    ]  # fmt: skip
    pre = [
        "CC BY", "CC-BY", "CCBY", "ccby", "cc by", "Creative Commons BY",
        "Creative Commons Attribution", "CC", "by", "BY", "Attribution",
        "https://creativecommons.org/licenses/by", "creativecommons.org/licenses/by",
        "CC BY 4.0", "CC0 BY", "CC 4.0 BY",
    ]  # fmt: skip
    post = ["", "4.0", "40", "4", "-4.0", " 4.0 International", "/4.0/", "3.0 US"]
    post.append("IGO")
    out = []
    for p, ps, s, q, case in itertools.product(
        pre, parts_sets, seps, post, (str.upper, str.lower, str.title)
    ):
        body = s.join(ps)
        for t in (p + s + body + s + q, p + s + body + q, p + body + q, p + s + body):
            out.append(case(t))
    return out


def test_sampled_nc_nd_grid_is_refused_with_and_without_a_free_path() -> None:
    grid = _nc_nd_grid()
    assert len(grid) == 399_168
    bad = [
        t
        for t in grid[::89]
        if classify_licence(t) != "refused"
        or license_problem(t, "free path") is None
        or license_problem(t, None) is None
    ]
    assert bad == []


# Review round 7 (V03 WP1, BUG-K): a text is refused when it has any NC or ND token
# and any CC-family word (cc, creative commons, attribution, attrib, by, sharealike,
# share alike, and glued forms), anywhere and in either order. Before the fix the
# share-alike fallback took "Attribution-ShareAlike-NC 4.0" (so it entered data.lock
# with no free path) and "NC-BY 4.0" plus a free path was accepted. The team lead
# accepts that a plain text with "by" and an "nc" or "nd" token ("Data for NC by
# county") is now refused: it fails closed.
BUG_K_REFUSED = [
    "Attribution-ShareAlike-NC 4.0",
    "Attribution ShareAlike ND 4.0",
    "ShareAlike NC 4.0",
    "Attribution ShareAlike, NC",
    "Attribution Share-Alike NoComm",
    "Attribution-Non Comm-ShareAlike",
    "Attribution 4.0 NC",
    "Attribution 4.0 (NC)",
    "Attribution 4.0 International NC",
    "BY 4.0 NC",
    "CC 4.0 NC",
    "NC-Attribution 4.0",
    "ND-Attribution 4.0",
    "NC-BY 4.0",
    "ND BY",
    "NC-SA-BY",
    "SA-NC-BY 4.0",
    "Attribution-NonComm 4.0",
    "Attribution Non-Comm",
    "CC BY-Non-Comm 4.0",
    "Attrib-NC 4.0",
    "Attribution required. NC.",
    "NC-SA 4.0",
    "NC-ND 4.0",
    "Data for NC by county",
    "attributionnc",
    "NCAttribution 4.0",
    "ncby",
    "ccbync",
    "ccbyndsa",
    "creativecommonsnd",
    "Attribution-ND-ShareAlike",
    "Share Alike ND",
    "NC share alike",
    "sharealike nc",
    "SA-NC 4.0",
    "ND SA",
]


@pytest.mark.parametrize("text", BUG_K_REFUSED)
def test_bug_k_nc_or_nd_with_a_cc_word_is_refused_in_any_order(text: str) -> None:
    assert classify_licence(text) == "refused"
    for free_path in ("Anyone can download it from the portal for free.", None):
        problem = license_problem(text, free_path)
        assert problem is not None and problem.startswith("refused:"), text


@pytest.mark.parametrize(
    "text",
    [
        "CC BY-SA 4.0",
        "Creative Commons Attribution-ShareAlike 4.0 International",
        "ODbL",
    ],
)
def test_bug_k_fix_keeps_share_alike(text: str) -> None:
    assert classify_licence(text) == "share-alike"
    assert license_problem(text, None) is None


@pytest.mark.parametrize(
    "text",
    [
        "CC-BY-4.0",
        "CC BY 4.0",
        "Creative Commons Attribution 4.0 International",
        "CC-BY-3.0-US",
        "https://creativecommons.org/licenses/by/4.0/",
    ],
)
def test_bug_k_fix_keeps_attribution(text: str) -> None:
    assert classify_licence(text) == "attribution"


@pytest.mark.parametrize(
    "text",
    [
        "University of Illinois/NCSA Open Source License",
        "Attribution required, thanks",
        "Shared by the survey office",
        "Nearby sand and gravel pits",
        "NCAA data",
        "Sanctioned survey, by the county",
        "cc sand",
    ],
)
def test_bug_k_fix_does_not_refuse_texts_without_both_tokens(text: str) -> None:
    assert classify_licence(text) == "unclassified"


# The run 16 checker grid (V03 WP1 round 6): CC-family words and NC or ND spellings in
# every order, with share-alike, versions, URLs and fullwidth forms. The full grid has
# 407,226 variants; a fixed stride keeps a spread sample of about 4,000.
def _cc_nc_nd_grid() -> list[str]:
    import random

    nc = [
        "NonCommercial", "Non-Commercial", "Non Commercial", "NC", "N.C.", "nc",
        "Noncomm", "NonComm", "Non-Comm", "Non Comm", "NonCom", "Non-Com", "NComm",
        "N-C", "N/C", "(NC)", "Non-Commerical", "NonCommerical", "Non commercially",
        "Non-commercial use",
    ]  # fmt: skip
    nd = [
        "NoDerivatives", "NoDerivs", "No-Derivatives", "No Derivatives", "ND", "N.D.",
        "nd", "No Derivative Works", "NoDeriv", "No-Deriv", "N-D", "(ND)",
        "NoDerivitives", "No Derivitive",
    ]  # fmt: skip
    sa = ["", "ShareAlike", "Share-Alike", "SA", "sa"]
    names = [
        "Attribution", "BY", "CC BY", "CC-BY", "Creative Commons Attribution",
        "Creative Commons", "CC", "by", "Attrib", "Attribution International",
    ]  # fmt: skip
    ver = [
        "", "4.0", "3.0", "2.0", "3.0 IGO", "IGO", "4.0 International",
        "2.5 Generic", "-4.0", "v4", "4",
    ]  # fmt: skip
    sep = ["-", " ", "_", "/", "\u2013", "\u2014", "\u2010", ". ", ", ", "+", ""]
    rnd = random.Random(3)  # noqa: S311 (fixed seed, a test grid, not crypto)
    out: list[str] = []
    for name in names:
        for parts in (
            [[x] for x in nc]
            + [[x] for x in nd]
            + [[x, y] for x in nc[:8] for y in nd[:6]]
        ):
            for share in sa:
                for order in range(3):
                    seq = [name, *parts, *([share] if share else [])]
                    if order == 1:
                        seq = [name, *([share] if share else []), *parts]
                    if order == 2:
                        seq = [*parts, name, *([share] if share else [])]
                    for version in ver:
                        joiner = rnd.choice(sep)
                        text = joiner.join(seq) + (" " + version if version else "")
                        out.extend((text, text.upper(), text.lower()))
    for kind in (
        "by-nc", "by-nd", "by-nc-sa", "by-nc-nd", "by-sa-nc", "by-nd-nc", "bync",
        "byncsa", "by-ncsa", "nc", "nd", "by_nc",
    ):  # fmt: skip
        for tail in (
            "4.0", "3.0/igo", "3.0/us", "2.0/uk", "3.0/igo/legalcode",
            "4.0/legalcode", "4.0/legalcode.es", "4.0/deed.en",
            "4.0/deed.en?ref=chooser-v1", "4.0/?x=1#frag", "3.0/igo/deed.fr#a",
        ):  # fmt: skip
            for host in (
                "https://creativecommons.org/licenses/",
                "http://creativecommons.org/licenses/",
                "creativecommons.org/licenses/",
                "//creativecommons.org/licenses/",
                "https://www.creativecommons.org/licenses/",
            ):
                url = host + kind + "/" + tail
                out.extend((url, url.upper()))
    return out


def test_sampled_cc_nc_nd_grid_is_refused_with_and_without_a_free_path() -> None:
    grid = _cc_nc_nd_grid()
    assert 300_000 < len(grid) < 500_000
    bad = [
        t
        for t in grid[::101]
        if classify_licence(t) != "refused"
        or license_problem(t, "free path") is None
        or license_problem(t, None) is None
    ]
    assert bad == []


# Review round 7 (BUG-K): the new CC-word and NC-token rules stay linear. Each 1 MB
# hostile text must scale linearly in classify_licence and in license_problem: the
# growth ratio from 100 KB to 1 MB stays under _MAX_GROWTH and 1 MB stays under 5 s
# (about 0.2 s measured; project lead fix 2026-11-14, as for BUG-J above).
_MB = 1_000_000
BUG_K_BUILDERS = {
    "by spaced": lambda m: "by " * (m // 3),
    "nc spaced": lambda m: "nc " * (m // 3),
    "by nc spaced": lambda m: "by nc " * (m // 6),
    "attrib glued": lambda m: "attrib" * (m // 6) + "x",
    "attributionby glued": lambda m: "attributionby" * (m // 13) + "x",
    "sa glued": lambda m: "sa" * (m // 2) + "x",
    "ccbysa glued": lambda m: "ccbysa" * (m // 6) + "x",
    "creativecommons glued": lambda m: "creativecommons" * (m // 15) + "x",
    "nc glued": lambda m: "nc" * (m // 2) + "x",
    "sand spaced": lambda m: "sand " * (m // 5),
    "n c spaced": lambda m: "n c " * (m // 4),
    "non comm spaced": lambda m: "non comm " * (m // 9),
    "share alike spaced": lambda m: "share alike " * (m // 12),
    "sa nc pairs": lambda m: "sa nc " * (m // 6),
    "nc sa pairs": lambda m: "nc sa " * (m // 6),
    "unit soup": lambda m: "ccbyscsancndigo" * (m // 15) + "x",
    "sharealike glued": lambda m: "sharealike" * (m // 10) + "x",
    "by then long token": lambda m: "by " + "q" * m,
}


@pytest.mark.parametrize("name", sorted(BUG_K_BUILDERS))
def test_bug_k_patterns_run_in_linear_time_on_one_megabyte(name: str) -> None:
    _assert_linear(BUG_K_BUILDERS[name], _MB // 10, 5.0, name)


# Team lead decision, 2026-11-06 (V03 WP1 run 19): the block-list loop ends. A usable
# class comes only from an exact match with the reviewed ALLOW_LIST (or a reviewed
# real-text hash); every other text is unclassified or refused. The tests below pin the
# table, every spelling of every entry, the extra-token property, and that acceptance
# never depends on the refused patterns.
from b2p import manifests as _m  # noqa: E402
from b2p.manifests import ALLOW_LIST, allow_list_key  # noqa: E402

SHARE_ALIKE_IDS = {
    "CC-BY-SA-4.0", "CC-BY-SA-3.0", "CC-BY-SA-3.0-IGO", "CC-BY-SA-2.5",
    "CC-BY-SA-2.0", "ODbL-1.0",
}  # fmt: skip
EXPECTED_TABLE = {
    **dict.fromkeys(
        ["CC0-1.0", "PDDL-1.0", "Public Domain", "Public Domain Mark 1.0",
         "U.S. Government Work", "MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0"],
        "permissive",
    ),
    **dict.fromkeys(
        ["CC-BY-4.0", "CC-BY-3.0", "CC-BY-3.0-US", "CC-BY-2.5", "CC-BY-2.0",
         "ODC-By-1.0"],
        "attribution",
    ),
    **dict.fromkeys(SHARE_ALIKE_IDS, "share-alike"),
}  # fmt: skip


def test_allow_list_is_exactly_the_reviewed_entries_with_sources() -> None:
    assert {e.spdx_id: e.licence_class for e in ALLOW_LIST} == EXPECTED_TABLE
    for e in ALLOW_LIST:
        assert "https://" in e.source, e.spdx_id
        assert "accessed 2026-11-06" in e.source, e.spdx_id
        # Only pages that were fetched are cited: the SPDX list page, not the per-id
        # pages, which nobody fetched (team lead review, 2026-11-07).
        assert "spdx.org/licenses/" + e.spdx_id + ".html" not in e.source, e.spdx_id
        assert e.spdx_id in e.spellings, e.spdx_id
        assert len(e.spellings) >= 1, e.spdx_id


def _spellings() -> list[tuple[str, str, str]]:
    return [(e.spdx_id, s, e.licence_class) for e in ALLOW_LIST for s in e.spellings]


def test_every_listed_spelling_gets_its_class() -> None:
    rows = _spellings()
    assert len(rows) >= 150
    for spdx, text, cls in rows:
        assert classify_licence(text) == cls, (spdx, text)
        assert classify_licence(text.upper()) == cls, (spdx, text)
        assert classify_licence("  " + text + " \n") == cls, (spdx, text)
        assert license_problem(text, None) is None, (spdx, text)


@pytest.mark.parametrize(
    ("text", "cls"),
    [
        ("CC BY-SA 4.0", "share-alike"),
        ("Creative Commons Attribution-ShareAlike 4.0 International", "share-alike"),
        ("https://creativecommons.org/licenses/by-sa/4.0/", "share-alike"),
        ("http://creativecommons.org/licenses/by-sa/4.0/legalcode", "share-alike"),
        ("https://creativecommons.org/licenses/by-sa/3.0/igo/deed.en", "share-alike"),
        ("ODbL", "share-alike"),
        ("Open Database License (ODbL) v1.0", "share-alike"),
        ("CC BY 3.0 US", "attribution"),
        ("CC BY 2.5", "attribution"),
        ("https://opendatacommons.org/licenses/by/1-0/", "attribution"),
        ("https://opendatacommons.org/licenses/pddl/1-0/", "permissive"),
        ("https://creativecommons.org/publicdomain/zero/1.0/", "permissive"),
        ("https://creativecommons.org/publicdomain/mark/1.0/", "permissive"),
        ("MIT License", "permissive"),
        ("Apache License, Version 2.0", "permissive"),
        ("Creative Commons Zero v1.0 Universal", "permissive"),
    ],
)
def test_named_table_spellings(text: str, cls: str) -> None:
    assert classify_licence(text) == cls


def test_noise_words_are_dropped_exactly_and_nothing_else() -> None:
    assert allow_list_key("MIT License") == allow_list_key("MIT")
    assert allow_list_key("MIT Licence") == allow_list_key("mit")
    assert allow_list_key("CC BY 4.0 International") == allow_list_key("CC BY 4.0")
    assert allow_list_key("CC0 version 1.0") == allow_list_key("CC0 1.0")
    assert allow_list_key("CC0 v1.0") == allow_list_key("CC0 1.0")
    assert allow_list_key("MIT v") != allow_list_key("MIT")  # v not before a number
    assert allow_list_key("MIT only") != allow_list_key("MIT")
    assert classify_licence("MIT v") == "unclassified"


WORDS = (  # noqa: SIM905
    "nc nd nonderiv nonresale only government internal not no except sand igo 1 x sa "
    "by cc commercial non use derivative derivatives noncommercial share alike "
    "attribution creative commons public domain mark zero universal unported generic "
    "united states us open data database odbl odc pddl mit bsd apache clause "
    "simplified "
    "new revised or and with without for of the this that any all rights reserved "
    "proprietary restricted limited personal educational research internal private "
    "confidential permission required request fee paid subscription login free "
    "modified modifications changes redistribution resale sale sold sell commercially "
    "profit nonprofit organizations organisations agencies federal state county city "
    "local municipal licensed licensee licensor terms conditions notice warranty "
    "disclaimer liability copyright copyrighted owner owned author authors credit "
    "credited citation cited source sources dataset database tables records archive "
    "mirror copy copies copying distribute distribution distributed publish published "
    "publication reproduce reproduced reproduction adapt adaptation adapted remix "
    "transform build upon material materials content contents work works program "
    "software code data information service services website web page pages site "
    "2 3 4 5 0 10 2020 2026 a b c d e f g h i j k l m n p q r s t u w y z "
    "first second third fourth also but if when then none some"
).split()
WORDS = list(dict.fromkeys(WORDS))
assert len(WORDS) >= 200, len(WORDS)


def test_any_extra_token_on_any_table_text_leaves_the_usable_classes() -> None:
    legit = set(_m.LICENCE_IDENTIFIERS)
    n = 0
    for spdx, text, _cls in _spellings():
        for w in WORDS:
            for t in (text + " " + w, w + " " + text, text + "-" + w, w + "/" + text):
                if allow_list_key(t) in legit:
                    continue  # the extra word made another reviewed spelling
                n += 1
                assert classify_licence(t) not in USABLE + ("share-alike",), (spdx, t)
                assert license_problem(t, None) is not None, (spdx, t)
    assert n > 100_000


def test_extra_token_cases_that_make_another_reviewed_entry_are_few() -> None:
    assert classify_licence("CC BY 3.0 us") == "attribution"  # CC-BY-3.0-US spelling
    assert classify_licence("CC BY-SA 3.0 igo") == "share-alike"
    assert classify_licence("CC BY 3.0 igo") == "unclassified"
    assert classify_licence("CC BY 4.0 sand") == "refused"  # SA plus ND reading


BLOCKLIST_REPRO = [
    "CCBYNCSA4.0", "CC BY-NCSA 4.0",  # BUG-H
    "Attribution-NC-SA 4.0",  # BUG-I
    "cc by " + "nc" * 16000 + "x",  # BUG-J
    "Attribution-ShareAlike-NC 4.0", "NC-BY 4.0",  # BUG-K
    "CC BY-SA NonDerivatives 4.0", "CC BY nonderiv",  # BUG-L
    "Attribution-ShareAlike-NonDeriv 4.0", "NonDerivs CC BY-SA",
    "CC BY-SA nonresale", "CC BY nonresale",
    "NChttps://creativecommons.org/licenses/by/4.0/",
]  # fmt: skip


@pytest.mark.parametrize("text", BLOCKLIST_REPRO)
def test_run_19_repro_texts_are_not_usable_and_are_refused(text: str) -> None:
    assert classify_licence(text) not in USABLE + ("share-alike",)
    assert license_problem(text, None) is not None
    if classify_licence(text) == "refused":
        assert license_problem(text, "Free at https://example.gov/data") is not None
    assert _best(classify_licence, text, runs=3) < 0.05


class _Never:
    def search(self, *_a: object) -> None:
        return None


def test_acceptance_never_depends_on_the_refused_patterns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    texts = BLOCKLIST_REPRO + _nc_nd_grid()[::997] + _cc_nc_nd_grid()[::997]
    texts += [BTS_NC, "CC BY-NC 4.0", "MIT; no modifications", "Public Domain NC"]
    texts += [t + " nc" for _s, t, _c in _spellings()]
    texts += ["nc " + t for _s, t, _c in _spellings()]
    monkeypatch.setattr(_m, "_REFUSED", _Never())
    monkeypatch.setattr(_m, "_CC_WORD", _Never())
    monkeypatch.setattr(_m, "_NC_TOKEN", _Never())
    monkeypatch.setattr(_m, "_NAMES_CC", _Never())
    monkeypatch.setattr(_m, "_has_restriction_word", lambda _n: False)
    for t in texts:
        assert classify_licence(t) == "unclassified", t
        assert license_problem(t, None) is not None, t


def test_share_alike_pattern_fallback_is_gone() -> None:
    for t in ["Free for all. ShareAlike applies.", "see ODbL notes", "Open Database",
              "CC BY-SA", "BY-SA 4.0 data", "Attribution-ShareAlike"]:  # fmt: skip
        assert classify_licence(t) == "unclassified", t
    assert not hasattr(_m, "_SHARE_ALIKE")
