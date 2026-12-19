"""A3 audit (lead, 2026-11-22): every engine command that runs a county's data from a
run folder (reproduce, run sweep, run variant, sensitivity) refuses a run whose
counties are not Alachua (11) unless B2P_STATEWIDE=1, as --counties already does; and
no fetch pulls a single download over 100 MB without --allow-large (CLAUDE.md: ask
before any single download over 100 MB). The unlock is set only by monkeypatch here.
Session V20-alachua made them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from b2p import cli, registry


@pytest.fixture(autouse=True)
def _local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)


def _run(tmp: Path, counties: list[int]) -> Path:
    folder = tmp / "run"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"counties": counties}))
    return folder


def _commands(folder: Path) -> list[list[str]]:
    return [
        ["reproduce", str(folder)],
        ["reproduce", str(folder / "manifest.json")],
        ["run", "sweep", str(folder)],
        ["run", "variant", "--parent", str(folder), "--layers=-zoning-verified"],
        ["sensitivity", "--run", str(folder)],
    ]


def test_a_run_of_another_county_is_refused_by_every_run_folder_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _run(tmp_path, [1, 11])
    for argv in _commands(folder):
        assert cli.main(argv) == 2, argv
        err = capsys.readouterr().err
        assert "Alachua only" in err and "B2P_STATEWIDE=1" in err, argv


def test_the_unlock_and_an_alachua_run_pass_the_county_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "a").mkdir()
    alachua = _run(tmp_path / "a", [11])
    for argv in _commands(alachua):
        cli.main(argv)  # fails later (no real run), never on the county guard
        assert "Alachua only" not in capsys.readouterr().err, argv
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    (tmp_path / "o").mkdir()
    other = _run(tmp_path / "o", [1])
    for argv in _commands(other):
        cli.main(argv)
        assert "Alachua only" not in capsys.readouterr().err, argv


class _Fetched(Exception):
    """A patched registry fetch was reached."""


def test_a_layer_listing_a_download_over_100_mb_needs_allow_large(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # nal-prior-dor lists one 872,657,414-byte statewide zip (layers/nal-prior-dor)
    calls: list[str] = []

    def record(layer_id: str, *a: Any, **k: Any) -> Any:
        calls.append(layer_id)
        raise _Fetched

    monkeypatch.setattr(registry, "fetch_layer", record)
    assert cli.main(["data", "fetch", "nal-prior-dor"]) == 1
    err = capsys.readouterr().err
    assert "100 MB" in err and "--allow-large" in err and "872,657,414" in err
    assert calls == []  # refused before any fetch
    cli.main(["data", "fetch", "nal-prior-dor", "--allow-large"])
    assert calls == ["nal-prior-dor"]
    cli.main(["data", "fetch", "zoning-rules"])  # a small layer is not asked about
    assert calls == ["nal-prior-dor", "zoning-rules"]


def test_fetch_all_skips_over_100_mb_layers_unless_allow_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Any] = []

    def capture(counties: Any, max_bytes: Any = None, **k: Any) -> list[Any]:
        seen.append(max_bytes)
        return []

    monkeypatch.setattr(registry, "fetch_all", capture)
    cli.main(["data", "fetch", "--all"])
    cli.main(["data", "fetch", "--all", "--sample"])
    cli.main(["data", "fetch", "--all", "--allow-large"])
    assert seen == [registry.SAMPLE_MAX_BYTES, registry.SAMPLE_MAX_BYTES, None]


def test_a_skipped_layer_names_the_command_that_fetches_it_on_purpose() -> None:
    state = next(s for s in registry.scan() if s.id == "nal-prior-dor")
    text = registry.skipped_problem(state)
    assert "872,657,414" in text
    assert "b2p data fetch nal-prior-dor --counties 11 --allow-large" in text


def test_the_readme_says_make_fetch_skips_large_downloads() -> None:
    root = Path(__file__).resolve().parents[2]
    readme = (root / "README.md").read_text(encoding="utf-8")
    row = next(x for x in readme.splitlines() if x.startswith("| `make fetch` |"))
    assert "100 MB" in row and "--allow-large" in row


# --- checker lows (lead, 2026-11-22) ----------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"counties": None},
        {"counties": "11"},
        {"counties": 11},
        [],
        {"counties": []},
        {"counties": [[11]]},
        {"counties": ["11"]},
        {"counties": [True]},
    ],
)
def test_a_manifest_without_a_county_list_is_refused_not_allowed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: Any
) -> None:
    # low 1: a run folder whose manifest names no county list cannot be shown to be
    # Alachua, so it is refused, never let through
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(body))
    for argv in _commands(folder):
        assert cli.main(argv) == 2, (argv, body)
        assert "Alachua only" in capsys.readouterr().err


def test_listed_over_tells_a_small_layer_from_an_over_cap_one(tmp_path: Path) -> None:
    # low 2: side by side, so dropping the size check (the surviving mutant) fails
    root = Path(__file__).resolve().parents[2] / "layers"
    assert registry.listed_over("nal-prior-dor", layers=root) == 872_657_414
    assert registry.listed_over("counties-census", layers=root) is None  # 83,989,800
    assert registry.listed_over("zoning-rules", layers=root) is None  # no entry
    assert registry.listed_over("counties-census", 50_000_000, layers=root) == (
        83_989_800
    )
    assert registry.listed_over("no-such-layer", layers=root) is None


# --- low 3 in the lead's (3') form: no layer can make a single download over 100 MB
# without a listed size (which the fetch then refuses without --allow-large) ---------

CAP = 100_000_000
# Layers that read the network through a capped helper instead of download().
ARCGIS = {"acsc-boundaries", "flood-nfhl", "transit-ntad", "zoning-proxy",
          "zoning-verified"}  # fmt: skip
PBF = {"parcels-fgio-rest"}
RANGE = {"rents-acs"}  # HTTP Range reads of a few KB (b2p.acs_summary), never a body
# Committed-table or local-file layers: no network read at all.
LOCAL = {"impact-fees", "zoning-rules", "parcels-fgio"}
NETWORK_WORDS = ("download(", "b2p.arcgis", "acs_summary", "dor_portal", "urlopen")


def _cap_tokens(path: Path) -> list[str]:
    """Each download() or portal.download() call's byte cap as source text; a cap
    that is the enclosing function's parameter is read at that function's calls."""
    import ast

    def text_of(node: ast.expr) -> str:
        # file_cap(X) is X on this machine (b2p.fetch_scope: any size only on the
        # statewide server, team lead 2026-12-06), so the cap checked here is X.
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) == "file_cap"
            and len(node.args) == 1
        ):
            return ast.unparse(node.args[0])
        return ast.unparse(node)

    tree = ast.parse(path.read_text(encoding="utf-8"))
    owner: dict[int, ast.FunctionDef] = {}
    for f in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for n in ast.walk(f):
            owner[id(n)] = f
    out: list[str] = []
    for n in ast.walk(tree):
        name = getattr(n, "func", None)
        if not isinstance(n, ast.Call) or "download" not in (
            getattr(name, "id", None),
            getattr(name, "attr", None),
        ):
            continue
        kw = {k.arg: k.value for k in n.keywords}
        tok = kw.get("max_bytes") or (n.args[2] if len(n.args) > 2 else None)
        assert tok is not None, f"{path}: a download call with no byte cap"
        text, f = text_of(tok), owner.get(id(n))
        params = [a.arg for a in f.args.args] if f else []
        if text not in params:
            # a cap held in a local name (cap = file_cap(CAP)) is read at its
            # one assignment in the same function
            local = [
                a.value
                for a in (ast.walk(f) if f else [])
                if isinstance(a, ast.Assign)
                and len(a.targets) == 1
                and getattr(a.targets[0], "id", None) == text
            ]
            out.append(text_of(local[0]) if len(local) == 1 else text)
            continue
        i = params.index(text)
        for c in ast.walk(tree):
            if isinstance(c, ast.Call) and getattr(c.func, "id", None) == f.name:
                out += [text_of(c.args[i])] if len(c.args) > i else []
                out += [text_of(k.value) for k in c.keywords if k.arg == text]
    return out


def test_every_layer_download_is_capped_at_100_mb_or_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p import fetch_scope

    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert fetch_scope.file_cap(CAP) == CAP  # off the statewide server: as written
    root = Path(__file__).resolve().parents[2] / "layers"
    seen, bad = set(), []
    for path in sorted(root.glob("*/fetch.py")):
        layer = path.parent.name
        seen.add(layer)
        src = path.read_text(encoding="utf-8")
        tokens = _cap_tokens(path)
        if not tokens:
            if layer in LOCAL:
                assert not any(w in src for w in NETWORK_WORDS), layer
            else:
                assert layer in ARCGIS | PBF | RANGE, f"{layer}: unclassified reader"
            continue
        mod = registry.fetch_function(layer, root).__globals__
        nfip = registry.fetch_function("nfip-policies", root).__globals__
        listed = registry.listed_over(layer, layers=root)
        for tok in tokens:
            value = (nfip if tok.startswith("mod.") else mod)[tok.split(".")[-1]]
            assert isinstance(value, int), (layer, tok)
            # a cap above 100 MB is allowed only where the manifest lists a size
            # over 100 MB, so b2p data fetch refuses it without --allow-large
            if value > CAP and listed is None:
                bad.append((layer, tok, value))
    assert bad == []
    assert seen >= ARCGIS | PBF | RANGE | LOCAL
    from b2p import arcgis, arcgis_pbf

    assert arcgis.MAX_PAGE_BYTES <= CAP and arcgis_pbf.MAX_PAGE_BYTES <= CAP
