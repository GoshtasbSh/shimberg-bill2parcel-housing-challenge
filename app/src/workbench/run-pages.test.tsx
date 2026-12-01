// Behaviour tests for W5 check and run (/workbench/projects/:id/check) and the W6 static results (/workbench/projects/:id/runs/:run)
// over a fake transport: readiness rows from GET /rules, /layers and /layers/removed, the parent run and its slow input check, the run
// start with its refusals shown verbatim, job polling to W6, the W6 band from the engine's own percentiles (never a difference of two),
// the gate fields, no /diff call, and the W1 Check and run / Results links. Session F5 made them (WP3).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";

// F6: the W6 slider tests plant small point bodies; the V09 validator is stood in by one that accepts answers with a run_hash and a
// figures list (the real validator's own tests live in src/api; pointOf's checks are in levers.test.ts).
vi.mock("../data/source", async (orig) => ({
  ...(await orig<typeof import("../data/source")>()),
  loadValidator: async () => ({
    parseAnswers: (a: { run_hash?: unknown; figures?: unknown }) => (typeof a?.run_hash === "string" && Array.isArray(a.figures) ? { ok: true, answers: a } : { ok: false }),
  }),
}));
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { NEW_COPY } from "./copy";
import { LOADED_FIND_MS, useLoadedMachineTimeouts } from "../test-timeouts";

// Session V28 (flake branch): whole-page renders need more than the 1 s findBy default on a loaded Mac.
useLoadedMachineTimeouts();

type Reply = { status: number; body: unknown } | ((req: WbRequest) => { status: number; body: unknown } | Promise<{ status: number; body: unknown }>);
function fake(map: Record<string, Reply>): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => Date.parse("2000-01-01T10:05:00Z"),
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      const r = map[`${req.method} ${req.template}`];
      if (!r) return { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
      return typeof r === "function" ? r(req) : r;
    },
  };
}
const ok = (body: unknown) => ({ status: 200, body });
const P = "/api/projects/{project_id}";
const R = `${P}/runs/{run_id}`;
const H = "1".repeat(64);
const H2 = "abcdef1".padEnd(64, "2");
const RUN = "3".repeat(64);
const project = (extra: Record<string, unknown> = {}) => ({ id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true }, ...extra });
const version = (v: string, hash = H) => ({ version: v, hash, file: `${v}.yaml`, note: "n", committed_at: "2000-01-04T00:00:00Z", reviewer: "r" });
const layer = (id: string) => ({ id, name: `synthetic ${id}`, status: "ready", coverage: null, snapshot: null, has_data: true, steps: [], problem: null, known_limits: [] });
const runRow = (run_id: string, status = "unpublished") => ({ run_id, started_at: "2000-01-05T00:00:00Z", duration_s: 1, scenarios: ["s"], counties: [11], status, stale: false, stale_reasons: [], footer: "synthetic" });
const job = (state: string, extra: Record<string, unknown> = {}) => ({ id: "j9", kind: "run", project_id: "p1", state, submitted_at: "2000-01-01T10:04:00Z", started_at: "2000-01-01T10:04:00Z", steps: [], ...extra });

function Where(): React.JSX.Element {
  const l = useLocation();
  return <output data-testid="where">{l.pathname}</output>;
}
function mount(t: Transport, path: string) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
        </Routes>
        <Where />
      </MemoryRouter>
    </ApiProvider>,
  );
}
const where = () => screen.getByTestId("where").textContent;
const writes = (t: { calls: WbRequest[] }) => t.calls.filter((c) => c.method !== "GET");

function w5(extra: Record<string, Reply> = {}): Record<string, Reply> {
  return {
    [`GET ${P}`]: ok(project({ rules_versions: [version("0.1.0"), version("0.2.0", H2)] })),
    [`GET ${P}/rules`]: ok([version("0.1.0"), version("0.2.0", H2)]),
    [`GET ${P}/runs`]: ok([]),
    "GET /api/jobs": ok([]),
    "GET /api/layers": ok([layer("a"), layer("b"), layer("c")]),
    "GET /api/layers/removed": ok([]),
    ...extra,
  };
}

