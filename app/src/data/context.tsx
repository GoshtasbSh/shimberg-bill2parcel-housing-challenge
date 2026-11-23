// The DataSource context: DataSourceProvider injects a source (tests, the route harness, later the V28 adapters), useDataSource reads it,
// and useRouteRunHash reads the route's ?run_hash= (routes.json writes every data route as <route>?run_hash=<run_hash>).
// Session F2 made it (WP3). Without a provider the app uses FixtureSource, so pages work before V28 and every number shows the FIXTURE banner.
import { createContext, useContext } from "react";
import { useSearchParams } from "react-router";
import { laterField } from "../fixtures/laterField";
import { defaultBill } from "./defaultRun";
import type { DataSource } from "./source";

const Ctx = createContext<DataSource | null>(null);
let fallback: DataSource | null = null;

export function DataSourceProvider({ source, children }: { source: DataSource; children: React.ReactNode }): React.JSX.Element {
  return <Ctx.Provider value={source}>{children}</Ctx.Provider>;
}

/** The injected DataSource, else the app-wide FixtureSource (one instance, so its file cache is shared). */
export function useDataSource(): DataSource {
  const injected = useContext(Ctx);
  if (injected) return injected;
  fallback ??= lazyFixtureSource();
  return fallback;
}

type Async = Exclude<keyof DataSource, "laterField">;

// Session V27 (static adapter, D-4.12): the judged static build (`vite build --mode static`) serves the published site through
// staticSource.ts and never FixtureSource; the ternary folds at build time, so dist-static has no fixture chunk and the other builds
// carry no static adapter bytes on the first route.
const defaultLoad: () => Promise<{ FixtureSource: () => DataSource }> =
  import.meta.env.MODE === "static" ? () => import("./staticSource").then((m) => ({ FixtureSource: m.siteSource })) : () => import("./fixtureSource");

/**
 * The app-wide FixtureSource behind a dynamic import. Session F5r (lead ruling j, ARCH-18 first-route budget): FixtureSource and the
 * createSource checks are their own chunk, fetched on the first unit call; every unit call is async already, so it waits for the
 * chunk and then delegates. laterField stays sync and reads the same F1 laterField() that fixtureLoader returns. A failed chunk load
 * is not cached: the next unit call imports again (lead gate LOW, 2026-11-09). Session FU1 (F5 follow-up 3): a throw inside
 * FixtureSource() itself is not cached either, because the reset sits after the success step. `load` is a parameter for the tests only.
 */
export function lazyFixtureSource(load: () => Promise<{ FixtureSource: () => DataSource }> = defaultLoad): DataSource {
  let real: Promise<DataSource> | null = null;
  const get = (): Promise<DataSource> =>
    (real ??= load()
      .then((m) => m.FixtureSource())
      .catch((e: unknown) => {
        real = null;
        throw e;
      }));
  const call = <K extends Async>(k: K): DataSource[K] =>
    ((...a: unknown[]) => get().then((s) => (s[k] as (...x: unknown[]) => unknown)(...a))) as DataSource[K];
  return {
    shell: call("shell"),
    county: call("county"),
    grid: call("grid"),
    run: call("run"),
    rules: call("rules"),
    ledger: call("ledger"),
    methods: call("methods"),
    places: call("places"),
    sweep: call("sweep"),
    points: call("points"),
    laterField: import.meta.env.MODE === "figma" ? (key, frame) => laterField(key, frame) : () => undefined, // laterField is figma-only
    bill: defaultBill, // V28b x V27: the static build's first published bill (set at boot), else the fixture's
  };
}

/** The route run_hash from ?run_hash= ("" when absent, which the DataSource answers with unknown_run and no load). */
export function useRouteRunHash(): string {
  const [params] = useSearchParams();
  return params.get("run_hash") ?? "";
}
