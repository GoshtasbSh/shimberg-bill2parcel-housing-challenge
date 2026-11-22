"""This script measures the hazard atoms of a deterministic run once (ARCH-10, B7a-1):
the atom count on the full key, the Arrow IPC file bytes, the cap decision, and the
same with one atom per lot (the upper bound).

Session V17 made it (WP2). Usage: uv run python -I tools/atom_count.py <run folder>
[--place-key]. It reads the run folder and the store run.json names (or
B2P_DATA_DIR) and writes nothing.
"""

import sys
import time
from pathlib import Path

from b2p import atoms as am


def main(argv: list[str]) -> int:
    """Print the measured numbers, one "name value" per line."""
    if not argv:
        print("usage: atom_count.py <run folder> [--place-key]", file=sys.stderr)
        return 64
    run = Path(argv[0])
    place = "--place-key" in argv[1:]
    t = time.perf_counter()
    found = am.run_atoms(run, place_key=place)
    wall = time.perf_counter() - t
    table = am.atom_table(found.atoms)
    by_county, over, layout = am.cap_decision(found.atoms, am.county_fips(found), table)
    size = am.ipc_bytes(table)
    print(f"run {run.name}")
    print(f"place_key {place}")
    print(f"atoms {found.atoms.size}")
    print(f"lots_in_atoms {int(found.atoms.parcels.sum())}")
    print(f"sides {len(found.lots)}")
    print(f"rows {len(found.rows)}")
    print(f"geo_cells {len({r.cell for r in found.rows})}")
    print(f"fee_areas {len({r.fee_area for r in found.rows})}")
    print(f"patterns {len({r.pattern for r in found.rows})}")
    print(f"valid_slots {int(found.atoms.valid.sum())}")
    adu = found.atoms.adu
    print(f"valid_adu {0 if adu is None else int(adu.valid.sum())}")
    print(f"missing_inputs_slots {sum(found.missing.values())}")
    print(f"ipc_bytes {size}")
    print(f"ipc_columns {table.num_columns}")
    print(f"counties {len(by_county)}")
    for fips, b in sorted(by_county.items()):
        print(f"county_ipc_bytes {fips} {b}")
    print(f"cap_bytes {am.CAP_BYTES}")
    print(f"over_cap {over} layout {layout}")
    print(f"build_wall_s {wall:.3f}")
    upper = am.run_atoms(run, place_key=place, group=False)
    up_size = am.ipc_bytes(am.atom_table(upper.atoms))
    print(f"upper_atoms {upper.atoms.size}")
    print(f"upper_ipc_bytes {up_size}")
    print(f"upper_over_cap {up_size > am.CAP_BYTES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
