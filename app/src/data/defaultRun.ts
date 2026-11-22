// The run a page without ?run_hash= reads (the home page "/", routes.json run_bound false): the bill's latest run. Session F2 made it
// (WP1). Until V28 adds the real bill index it is the FixtureSource's synthetic latest run, and in the Vite mode figma the design run
// served under the F1 harness run_hash (sha256 of "bill2parcel design fixture (not a run)", app/e2e/figma/lib/pack.ts; tested equal).
import bill from "../fixtures/synthetic/public/bill.json";

/** The F1 pixel-harness run_hash (no real run; it passes the ARCH-4 pattern). */
export const FIGMA_RUN_HASH = "2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6";

export function defaultRunHash(): string {
  if (import.meta.env.MODE === "figma") return FIGMA_RUN_HASH;
  return typeof bill.latest_run_of_bill === "string" ? bill.latest_run_of_bill : "";
}
