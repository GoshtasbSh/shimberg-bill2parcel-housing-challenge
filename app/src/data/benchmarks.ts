// The five handbook benchmark scenarios a run may carry beside its bill (rules/*-benchmark.yaml, their titles). Fix 2026-12-08: the
// engine writes source_status "simulated" on every simulated Figure, benchmarks included, so the pages that looked for
// source_status "benchmark" found none: the home Benchmarks card read "not computed" and the headline was the first Figure in id
// order (adu-benchmark), not the bill. A Figure is a benchmark when its status says so or its scenario is one of these ids.
import type { StateFigure } from "../api/figure";

/** The benchmark scenario ids and their titles, as rules/<id>.yaml names them. */
export const BENCHMARK_TITLES: Readonly<Record<string, string>> = {
  "adu-benchmark": "Handbook benchmark 1: accessory dwelling units by right",
  "missing-middle-benchmark": "Handbook benchmark 2: missing middle housing",
  "transit-benchmark": "Handbook benchmark 3: transit-oriented density",
  "parking-benchmark": "Handbook benchmark 4: parking minimums removed",
  "fees-benchmark": "Handbook benchmark 5: per-unit fees halved",
};

/** True when a Figure is of a benchmark scenario, not the bill. */
export const isBenchmark = (f: Pick<StateFigure, "source_status" | "scenario">): boolean =>
  f.source_status === "benchmark" || Object.hasOwn(BENCHMARK_TITLES, f.scenario);
