// The route-variant harness (RUNBOOK-v3 F2 WP3 check): every public static route (app/src/routes/public/static.tsx staticRoutes, plus
// "/") renders under each DataSource result (pending, ok with fixture, refused, unknown run, superseded) injected through
// DataSourceProvider. Session F2 made it (WP3). It passes with zero pages and covers every page WP1/WP2 add with no edit here: a page
// that calls the DataSource must show the PageState of each variant; a page that reads no data (static text, e.g. D6) must just render.
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import { fillPath, staticPaths } from "../../e2e/static-routes";
import App from "../App";
import { REFUSAL_TITLE } from "../gate/RefusalPage";
import { staticRoutes } from "../routes/public/static";
import { DataSourceProvider, useDataSource, useRouteRunHash } from "./context";
import { FixtureSource, SYNTHETIC_RUNS } from "./fixtureSource";
import { combine, PageState, UNKNOWN_RUN_TITLE, useUnit } from "./PageState";
import type { DataSource } from "./source";

type Variant = "pending" | "ok+fixture" | "refused" | "unknown" | "superseded";
const VARIANTS: Variant[] = ["pending", "ok+fixture", "refused", "unknown", "superseded"];
const RUN: Record<Variant, string> = {
  pending: SYNTHETIC_RUNS.ok,
  "ok+fixture": SYNTHETIC_RUNS.ok,
  refused: SYNTHETIC_RUNS.refusedSchema,
  unknown: SYNTHETIC_RUNS.unknown,
  superseded: SYNTHETIC_RUNS.superseded,
};

const METHODS = ["shell", "county", "grid", "run", "rules", "ledger", "methods"] as const;

/** A FixtureSource that counts calls; in the pending variant every call stays pending forever. */
function counted(pending: boolean): { source: DataSource; calls: () => number } {
  const base = FixtureSource();
  let n = 0;
  const source = { ...base } as DataSource;
  for (const m of METHODS) {
    (source as unknown as Record<string, (...a: unknown[]) => Promise<unknown>>)[m] = (...a: unknown[]) => {
      n += 1;
      return pending ? new Promise(() => {}) : (base[m] as (...x: unknown[]) => Promise<unknown>)(...a);
    };
  }
  return { source, calls: () => n };
}

const paths = staticPaths();

describe("route registry seen by the harness", () => {
  it("the parsed static paths equal staticRoutes (plus /), so Playwright covers the same pages", () => {
    expect(paths).toEqual([...new Set(["/", ...staticRoutes.map((r) => r.path)])]);
  });
});

/** The assertions of one variant on a rendered tree; shared by the registry routes and the probe page below. */
async function expectVariant(container: HTMLElement, variant: Variant, calls: () => number): Promise<void> {
  // Let lazy routes resolve (App's Suspense fallback is aria-busy without data-page-state) and a page start its loads.
  await waitFor(() => {
    expect(container.childElementCount).toBeGreaterThan(0);
    expect(container.querySelector("[aria-busy='true']:not([data-page-state])")).toBeNull();
  });
  if (calls() === 0) {
    // A page with no data read (static text) is exempt from the data states (section 5.0); it must still render without the states.
    expect(container.querySelector("[data-page-state]")).toBeNull();
    return;
  }
  switch (variant) {
    case "pending":
      expect(container.querySelector("[data-page-state='pending'][aria-busy='true']")).not.toBeNull();
      expect(container.querySelector(".fixture-banner")).toBeNull();
      break;
    case "ok+fixture":
      await waitFor(() => expect(container.querySelector(".fixture-banner")).not.toBeNull());
      expect(container.querySelector("[data-page-state]")).toBeNull();
      break;
    case "refused":
      expect(await screen.findByRole("heading", { name: REFUSAL_TITLE })).toBeInTheDocument();
      break;
    case "unknown":
      expect(await screen.findByRole("heading", { name: UNKNOWN_RUN_TITLE })).toBeInTheDocument();
      break;
    case "superseded":
      await waitFor(() => expect(container.querySelector("[data-page-state='superseded']")).not.toBeNull());
      expect(container.querySelector(".fixture-banner")).not.toBeNull();
      break;
  }
}

describe.each(paths)("route %s", (path) => {
  it.each(VARIANTS)("renders under %s", async (variant) => {
    const { source, calls } = counted(variant === "pending");
    const { container } = render(
      <DataSourceProvider source={source}>
        <MemoryRouter initialEntries={[fillPath(path, RUN[variant])]}>
          <App />
        </MemoryRouter>
      </DataSourceProvider>,
    );
    await expectVariant(container, variant, calls);
  });
});

// The probe: a page written the way the PageState header says, so the harness is proved to catch each variant before any real page exists.
function Probe(): React.JSX.Element {
  const src = useDataSource();
  const run = useRouteRunHash();
  const r = combine(useUnit(() => src.shell(run), [src, run]), useUnit(() => src.run(run), [src, run]));
  return <PageState result={r}>{([s, info]) => <h1>{`${s.places.length} places, ${info.run_id}`}</h1>}</PageState>;
}

describe("harness self-check on a probe data page", () => {
  it.each(VARIANTS)("catches %s", async (variant) => {
    const { source, calls } = counted(variant === "pending");
    const { container } = render(
      <DataSourceProvider source={source}>
        <MemoryRouter initialEntries={[fillPath("/fl/:bill/:run/probe", RUN[variant])]}>
          <Routes>
            <Route path="/fl/:bill/:run/probe" element={<Probe />} />
          </Routes>
        </MemoryRouter>
      </DataSourceProvider>,
    );
    await expectVariant(container, variant, calls);
    expect(calls()).toBe(2);
  });
});
