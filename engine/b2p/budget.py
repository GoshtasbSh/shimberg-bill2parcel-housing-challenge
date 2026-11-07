"""This module holds the D-2.5 memory budget of a run: the one source of its numbers.

Session V08 (review round 1) moved them here from b2p.store, unchanged, so the API can
size the run child's memory cap from the same numbers the engine sizes its chunks
with, without importing the store module (about 145 ms) at API startup. It imports
nothing.
"""

# D-4.1: parcels are cut into blocks of 4096 by global index and a chunk is whole
# blocks, so a chunk size is the parcels per chunk (D-2.5) rounded down to whole blocks.
CHUNK_BLOCK = 4096
# Team lead L-1 (2026-11-07), estimate: D-2.5 caps peak resident memory at 8 GB
# (10^9 bytes) summed over the run child, the API process and a live worker. Measured
# by Session V06 WP3 on the 16 GB Mac (b2p run simulate, default scenarios, 1,024
# draws, SCENARIO_THREADS 4, real Alachua subsets of 25,000, 50,000 and 100,000
# parcels, getrusage maxrss, least squares): run child fixed memory 0.418 and 0.456 GB,
# slope 15,821 and 16,349 bytes per parcel; Alachua API process about 0.44 GB. The
# default takes the higher fixed memory and slope, so the cap holds at both ends.
# The live worker (B10) is not measured yet; the real 250,000+ parcel test is Phase S.
MEMORY_CAP_BYTES = 8 * 10**9
RUN_FIXED_BYTES = 456_000_000
API_BYTES = 440_000_000
BYTES_PER_PARCEL = 16_349
DEFAULT_PARCELS_PER_CHUNK = (
    MEMORY_CAP_BYTES - RUN_FIXED_BYTES - API_BYTES
    # 434,521 (434,176 in whole blocks); about 436,000 (team lead L-1)
) // BYTES_PER_PARCEL
# The most a run child may reach under this model: its share of the cap.
RUN_SHARE_BYTES = MEMORY_CAP_BYTES - API_BYTES
