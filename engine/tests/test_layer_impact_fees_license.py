# These tests check the impact-fees manifest license field: verbatim reuse terms where a
# publisher host states them, else the exact "no license stated by publisher" form.
# Session 03 made them after the 2026-10-05 review found the field fit neither form.
import re
from urllib.parse import urlsplit

import yaml
from b2p.manifests import load_layer
from synth import REAL_LAYERS
from test_layer_impact_fees import LAYER

NO_LICENSE = re.compile(
    r"no license stated by publisher \(checked (https://[^\s,]+, )*https://[^\s,]+"
    r" on \d{4}-\d{2}-\d{2}\)"
)


def license_text() -> str:
    return load_layer(REAL_LAYERS / LAYER / "manifest.yaml").license


def source_hosts() -> set[str]:
    rows = yaml.safe_load((REAL_LAYERS / LAYER / "fees.yaml").read_text("utf-8"))
    text = yaml.safe_dump(rows)
    urls = re.findall(r"https?://[^\s'\")]+", text)
    return {urlsplit(u).hostname or "" for u in urls}


def test_license_holds_the_exact_no_license_form_with_urls_and_a_date() -> None:
    assert NO_LICENSE.search(license_text())


def test_license_names_every_publisher_host_behind_the_fee_rows() -> None:
    text = license_text()
    missing = [h for h in sorted(source_hosts()) if f"https://{h}/" not in text]
    assert missing == []


def test_license_quotes_the_municode_terms_of_use_verbatim() -> None:
    assert (
        '"Any unauthorized reproduction, publication, further distribution or public '
        "exhibition of the materials provided on the Solutions, in whole or in part, "
        'is strictly prohibited."' in license_text()
    )


def test_license_quotes_the_tampa_copy_restrictions_verbatim() -> None:
    assert (
        '"Data on this system is public information and is generally available to '
        "copy or distribute." in license_text()
    )


def test_license_keeps_the_public_records_law_only_as_a_quoted_fact() -> None:
    text = license_text()
    quote = '"It is the policy of this state that all state, county, and municipal'
    assert quote in text
    assert "not checked" not in text


def test_the_reviewed_text_is_fetch_only_and_never_ships() -> None:
    # Team lead ruling 2026-11-16 ("Yes, fetch-only"): the fee facts are used in runs
    # and pinned in data.lock, but no impact-fees document or table ships (D-4.9).
    from b2p.manifests import REVIEWED_LICENCES, classify_licence, ships

    text = license_text()
    assert classify_licence(text) == "fetch-only"
    assert not ships("fetch-only")
    entry = next(e for e in REVIEWED_LICENCES.values() if "impact-fees" in e.layers)
    assert "2026-11-16" in entry.note


def test_one_changed_letter_drops_the_text_out_of_the_reviewed_class() -> None:
    from b2p.manifests import classify_licence

    text = license_text().replace("public records", "public recordz", 1)
    assert classify_licence(text) != "fetch-only"
