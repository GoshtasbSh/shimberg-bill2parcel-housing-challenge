"""Checks the methods catalogue the Data and methods page shows (team lead live check
2026-11-23): the model equations as the default option rule states them, and every
registered method with its slot, version, formula, plain gloss and its sources."""

from b2p.public import method_catalog


def test_the_catalogue_lists_every_registered_method_with_its_sources() -> None:
    from b2p import methods

    cat = method_catalog()
    rows = {(m["slot"], m["id"]) for m in cat["methods"]}
    assert rows == {(s, i) for s, d in methods.REGISTRY.items() for i in d}
    defaults = {m["slot"]: m["id"] for m in cat["methods"] if m["default"]}
    assert defaults == dict(methods.DEFAULTS)
    for m in cat["methods"]:
        assert m["formula"] and m["gloss"] and m["version"]
        assert m["sources"], m["id"]


def test_the_equations_follow_the_default_option_rule() -> None:
    cat = method_catalog()
    titles = [e["title"] for e in cat["equations"]]
    assert titles[0] == "Margin of each building option"
    assert titles[-1] == "The bill's effect"
    assert all(e["formula"] and e["source"] for e in cat["equations"])
    # the default option rule (smooth_max) states its own choice equation
    assert not any("argmax g" in e["formula"] for e in cat["equations"])
