// The run a page without ?run_hash= reads (the home page "/", routes.json run_bound false): the bill's latest run. Session F2 made it
// (WP1). Until V28 adds the real bill index it is the FixtureSource's synthetic latest run, and in the Vite mode figma the design run
// served under the F1 harness run_hash (sha256 of "bill2parcel design fixture (not a run)", app/e2e/figma/lib/pack.ts; tested equal).
import { bill, latest_run_of_bill } from "../fixtures/synthetic/public/bill.json";

/** The F1 pixel-harness run_hash (no real run; it passes the ARCH-4 pattern). */
export const FIGMA_RUN_HASH = "2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6";

/** The fixture bill index's route alias (D-3.3 :bill), or undefined when it names none (V30 fresh e2e F1). Only the FixtureSource
 *  reads it (V28b): pages take the alias from the active DataSource's bill(). */
export const fixtureBill = (): string | undefined => bill || undefined;

// Session V27 (static adapter): in the judged static build the default run and bill alias are the first published bill's, read from the
// site's index by main.tsx before the first render (staticSource.boot); "" until then or when nothing is published, never the fixture's.
let staticLatest = "";
let staticBill = "";
let titles: ReadonlyMap<string, string> = new Map();
export function setStaticLatest(run_hash: string | null, bill_alias: string | null = null, bill_titles?: ReadonlyMap<string, string>): void {
  staticLatest = run_hash ?? "";
  staticBill = bill_alias ?? "";
  titles = bill_titles ?? new Map();
}

/** V23 (lead decision 3): a bill's published title (bills.json) by its route alias, else the alias; undefined without one. */
export const billTitle = (alias: string | null | undefined): string | undefined => (alias ? (titles.get(alias) ?? alias) : undefined);

/** The active build's bill alias: the static build's first published bill (set by boot), else the fixture's. The app-wide lazy
 *  source's bill() (context.tsx) is this, so pages read it through DataSource.bill() (V28b x V27). */
export const defaultBill = (): string | undefined => (import.meta.env.MODE === "static" ? staticBill || undefined : fixtureBill());

export function defaultRunHash(): string {
  if (import.meta.env.MODE === "figma") return FIGMA_RUN_HASH;
  if (import.meta.env.MODE === "static") return staticLatest;
  return typeof latest_run_of_bill === "string" ? latest_run_of_bill : "";
}