describe("W5 check and run", () => {
  it("shows the committed version and its hash, the layers in use and the removed layers not yet accepted", async () => {
    mount(fake(w5({ "GET /api/layers/removed": ok([{ layer_id: "old-zoning", steps: ["zoning"], assumption_keys: [], removed_at: "2000-01-02T00:00:00Z" }]) })), "/workbench/projects/p1/check");
    expect(await screen.findByRole("heading", { level: 1, name: "Check your run before you start" })).toBeInTheDocument();
    const rules = screen.getByRole("row", { name: /Rules/ });
    expect(within(rules).getByText("v0.2.0 committed · hash abcdef1")).toBeInTheDocument();
    const layers = screen.getByRole("row", { name: /Data layers/ });
    expect(within(layers).getByText("3 layers in use · 1 removed layer not yet accepted: old-zoning")).toBeInTheDocument();
  });

  it("first run: no parent, the What differs panel is hidden and no input check is asked", async () => {
    const t = fake(w5());
    mount(t, "/workbench/projects/p1/check");
    const row = await screen.findByRole("row", { name: /Compared with/ });
    expect(within(row).getByText("None: this is the first run")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /What differs/ })).toBeNull();
    expect(t.calls.some((c) => c.template === `${R}/check`)).toBe(false);
  });

  it("with a parent: the slow input check shows a loading state and never blocks Start run; then its reasons verbatim", async () => {
    let release: (v: { status: number; body: unknown }) => void = () => undefined;
    const slow = new Promise<{ status: number; body: unknown }>((r) => (release = r));
    const t = fake(w5({ [`GET ${P}/runs`]: ok([runRow("r-old", "archived"), runRow("r-parent", "published")]), [`GET ${R}/check`]: () => slow }));
    mount(t, "/workbench/projects/p1/check");
    const panel = await screen.findByRole("region", { name: "What differs from run r-parent" });
    expect(within(screen.getByRole("row", { name: /Compared with/ })).getByText("run r-parent (published)")).toBeInTheDocument();
    expect(within(panel).getByText("Checking every input of run r-parent again…").closest("[aria-busy='true']")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Start run" })).toBeEnabled();
    expect(t.calls.find((c) => c.template === `${R}/check`)?.path).toBe("/api/projects/p1/runs/r-parent/check");
    release(ok({ stale: true, reasons: ["rules: the file changed", "layer zoning: a new snapshot"] }));
    expect(await within(panel).findByText("rules: the file changed")).toBeInTheDocument();
    expect(within(panel).getByText("layer zoning: a new snapshot")).toBeInTheDocument();
  });

  it("an unchanged parent says so", async () => {
    mount(fake(w5({ [`GET ${P}/runs`]: ok([runRow("r1")]), [`GET ${R}/check`]: ok({ stale: false, reasons: [] }) })), "/workbench/projects/p1/check");
    expect(await screen.findByText("No input changed since run r1.")).toBeInTheDocument();
  });

  it("a 409 run_blocked shows every item verbatim, each led by its code", async () => {
    const items = ["no_version: This project has no committed rules; commit one first.", "no_assumptions: The assumptions file is missing.", "layer_blocked: zoning has no snapshot", "no_parcels: county 11 has no parcels in the store", "rules_pending: rule R-1 is pending review"];
    const t = fake(w5({ [`POST ${P}/runs`]: { status: 409, body: { code: "run_blocked", reason: "The run cannot start yet.", items } } }));
    mount(t, "/workbench/projects/p1/check");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The run cannot start yet.")).toBeInTheDocument();
    expect(within(alert).getAllByRole("listitem").map((li) => li.textContent)).toEqual(items);
    expect(writes(t)).toHaveLength(1);
    expect(writes(t)[0]).toMatchObject({ method: "POST", path: "/api/projects/p1/runs", body: {} });
  });

  it.each([
    ["county_not_allowed", "Only these counties may run.", ["11"]],
    ["too_many_draws", "A run may ask for at most 4,096 draws.", []],
  ])("a 400 %s shows the API reason as written", async (code, reason, items) => {
    mount(fake(w5({ [`POST ${P}/runs`]: { status: 400, body: { code, reason, items } } })), "/workbench/projects/p1/check");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(reason)).toBeInTheDocument();
    for (const i of items) expect(within(alert).getByText(i)).toBeInTheDocument();
  });

  it("on 202 polls GET /jobs/{job_id}; a start-time run_blocked failure lists its reasons in the same list", async () => {
    const failed = job("failed", { error: { code: "run_blocked", reason: "The run cannot start yet.", items: ["no_parcels: county 11 has no parcels in the store"] } });
    const t = fake(w5({ [`POST ${P}/runs`]: { status: 202, body: job("queued") }, "GET /api/jobs/{job_id}": ok(failed) }));
    mount(t, "/workbench/projects/p1/check");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    const alert = await screen.findByRole("alert");
    expect(await within(alert).findByText("no_parcels: county 11 has no parcels in the store")).toBeInTheDocument();
    expect(t.calls.find((c) => c.template === "/api/jobs/{job_id}")?.path).toBe("/api/jobs/j9");
  });

  it("a run_failed job shows its reason; nothing offers Cancel (no frame draws it)", async () => {
    const t = fake(w5({ [`POST ${P}/runs`]: { status: 202, body: job("running") }, "GET /api/jobs/{job_id}": ok(job("failed", { error: { code: "run_failed", reason: "The engine stopped: out of memory.", items: [] } })) }));
    mount(t, "/workbench/projects/p1/check");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    expect(await screen.findByText("The engine stopped: out of memory.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /cancel/i })).toBeNull();
  });

  it("a done job goes to W6 with the job's run_id", async () => {
    let polls = 0;
    const t = fake(w5({ [`POST ${P}/runs`]: { status: 202, body: job("queued") }, "GET /api/jobs/{job_id}": () => ok(++polls < 2 ? job("running", { steps: [{ name: "simulate", count: null, detail: "county 11", elapsed_s: 3, state: "running" }] }) : job("done", { result: { run_id: RUN, rules_version: "0.2.0", rules_hash: H2 } })) }));
    mount(t, "/workbench/projects/p1/check");
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => expect(where()).toBe(`/workbench/projects/p1/runs/${RUN}`), { timeout: LOADED_FIND_MS });
  });

  it("an active run job at load is shown and polled; Start run is disabled while it runs", async () => {
    const t = fake(w5({ "GET /api/jobs": ok([job("running")]), "GET /api/jobs/{job_id}": ok(job("running")) }));
    mount(t, "/workbench/projects/p1/check");
    expect(await screen.findByText("Run running")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
  });

  it("states: pending is aria-busy; a 500 shows the API detail in the error state", async () => {
    const never = new Promise<{ status: number; body: unknown }>(() => undefined);
    const { unmount } = mount(fake(w5({ [`GET ${P}`]: () => never })), "/workbench/projects/p1/check");
    expect((await screen.findByText("Loading from the API…")).closest("[aria-busy='true']")).not.toBeNull();
    unmount();
    mount(fake(w5({ [`GET ${P}/rules`]: { status: 500, body: { code: "internal", reason: "The API failed.", items: [] } } })), "/workbench/projects/p1/check");
    expect(await screen.findByText("The API failed.")).toBeInTheDocument();
  });
});

