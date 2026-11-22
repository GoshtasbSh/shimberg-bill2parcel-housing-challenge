"""This script registers the backtest pass rule (D-4.8, TL1) in protocol.yaml.

It reads the simulation tables that tools/v26_passrule_sim.py wrote, checks the
false-pass limit at rho-hat for every between-origin SD of the 67-county cells, puts
that evidence beside the rule, registers it with b2p.passrule.register and prints the
new protocol sha. Session V26 (WP1) made it. Usage: uv run python -I
tools/v26_register_pass_rule.py <sim.json> --rho-hat R --rho-years N [--dry-run].
"""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from b2p import passrule, passrule_sim, protocol
from b2p.rules import read_yaml

RHO_SOURCE = (
    "V20 fitted rho_y pooled (b2p.fit_inputs.rho_y, lag-1 correlation of annual "
    "fit-year unit residuals, Alachua 4 years; session-V20.md WP3): a proxy for the "
    "D-4.8 coverage-residual rho-hat, labelled estimate"
)


def evidence(sim: dict, raw: bytes, rho: float, years: int) -> dict:  # type: ignore[type-arg]
    """Return the evidence block: verdict at rho-hat, rows at the CI upper end."""
    lo, hi = passrule_sim.rho_ci(rho, years, 0.80)
    rows = sim["state"]["rows"]
    near = sorted({r["rho"] for r in rows}, key=lambda x: abs(x - hi))[0]
    sds = sorted({r["sd"] for r in rows})
    at = [passrule_sim.register_verdict(rows, rho, s) for s in sds]
    up = [passrule_sim.register_verdict(rows, near, s) for s in sds]

    def pick(r: float, cov: float) -> dict:  # type: ignore[type-arg]
        return {
            str(x["sd"]): x["pass_rate"] for x in rows
            if x["rho"] == r and x["coverage"] == cov
        }  # fmt: skip

    return {
        "rho_hat": rho, "rho_hat_ci80": [round(lo, 4), round(hi, 4)],
        "rho_hat_source": RHO_SOURCE, "rho_ci_upper_row": near,
        "sim_sha256": hashlib.sha256(raw).hexdigest(), "sims": sim["sims"],
        "seed": sim["seed"], "cells_state": sim["state"]["cells"],
        "cells_alachua": sim["alachua"]["cells"],
        "power_at_080_by_sd": pick(rho, 0.80),
        "false_pass_072_by_sd": pick(rho, 0.72),
        "false_pass_088_by_sd": pick(rho, 0.88),
        "margin_false_pass_075_by_sd": pick(rho, 0.75),
        "margin_false_pass_085_by_sd": pick(rho, 0.85),
        "false_pass_ci_upper_max": max(max(v["false_pass"].values()) for v in up),
        "alachua_power_max": max(r["pass_rate"] for r in sim["alachua"]["rows"]),
        "register": all(v["register"] for v in at),
    }  # fmt: skip


def main(argv: list[str]) -> int:
    """Register (or with --dry-run only print) and print the new sha."""
    if not argv or "--rho-hat" not in argv or "--rho-years" not in argv:
        print("usage: v26_register_pass_rule.py <sim.json> --rho-hat R --rho-years N")
        return 64
    raw = Path(argv[0]).read_bytes()
    rho = float(argv[argv.index("--rho-hat") + 1])
    years = int(argv[argv.index("--rho-years") + 1])
    ev = evidence(json.loads(raw), raw, rho, years)
    data: dict[str, Any] = dict(read_yaml(protocol.PROTOCOL))
    sec = passrule.section(methods_default=dict(data["methods_default"]))
    print(json.dumps(ev, indent=1))
    print("register:", "yes" if ev["register"] else "no")
    if "--dry-run" in argv:
        return 0
    print("old protocol sha:", protocol.check())
    print("new protocol sha:", passrule.register(sec, ev))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
