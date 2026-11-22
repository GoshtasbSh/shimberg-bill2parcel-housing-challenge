"""Write a real `make publish` site of one clearly synthetic 2.x run for the static e2e.

Session V27 made it (static adapter). It builds the synthetic store sample, runs the 2.x
engine with a planted fitted file (the V21 test helpers), runs the beta sweep, marks
the run published with b2p publish-run's code, and publishes it with a fixture k into
the folder given as the only argument. Every number is planted and illustrative, never
real. Run from the repo:
`uv run python app/e2e/static/make_site.py OUT`.
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine" / "tests"))

import yaml  # noqa: E402
from b2p import fitted, pipeline, runs  # noqa: E402
from b2p.publish import add_published_run, publish_site  # noqa: E402
from class_baseline import FIXTURE  # noqa: E402
from synth_store import ILLUSTRATIVE_CHANGES, build_sample  # noqa: E402
from test_v21_run_v2 import DRAWS, SCENARIOS, V2, planted  # noqa: E402

# The planted protocol (V27 item d): the planted fitted file's method keeps its test
# e0, and the run's option rule (smooth_max@2.0.0) gets an e0 above the planted file's
# e range (top 1.0), so the run carries the D-1.39 (d) builder-floor badge and label
# and the site shows them. Planted values, never the registered e0.
FLOOR_E0 = {"max_g@1.0.0": 0.12, "smooth_max@2.0.0": 1.5}


def _protocol(tmp: Path) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    rows = "".join(f"  {m}:\n    e0: {e0}\n" for m, e0 in FLOOR_E0.items())
    path.write_text(f"version: 1\nbeta_floor:\n{rows}", encoding="utf-8")
    sha_path = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha_path


FIXTURE_K = 5  # fixture value only, never the published k (NOT FOUND until counsel)


def _assumptions(data: Path) -> Path:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = data / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def main(out: Path) -> str:
    pipeline.BASELINE = FIXTURE  # the synthetic class baseline of the engine tests
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        data = build_sample(tmp / "data")
        protocol, sha_path = _protocol(tmp)
        runs.FITTED_DIR = tmp / "fitted"
        runs.FITTED_PROTOCOL = (protocol, sha_path)
        written = fitted.write(planted("12001"), runs.FITTED_DIR, protocol, sha_path)
        ws = tmp / "workspace"
        run = runs.run_simulation(
            [11], [*SCENARIOS, "livelocal"], tmp / "cli-runs", draws=DRAWS, seed=7,
            metric="permits_authorized", data=data, assumptions=_assumptions(data),
            fitted={"12001": written.stem.split("-")[1]}, allow_planted=True,
        )  # fmt: skip
        runs.run_sweep(run, data)
        # the documented path (README "Publishing the judged site"): mark, then publish
        add_published_run(ws, run, title="Synthetic sample bill (illustrative)",
                          label="synthetic sample (illustrative)")  # fmt: skip
        cfg = tmp / "publish.yaml"
        cfg.write_text(f"k: {FIXTURE_K}\n", encoding="utf-8")
        # V23: a synthetic run; publish.json states it and the site labels it
        publish_site(ws, out, cfg, allow_synthetic=True)
        return run.name


if __name__ == "__main__":
    print(main(Path(sys.argv[1]).resolve()))