const state = (scenario: string, median: number, p10: number, p90: number, extra: Record<string, unknown> = {}) => ({ scenario, median, p10, p90, funnel: [], buildout: [], tornado: [], top_driver: null, pooled_gate_passed: false, excluded_counties: [], excluded_parcel_share: null, ...extra });
const manifest = (scenarios: string[]) => ({
  run_id: RUN, engine_version: "0.0.0", git_commit: null, rules: { id: "syn", version: "0.2.0", hash: H }, assumptions: { id: "syn", version: "0.0.1", hash: H }, layer_snapshots: [], data_snapshot_date: "2000-01-01",
  scenarios, geography: "county_fips", horizon_years: 5, draws: 16, seed: 7, outcome_metric: "permits_authorized", started_at: "2000-01-05T00:00:00Z", duration_s: 1, status: "unpublished", counties: [11], outputs: {}, inputs: [],
});
const county = (scenario: string, fips: string, extra: Record<string, unknown> = {}) => ({ scenario, county_fips: fips, median: 12, p10: 2, p90: 30, parcels_affected: 40, newly_feasible: 3, proxy_zoning: false, no_estimate_reason: null, residential_parcels: 50, backtest_pass: null, coverage_tier: "tier_2", ...extra });
function w6(extra: Record<string, Reply> = {}): Record<string, Reply> {
  return {
    [`GET ${P}`]: ok(project({ rules_versions: [version("0.2.0")] })),
    [`GET ${P}/rules`]: ok([version("0.2.0")]),
    [`GET ${P}/runs`]: ok([runRow(RUN)]),
    "GET /api/jobs": ok([]),
    "GET /api/layers": ok([layer("a")]),
    // bill and today levels whose medians differ by 999: a page that subtracted percentiles would print 999.
    [`GET ${R}`]: ok({ label: "synthetic", manifest: manifest(["syn-bill", "parking-benchmark"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 1234, -56, 7890, { bill: { median: 2000, p10: 1, p90: 3 }, today: { median: 1001, p10: 1, p90: 3 } }), state("parking-benchmark", 5, 1, 9)] }),
    [`GET ${R}/counties`]: (req) => ok([county(req.query?.scenario ?? "", "12001")]),
    [`GET ${R}/funnel`]: ok([{ name: "all parcels", count: 40 }, { name: "eligible", count: 7 }]),
    ...extra,
  };
}

describe("W6 static results", () => {
  it("reads GET /runs/{id}, then counties and funnel by ?scenario= with the first manifest scenario", async () => {
    const t = fake(w6());
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    const q = (tpl: string) => t.calls.filter((c) => c.template === tpl).map((c) => `${c.path}?${new URLSearchParams(c.query).toString()}`);
    // The county and funnel requests may start after the headline renders on a loaded machine (V28 flake branch): wait for them.
    await waitFor(() => expect(q(`${R}/counties`)).toEqual([`/api/projects/p1/runs/${RUN}/counties?scenario=syn-bill`]));
    await waitFor(() => expect(q(`${R}/funnel`)).toEqual([`/api/projects/p1/runs/${RUN}/funnel?scenario=syn-bill`]));
    expect(t.calls.some((c) => /diff/.test(c.template))).toBe(false);
  });

  it("the band is the engine's median, p10 and p90 from state[]; the page never shows a difference of two percentiles", async () => {
    mount(fake(w6()), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("About 1,234 more homes; in 8 of 10 futures between -56 and 7,890.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\b999\b/);
    const strip = screen.getByRole("img", { name: /8 in 10 futures/ });
    expect(within(strip).getByText("-56")).toBeInTheDocument();
    expect(within(strip).getByText("1,234")).toBeInTheDocument();
    expect(within(strip).getByText("7,890")).toBeInTheDocument();
  });

  it("every number on W6 is a value the API sent (each text node checked alone); no number is derived from two others", async () => {
    // Session lead (F5 END) guard: county, funnel and overline values are distinct, so a derived number (p90 - p10, bill - today,
    // count + 1, a hard-coded horizon) cannot pass as one the API sent.
    const t = fake(w6({
      [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { median: 17, p10: 3, p90: 41, parcels_affected: 63 })]),
      [`GET ${R}/funnel`]: ok([{ name: "all parcels", count: 71 }, { name: "eligible", count: 19 }]),
    }));
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    fireEvent.click(screen.getByRole("tab", { name: "Eligibility funnel" }));
    await screen.findByText("19");
    const sent = new Set(["1,234", "-56", "56", "7,890", "17", "3", "41", "63", "71", "19", "12001", "5", "0", "8", "10",
      "2", "6",
      // J6 BUG-32 (4): the baseline level line prints the today band as sent (median 1,001, p10 1, p90 3)
      "1,001",
      // J6 round 2: the bill level line prints the bill band as sent (median 2,000)
      "2,000",
      // the header chips are manifest values the API sent: run id head, draws, assumptions version, data date
      "33333333", "16", "0.0", "1", "2000", "-01"]); // "Tier 2" and "(6 origins)" are vocab label text, not run values
    const main = document.querySelector("main");
    if (!main) throw new Error("no main");
    const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
    const bad: string[] = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      for (const m of (n.textContent ?? "").matchAll(/-?\d[\d,]*(?:\.\d+)?/g)) {
        if (m[0].replace(/[-,]/g, "").length >= 12) continue; // run hash and other ids, not numbers
        if (!sent.has(m[0])) bad.push(`${m[0]} in "${n.textContent}"`);
      }
    }
    expect(bad).toEqual([]);
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    const row = screen.getByRole("row", { name: /12001/ });
    const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(cells.slice(0, 2)).toEqual(["17", "3 to 41"]);
    expect(cells[cells.length - 1]).toBe("63");
    fireEvent.click(screen.getByRole("tab", { name: "Eligibility funnel" }));
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(expect.arrayContaining(["all parcels71", "eligible19"]));
    expect(screen.getByText(NEW_COPY.overline(5))).toBeInTheDocument();
  });

  it("V21 3b: a 2.x run says its sensitivity to beta is computing until the sweep exists, never a blank", async () => {
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)], beta_sweep_status: "computing", beta_sweep: null }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(NEW_COPY.sweepComputing)).toBeInTheDocument();
    expect(NEW_COPY.sweepComputing).toBe("Sensitivity to beta: computing");
  });

  it("V21 3b: a ready sweep lists the state band at each beta with its note; a 1.x run shows none", async () => {
    const note = "beta not identified by the study elasticity; sensitivity shown";
    const row = (beta: number, median: number) => ({ scenario: "syn-bill", level: "state", county_fips: null, beta, median, p10: median - 5, p90: median + 5, note, label: "planted, never real", no_estimate_reason: null });
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)], beta_sweep_status: "ready", beta_sweep: [row(0, 40), row(0.04, 52)] }) })), `/workbench/projects/p1/runs/${RUN}`);
    const table = await screen.findByRole("table", { name: NEW_COPY.sweepTitle });
    const cells = within(table).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["0", "40", "35 to 45", "0.04", "52", "47 to 57"]);
    expect(screen.getByText(note)).toBeInTheDocument();
    expect(screen.queryByText(NEW_COPY.sweepComputing)).toBeNull();
  });

  it("V21: a fit note (a class that adds 0 units in some draws) shows next to the headline", async () => {
    const note = "12001 3-4 units: no fit-year starts, adds 0 units in 1,023 of 1,024 draws";
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)], beta_sweep_status: "not_applicable", beta_sweep: null, fit_notes: [note] }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(note)).toBeInTheDocument();
  });

  it("lead walk: the run's ADU line shows next to the headline (ADUs are never part of the permits change)", async () => {
    const adu = { scenario: "syn-bill", county_fips: "12001", median: 5.1, p10: 3.7, p90: 6.6, bill: { median: 158.6, p10: 115, p90: 202.7 }, today: { median: 153.4, p10: 111.3, p90: 196.2 }, units_basis: "ADUs built (most are not counted in Census permits)", label: "ADU response: estimate, not backtested", badge: "adu_response_estimate", no_estimate_reason: null };
    const other = { ...adu, scenario: "other-bill", median: 99, p10: 90, p90: 120 };
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 0, 0, 0)], beta_sweep_status: "not_applicable", beta_sweep: null, adu: [adu, other] }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("ADUs built (most are not counted in Census permits): about 5 more; in 8 of 10 futures between 4 and 7. ADU response: estimate, not backtested.")).toBeInTheDocument();
    expect(screen.queryByText(/about 99 more/)).toBeNull();
  });

  it("lead walk: an ADU change that rounds to zero never prints -0", async () => {
    const adu = { scenario: "syn-bill", county_fips: "12001", median: -0.32, p10: -0.4, p90: -0.2, bill: { median: 152.9, p10: 111, p90: 195.9 }, today: { median: 153.4, p10: 111.3, p90: 196.2 }, units_basis: "ADUs built (most are not counted in Census permits)", label: "ADU response: estimate, not backtested", badge: "adu_response_estimate", no_estimate_reason: null };
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)], beta_sweep_status: "not_applicable", beta_sweep: null, adu: [adu] }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("ADUs built (most are not counted in Census permits): about 0 more; in 8 of 10 futures between 0 and 0. ADU response: estimate, not backtested.")).toBeInTheDocument();
  });

  it("V21 3b: a 1.x run has no sensitivity block", async () => {
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)], beta_sweep_status: "not_applicable", beta_sweep: null }) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByRole("img", { name: /8 in 10 futures/ });
    expect(screen.queryByText(NEW_COPY.sweepComputing)).toBeNull();
    expect(screen.queryByRole("table", { name: NEW_COPY.sweepTitle })).toBeNull();
  });

  it("the strip ticks follow the run's own values (a planted fixture change moves them)", async () => {
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 40, 10, 70)] }) })), `/workbench/projects/p1/runs/${RUN}`);
    const strip = await screen.findByRole("img", { name: /8 in 10 futures/ });
    expect(within(strip).getAllByText(/^-?[\d,]+$/).map((n) => n.textContent)).toEqual(["0", "10", "40", "70"]);
  });

  it("shows the gate fields as they are: no backtest has run, so the baseline reads not run yet, never not passed and never a pass", async () => {
    mount(fake(w6()), `/workbench/projects/p1/runs/${RUN}`);
    // V30 (LEAD DECISION 2026-11-16): pooled gate false and every county backtest_pass null is "not run", not "not passed".
    expect(await screen.findByText("Baseline: backtest held for the sealed statewide read")).toBeInTheDocument();
    expect(screen.queryByText(/backtest not passed/i)).toBeNull();
    expect(screen.getByText("Builder response from studies, not backtested")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    const table = await screen.findByRole("table", { name: /Counties/ });
    const row = within(table).getByRole("row", { name: /12001/ });
    expect(within(row).getByText("not backtested")).toBeInTheDocument();
    expect(within(row).getByText("Tier 2 · partly local")).toBeInTheDocument();
    expect(screen.queryByText(/backtest passed \(/)).toBeNull();
  });

  it("switching the scenario asks counties and funnel for that name; a 400 no_scenario and a 422 show verbatim", async () => {
    const t = fake(w6({ [`GET ${R}/funnel`]: (req) => (req.query?.scenario === "parking-benchmark" ? { status: 400, body: { code: "no_scenario", reason: "This run has no such scenario.", items: ["syn-bill"] } } : ok([])), [`GET ${R}/counties`]: (req) => (req.query?.scenario === "parking-benchmark" ? { status: 422, body: { code: "bad_request", reason: "The request is not valid.", items: ["query.scenario: Field required"] } } : ok([])) }));
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    fireEvent.change(await screen.findByLabelText("Scenario"), { target: { value: "parking-benchmark" } });
    fireEvent.click(screen.getByRole("tab", { name: "Eligibility funnel" }));
    expect(await screen.findByText("This run has no such scenario.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    expect(await screen.findByText("query.scenario: Field required")).toBeInTheDocument();
    expect(await screen.findByText("About 5 more homes; in 8 of 10 futures between 1 and 9.")).toBeInTheDocument();
  });

  it("the map colours each county by its own coverage_tier row (per-county class test for the map mask)", async () => {
    mount(fake(w6({ [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { coverage_tier: "tier_1" }), county("syn-bill", "12003", { coverage_tier: "tier_3" }), county("syn-bill", "12005", { coverage_tier: "excluded" })]) })), `/workbench/projects/p1/runs/${RUN}`);
    const map = await screen.findByRole("img", { name: "Florida counties by coverage tier" });
    await waitFor(() => expect(map.querySelector('[data-fips="12001"]')).toHaveAttribute("data-tier", "tier_1"));
    expect(map.querySelector('[data-fips="12001"]')).toHaveAttribute("fill", "var(--tier-1)");
    expect(map.querySelector('[data-fips="12003"]')).toHaveAttribute("fill", "var(--tier-3)");
    expect(map.querySelector('[data-fips="12005"]')).toHaveAttribute("fill", "var(--tier-excluded)");
    expect(map.querySelector('[data-fips="12007"]')).toHaveAttribute("data-tier", "none");
    expect(map.querySelectorAll("[data-fips]")).toHaveLength(67);
  });

  it("publish stays locked: no publish control and no POST", async () => {
    const t = fake(w6());
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    expect(screen.queryByRole("button", { name: /publish/i })).toBeNull();
    expect(writes(t)).toEqual([]);
  });

  it("states: pending aria-busy, 500 with the API detail, empty when the run has no results", async () => {
    const never = new Promise<{ status: number; body: unknown }>(() => undefined);
    const a = mount(fake(w6({ [`GET ${R}`]: () => never })), `/workbench/projects/p1/runs/${RUN}`);
    expect((await screen.findByText("Loading from the API…")).closest("[aria-busy='true']")).not.toBeNull();
    a.unmount();
    const b = mount(fake(w6({ [`GET ${R}`]: { status: 500, body: { code: "internal", reason: "The run cannot be read.", items: [] } } })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("The run cannot be read.")).toBeInTheDocument();
    b.unmount();
    mount(fake(w6({ [`GET ${R}`]: ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [] }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("This run has no results for this scenario.")).toBeInTheDocument();
  });

  it("app/src makes no /diff call (source grep; tests and the generated OpenAPI types excluded)", () => {
    const src = join(__dirname, "..");
    const hits: string[] = [];
    const walk = (d: string): void => {
      for (const name of readdirSync(d)) {
        const p = join(d, name);
        if (statSync(p).isDirectory()) {
          if (!["node_modules", "fixtures"].includes(name)) walk(p);
        } else if (/\.(tsx?|mjs|js)$/.test(name) && !/\.test\./.test(name) && p !== join(src, "api", "types.ts") && /\/diff\b/.test(readFileSync(p, "utf8"))) hits.push(p);
      }
    };
    walk(src);
    expect(hits).toEqual([]);
  });
});

describe("W1 links now that /check and /runs/:run exist", () => {
  it("Check and run links to /check when runnable; recent runs and the Results nav link to the run", async () => {
    mount(fake(w6()), "/workbench/projects/p1");
    await screen.findByRole("heading", { level: 1, name: "Synthetic p1" });
    const check = within(screen.getByRole("main")).getByRole("link", { name: "Check and run" });
    expect(check).toHaveAttribute("href", "/workbench/projects/p1/check");
    const nav = screen.getByRole("navigation", { name: "Project sections" });
    expect(within(nav).getByRole("link", { name: /Check and run/ })).toHaveAttribute("href", "/workbench/projects/p1/check");
    expect(within(nav).getByRole("link", { name: /Results/ })).toHaveAttribute("href", `/workbench/projects/p1/runs/${RUN}`);
    expect(screen.getByRole("link", { name: `run ${RUN}` })).toHaveAttribute("href", `/workbench/projects/p1/runs/${RUN}`);
  });

  it("no runs: the Results nav is not rendered (no dead link); Check and run is locked without a committed version", async () => {
    mount(fake(w5({ [`GET ${P}`]: ok(project()), [`GET ${P}/rules`]: ok([]) })), "/workbench/projects/p1");
    await screen.findByRole("heading", { level: 1 });
    const nav = screen.getByRole("navigation", { name: "Project sections" });
    expect(within(nav).queryByRole("link", { name: /Results/ })).toBeNull();
    expect(within(screen.getByRole("main")).queryByRole("link", { name: "Check and run" })).toBeNull();
  });
});

// Session V27 (F6): the W6 live sliders over V25's evaluate, saved points and the job lane (06-DESIGN D-3.2, D-4.5, D-4.6).
const HOLDS = "holds rents, land prices and the permit trend fixed: no price or demand feedback";
const LEVER = { id: "fee_multiplier", label: "Fee multiplier", unit: "x each jurisdiction's impact fees", levels: [0.5, 1, 1.5], default: 1, source: "estimate" };
const point = (level: number, median: number, extra: Record<string, unknown> = {}, cannot_say = ["x", HOLDS]) => ({
  schema: "b2p.lever_point/4", run_hash: RUN, lever: "fee_multiplier", level,
  answers: { run_hash: RUN, figures: [{ level: "state", scenario: "syn-bill", stamp_scope: "difference", median, p10: median - 100, p90: median + 100, cannot_say, run_hash: RUN }] },
  ...extra,
}); // prettier-ignore
const saved: Record<string, number> = { "0.5": 900, "1": 1234, "1.5": 1500 };
function live(extra: Record<string, Reply> = {}): Record<string, Reply> {
  return w6({
    [`GET ${R}/levers`]: ok([LEVER]),
    [`GET ${R}/points/{lever}/{level}`]: (req) => {
      const lv = req.path.split("/").pop() ?? "";
      return lv in saved ? ok(point(Number(lv), saved[lv])) : { status: 404, body: { code: "no_point", reason: "not yet", items: [] } };
    },
    ...extra,
  });
}
const slider = () => screen.findByRole("slider", { name: "Fee multiplier" });

describe("W6 live sliders (F6)", () => {
  it("draws one slider per lever over its exact levels, the value in its unit, the exact-point chip and bars from the saved points", async () => {
    mount(fake(live()), `/workbench/projects/p1/runs/${RUN}`);
    const s = await screen.findByRole("slider", { name: "Fee multiplier" });
    expect(s).toHaveAttribute("aria-valuetext", "1.00 × (x each jurisdiction's impact fees)");
    expect(s).toHaveAttribute("max", "2");
    expect(screen.getByText("exact pre-computed point")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: /0\.50: 900; 1\.00: 1,234; 1\.50: 1,500/ })).toBeInTheDocument();
  });

  it("a move re-runs one exact point: busy with the D-3.2 line naming the shown run, no chip, then the point's own values and a reset", async () => {
    let release!: () => void;
    const t = fake(live({
      [`POST ${R}/evaluate`]: () => new Promise((res) => (release = () => res(ok(point(1.5, 1600))))),
    }));
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    fireEvent.change(await slider(), { target: { value: "2" } });
    expect(await screen.findByText(`Re-running; values shown are from previous settings (run ${RUN})`)).toBeInTheDocument();
    expect(screen.queryByText("exact pre-computed point")).toBeNull();
    expect(document.querySelector(".wb-figure[data-busy] .wb-fstale")).not.toBeNull(); // the figure reads as stale (dashed border)
    expect(screen.getByText(/^About 1,234/)).toBeInTheDocument(); // the previous values stay while it runs
    expect(JSON.parse(String(JSON.stringify(t.calls.find((c) => c.method === "POST")?.body)))).toEqual({ lever: "fee_multiplier", level: 1.5 });
    release();
    expect(await screen.findByText(/^About 1,600 more homes; in 8 of 10 futures between 1,500 and 1,700\./)).toBeInTheDocument();
    expect(document.querySelector(".wb-figure[data-busy]")).toBeNull();
    expect(screen.getByText("exact pre-computed point")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Run default: about 1,234. Reset" }));
    expect(await screen.findByText(/^About 1,234/)).toBeInTheDocument();
  });

  it("a point the server makes a job is followed in the job lane, its state shown, then read back as a saved point", async () => {
    let n = 0;
    const t = fake(live({
      [`POST ${R}/evaluate`]: { status: 202, body: job("queued", { id: "jp" }) },
      "GET /api/jobs/{job_id}": () => ok(job(n++ ? "done" : "running", { id: "jp" })),
    }));
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    fireEvent.change(await slider(), { target: { value: "0" } });
    // the busy line names the job state (the live region reads it too)
    await waitFor(() => expect(screen.getAllByText(/Re-run job running\./).some((e) => e.closest(".wb-fbusy"))).toBe(true));
    expect(await screen.findByText(/^About 900 more homes/)).toBeInTheDocument();
    expect(t.calls.some((c) => c.path === `/api/projects/p1/runs/${RUN}/points/fee_multiplier/0.5`)).toBe(true);
  });

  it("a point without the no-feedback line (G142) is never shown: the run's values stay and the reason is named", async () => {
    mount(fake(live({ [`POST ${R}/evaluate`]: ok(point(1.5, 1600, {}, ["x"])) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    fireEvent.change(await slider(), { target: { value: "2" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("lacks the no-feedback line");
    expect(screen.getByText(/^About 1,234/)).toBeInTheDocument();
  });

  it("the number field snaps to the nearest exact level and re-runs that point", async () => {
    const t = fake(live({ [`POST ${R}/evaluate`]: ok(point(1.5, 1600)) }));
    mount(t, `/workbench/projects/p1/runs/${RUN}`);
    const field = await screen.findByRole("spinbutton", { name: "Fee multiplier, exact value" });
    fireEvent.change(field, { target: { value: "1.4" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await screen.findByText(/^About 1,600/);
    expect(t.calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ lever: "fee_multiplier", level: 1.5 }]);
  });

  it("lead 2026-11-23: cost, fee and rent say why nothing moves when every saved point's median is the run's; never otherwise", async () => {
    const WHY = "At the headline builder response (beta 0) cost, fee and rent do not change permits; move the builder-response slider to see their effect.";
    const lever = (id: string) => ({ ...LEVER, id, label: id });
    const flat = (req: WbRequest) => {
      const [lv, level] = req.path.split("/").slice(-2);
      return ok({ ...point(Number(level), 1234), lever: lv }); // the run's own median at every level
    };
    mount(fake(live({ [`GET ${R}/levers`]: ok([lever("cost_scale"), lever("beta_quantile")]), [`GET ${R}/points/{lever}/{level}`]: flat })), `/workbench/projects/p1/runs/${RUN}`);
    const cost = (await screen.findByRole("slider", { name: "cost_scale" })).closest("section")!;
    expect(await within(cost).findByText(WHY)).toBeInTheDocument();
    const beta = screen.getByRole("slider", { name: "beta_quantile" }).closest("section")!;
    expect(within(beta).queryByText(WHY)).toBeNull(); // only cost, fee and rent
  });

  it("the why-nothing-moves line stays away when a point's median differs from the run's", async () => {
    const lever = { ...LEVER, id: "fee_multiplier", label: "fee_multiplier" };
    mount(fake(live({ [`GET ${R}/levers`]: ok([lever]) })), `/workbench/projects/p1/runs/${RUN}`); // saved medians 900, 1234, 1500
    const fee = (await screen.findByRole("slider", { name: "fee_multiplier" })).closest("section")!;
    await within(fee).findByRole("img", { name: /1,500/ });
    expect(within(fee).queryByText(/do not change permits/)).toBeNull();
  });

  it("a 1.x run lists no lever, so no slider is drawn; a missing levers route draws none either", async () => {
    mount(fake(live({ [`GET ${R}/levers`]: ok([]) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.queryByText("exact pre-computed point")).toBeInTheDocument(); // the run's own values are an exact point too
  });
});


// Live test 2026-11-30 fix round 1 (job J6, BUG-31 and BUG-32): a scenario no clause reaches says Not modeled with its clauses, a 1.x
// run shows its legacy stamp first, the levers tab is never blank, the funnel names why parcels miss inputs, the baseline level sits
// beside the Census BPS permits the run read, the tier map has a legend and the county table names the county.
const LEGACY = "Legacy model: this run used the 1.x assumption set syn 1.13.1 (take-up rates, estimate), not the fitted hazard model.";
const runBody = (extra: Record<string, unknown> = {}, st: Record<string, unknown> = {}) =>
  ok({ label: "s", manifest: manifest(["syn-bill"]), status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-bill", 0, 0, 0, st)], beta_sweep_status: "not_applicable", beta_sweep: null, ...extra });
const CHANGE_LAYER = /change in homes/i;
const NOT_MODELED = [{ scenario: "syn-bill", approved: 2, clauses: [{ id: "r1", field: "fee_procedure", clause: "s. 3(2)" }, { id: "r2", field: "compatibility_review", clause: "s. 4" }] }];

describe("W6 fix round 1 (BUG-31, BUG-32)", () => {
  it("BUG-31: a scenario no approved clause reaches says Not modeled and lists the clauses; no 0-to-0 range, strip or exact chip", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ not_modeled: NOT_MODELED }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("Not modeled: no clause of this bill reaches the model (2 of 2 approved clauses not simulated).")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Clauses not simulated" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["fee_procedure: s. 3(2)", "compatibility_review: s. 4"]);
    expect(screen.queryByText(/between 0 and 0/)).toBeNull();
    expect(screen.queryByText("exact pre-computed point")).toBeNull();
    expect(screen.queryByRole("img", { name: /8 in 10 futures/ })).toBeNull();
  });

  it("BUG-31: another scenario of the same run keeps its headline", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ not_modeled: [{ ...NOT_MODELED[0], scenario: "other" }] }, { median: 40, p10: 10, p90: 70 }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("About 40 more homes; in 8 of 10 futures between 10 and 70.")).toBeInTheDocument();
    expect(screen.queryByText(/^Not modeled/)).toBeNull();
  });

  it("BUG-31: a legacy run shows its stamp at the top as an alert", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ legacy_model: LEGACY, warnings: [LEGACY] }, { median: 9, p10: 2, p90: 22 }) })), `/workbench/projects/p1/runs/${RUN}`);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(LEGACY);
    expect(alert.compareDocumentPosition(screen.getByRole("heading", { level: 1, name: NEW_COPY.resultsTitle })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("BUG-32 (1): the levers tab says why it is empty (legacy run: no sweep and no levers)", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ legacy_model: LEGACY }), [`GET ${R}/levers`]: ok([]) })), `/workbench/projects/p1/runs/${RUN}`);
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByText(NEW_COPY.sweepNone(true))).toBeInTheDocument();
    expect(await within(panel).findByText(NEW_COPY.leversNone(true))).toBeInTheDocument();
  });

  it("BUG-32 (1): a 2.x run without a sweep or levers says so too", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({}, { median: 4, p10: 1, p90: 9 }) })), `/workbench/projects/p1/runs/${RUN}`);
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByText(NEW_COPY.sweepNone(false))).toBeInTheDocument();
    expect(await within(panel).findByText(NEW_COPY.leversNone(false))).toBeInTheDocument();
  });

  it("BUG-32 (2): the funnel names the top missing fields with parcel counts and says a parcel can miss several", async () => {
    const mi = [["height_max_stories", 16318], ["lot_coverage_max", 19243], ["max_units_by_right", 17043], ["approval_by_right", 17043], ["min_lot_per_unit_sqft", 16640], ["living_area", 12], ["x", 3]].map(([field, parcels]) => ({ scenario: "syn-bill", field, parcels }));
    mount(fake(w6({ [`GET ${R}`]: runBody({ missing_inputs: [...mi, { scenario: "other", field: "zzz", parcels: 99999 }] }, { median: 4, p10: 1, p90: 9 }), [`GET ${R}/funnel`]: ok([{ name: "missing inputs", count: 27226 }]) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 4/);
    fireEvent.click(screen.getByRole("tab", { name: "Eligibility funnel" }));
    expect(await screen.findByText(NEW_COPY.missingWhy("lot_coverage_max 19,243; max_units_by_right 17,043; approval_by_right 17,043; min_lot_per_unit_sqft 16,640; height_max_stories 16,318"))).toBeInTheDocument();
    expect(screen.queryByText(/zzz/)).toBeNull();
  });

  it("BUG-32 (4): the baseline level shows its range, its calibration state and the Census BPS permits the run read, with links", async () => {
    const anchor = { county_fips: "12001", first_year: 2021, last_year: 2022, units: 11648, per_year: 5824, ceiling_per_year: 2330.4, ceiling_binding: "bps", source_urls: ["https://www2.census.gov/econ/bps/County/co2021a.txt", "https://www2.census.gov/econ/bps/County/co2022a.txt"] };
    mount(fake(w6({ [`GET ${R}`]: runBody({ bps_anchors: [anchor] }, { median: 4, p10: 1, p90: 9, today: { median: 1001, p10: 300, p90: 4200 } }), [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { county_name: "Alachua" })]) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(NEW_COPY.baselineLevel("1,001", "300", "4,200", 5))).toBeInTheDocument();
    const bps = await screen.findByText((_, el) => el?.tagName === "P" && el.textContent === `${NEW_COPY.bpsAnchor("Alachua", 2021, 2022, "11,648", "5,824")} ${NEW_COPY.bpsCeiling("2,330", "bps")} 2021 2022`);
    expect(within(bps).getByRole("link", { name: "2021" })).toHaveAttribute("href", anchor.source_urls[0]);
    expect(screen.getByText(NEW_COPY.calibrated)).toBeInTheDocument();
  });

  it("F2 J-SIM heavy tail: the baseline line shows the mean of the today draws the API sent beside the median", async () => {
    const means = { "syn-bill": { today: 43.86, bill: 44.1 }, other: { today: 9999, bill: 9999 } };
    mount(fake(w6({ [`GET ${R}`]: runBody({ level_means: means }, { median: 4, p10: 1, p90: 9, today: { median: 8.87, p10: 2.21, p90: 21.64 } }) })), `/workbench/projects/p1/runs/${RUN}`);
    const line = await screen.findByText(NEW_COPY.baselineLevel("9", "2", "22", 5, "44"));
    expect(line.textContent).toContain("(median); mean 44; in 8 of 10 futures between 2 and 22.");
    expect(screen.queryByText(/9,999/)).toBeNull();
  });

  it("F2: a run without level means keeps the median-only baseline line", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({}, { median: 4, p10: 1, p90: 9, today: { median: 1001, p10: 300, p90: 4200 } }) })), `/workbench/projects/p1/runs/${RUN}`);
    const line = await screen.findByText(NEW_COPY.baselineLevel("1,001", "300", "4,200", 5));
    expect(line.textContent).not.toContain("mean");
  });

  it("BUG-32 (4): a legacy run's baseline is labelled uncalibrated", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ legacy_model: LEGACY }, { median: 4, p10: 1, p90: 9, today: { median: 9, p10: 2, p90: 22 } }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(NEW_COPY.uncalibrated)).toBeInTheDocument();
  });

  it("BUG-32 (7): the tier map has a legend naming each tier", async () => {
    mount(fake(w6()), `/workbench/projects/p1/runs/${RUN}`);
    const legend = await screen.findByRole("list", { name: NEW_COPY.tierLegend });
    expect(within(legend).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Tier 1 · local rules", "Tier 2 · partly local", "Tier 3 · state proxy", "Excluded"]);
  });

  it("BUG-32 (8): the county table names the county beside its FIPS", async () => {
    mount(fake(w6({ [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { county_name: "Alachua" })]) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(/^About 1,234/);
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    expect(await screen.findByRole("rowheader", { name: "Alachua (12001)" })).toBeInTheDocument();
  });

  // J6 round 2 (reviewer finding): Not modeled reaches the county table and the place map too; no 0-to-0 anywhere for that scenario.
  const PLACES = { scenario: "syn-bill", view_box: [0, -100, 100, 100], map_box: [-82.5, 29.5, -82.2, 29.8], shapes: [
    { id: "county:12001", kind: "county", name: null, d: "M0 -100L100 -100L100 0L0 0Z", area: 10000, median: 0, p10: 0, p90: 0 },
    { id: "place:1225175", kind: "place", name: "Gainesville", d: "M50 -100L100 -100L100 -50L50 -50Z", area: 2500, median: 0, p10: 0, p90: 0 },
  ] };
  it("BUG-31 round 2: a not-modeled scenario's county row says Not modeled with no range, and the place map gives no per-place change", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ not_modeled: NOT_MODELED }), [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { median: 0, p10: 0, p90: 0, county_name: "Alachua" })]), [`GET ${R}/places/map`]: ok(PLACES) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(NEW_COPY.notModeled(2, 2));
    expect(await screen.findByText(NEW_COPY.notModeledMap)).toBeInTheDocument();
    expect(screen.queryByText("Gainesville")).toBeNull(); // no place rank or card
    expect(screen.queryByRole("button", { name: CHANGE_LAYER })).toBeNull(); // no change layer
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    const row = await screen.findByRole("row", { name: /Alachua \(12001\)/ });
    expect(within(row).getAllByRole("cell").map((c) => c.textContent).slice(0, 2)).toEqual([NEW_COPY.notModeledCell, ""]);
    expect(document.body.textContent).not.toMatch(/\b0 to 0\b/);
  });

  it("P1 BUG-31: a not-modeled county row shows no Parcels affected number beside Not modeled", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ not_modeled: NOT_MODELED }), [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { median: 0, p10: 0, p90: 0, county_name: "Alachua", parcels_affected: 40 })]), [`GET ${R}/places/map`]: ok(PLACES) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(NEW_COPY.notModeled(2, 2));
    fireEvent.click(screen.getByRole("tab", { name: "Counties" }));
    const row = await screen.findByRole("row", { name: /Alachua \(12001\)/ });
    const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(cells[0]).toBe(NEW_COPY.notModeledCell);
    expect(cells[cells.length - 1]).toBe("");
  });

  it("P1 BUG-32: each Baseline BPS link takes its year from its URL (co{year}a.txt), no label when the URL has none", async () => {
    const anchor = { county_fips: "12001", first_year: 2021, last_year: 2022, units: 11648, per_year: 5824, ceiling_per_year: 2330.4, ceiling_binding: "bps", source_urls: ["https://www2.census.gov/econ/bps/County/co2019a.txt", "https://example.test/other.txt"] };
    mount(fake(w6({ [`GET ${R}`]: runBody({ bps_anchors: [anchor] }, { median: 4, p10: 1, p90: 9, today: { median: 1001, p10: 300, p90: 4200 } }), [`GET ${R}/counties`]: ok([county("syn-bill", "12001", { county_name: "Alachua" })]) })), `/workbench/projects/p1/runs/${RUN}`);
    const bps = await screen.findByText((_, el) => el?.tagName === "P" && el.textContent?.startsWith(NEW_COPY.bpsAnchor("Alachua", 2021, 2022, "11,648", "5,824")) === true);
    expect(within(bps).getByRole("link", { name: "2019" })).toHaveAttribute("href", anchor.source_urls[0]);
    expect(within(bps).queryByRole("link", { name: "2022" })).toBeNull();
    expect(within(bps).getAllByRole("link")).toHaveLength(2);
  });

  it("BUG-31 round 2: a modeled scenario keeps the place rank and the county range", async () => {
    mount(fake(w6({ [`GET ${R}/places/map`]: ok(PLACES) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText("Gainesville")).toBeInTheDocument();
    expect(screen.queryByText(NEW_COPY.notModeledMap)).toBeNull();
  });

  it("round 2: a modeled scenario shows the bill level with the bill-side mean; a not-modeled one shows no bill level", async () => {
    const means = { "syn-bill": { today: 43.86, bill: 51.2 } };
    const a = mount(fake(w6({ [`GET ${R}`]: runBody({ level_means: means }, { median: 4, p10: 1, p90: 9, today: { median: 9, p10: 2, p90: 22 }, bill: { median: 13, p10: 3, p90: 30 } }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(NEW_COPY.billLevel("13", "3", "30", 5, "51"))).toBeInTheDocument();
    a.unmount();
    mount(fake(w6({ [`GET ${R}`]: runBody({ level_means: means, not_modeled: NOT_MODELED }, { today: { median: 9, p10: 2, p90: 22 }, bill: { median: 9, p10: 2, p90: 22 } }) })), `/workbench/projects/p1/runs/${RUN}`);
    await screen.findByText(NEW_COPY.notModeled(2, 2));
    expect(screen.queryByText(/^Level under the bill/)).toBeNull();
  });

  it("round 2 (F2 API): a scenario with no approved clause says so, with no 0 of 0 count, no clause list and no range", async () => {
    mount(fake(w6({ [`GET ${R}`]: runBody({ not_modeled: [{ scenario: "syn-bill", approved: 0, clauses: [] }] }) })), `/workbench/projects/p1/runs/${RUN}`);
    expect(await screen.findByText(NEW_COPY.notModeledNone)).toBeInTheDocument();
    expect(NEW_COPY.notModeledNone).toBe("Not modeled: this bill has no approved clause, so nothing reaches the model.");
    expect(screen.queryByText(/0 of 0/)).toBeNull();
    expect(screen.queryByRole("list", { name: "Clauses not simulated" })).toBeNull();
    expect(screen.queryByText(/between 0 and 0/)).toBeNull();
    expect(screen.queryByText("exact pre-computed point")).toBeNull();
  });
});
