// Behaviour tests for the W4 Data and methods page, Layers tab (/workbench/projects/:id/data) over a fake transport: each layer's source
// is its source_url host, its version the snapshot date or "not fetched", its status the registry word with its problem and known
// limits, the switch shows state only, live mode has no Create variant run or Add a layer button, and the Methods tab says variant runs
// come from the CLI or the API. Session V28b made them (WP2a, lead W4-1 to W4-4); every value is synthetic, never real.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { DATA } from "./copy";

const P = "/api/projects/{project_id}";
const project = { id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const layer = (over: Record<string, unknown>) => ({
  id: "syn-a", name: "Synthetic A", status: "connected", coverage: "county", snapshot: { date: "2000-01-03", sha256: "a".repeat(64), rows: 3 },
  has_data: true, steps: ["feasibility", "map"], problem: null, known_limits: [], source_url: "https://data.example.test/a.zip", license: "CC0-1.0", ...over,
});
const LAYERS = [
  layer({}),
  layer({ id: "syn-b", name: "Synthetic B", status: "proposed", snapshot: null, has_data: false, steps: ["costs"], source_url: null, known_limits: ["a synthetic limit"] }),
  layer({ id: "syn-c", name: "Synthetic C", status: "invalid", problem: "a synthetic problem", has_data: true }),
];

const METHODS = {
  equations: [{ title: "Synthetic step one", formula: "g = a / b - 1", body: "A synthetic meaning.", source: "Synthetic source 1" }],
  methods: [
    { slot: "option_rule", id: "syn_rule", version: "1.0.0", default: true, formula: "pick = f(g)", gloss: "A synthetic gloss.", sources: ["Synthetic citation"], tests: ["tests/test_syn.py::test_a"] },
    { slot: "demand_ceiling", id: "none", version: "1.0.0", default: false, formula: "capped = total", gloss: "No cap.", sources: ["design choice, no published source"], tests: [] },
  ],
};

function fake(layers: unknown[] = LAYERS): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  const map: Record<string, unknown> = {
    [`GET ${P}`]: project,
    [`GET ${P}/rules`]: [],
    [`GET ${P}/runs`]: [],
    "GET /api/jobs": [],
    "GET /api/layers": layers,
    "GET /api/methods": METHODS,
  };
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      const key = `${req.method} ${req.template}`;
      return key in map ? { status: 200, body: map[key] } : { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
    },
  };
}
function mount(t: Transport, at = "/workbench/projects/p1/data") {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}

describe("W4 Data and methods, Layers tab", () => {
  it("lists each layer with its source host, version, steps and registry status", async () => {
    mount(fake());
    const table = await screen.findByRole("table", { name: DATA.caption });
    const a = within(table).getByRole("row", { name: /Synthetic A/ });
    expect(within(a).getByText("data.example.test")).toBeTruthy();
    expect(within(a).getByText(DATA.fetched("2000-01-03"))).toBeTruthy();
    expect(within(a).getByText("Feasibility, Map")).toBeTruthy();
    expect(within(a).getByText("connected")).toBeTruthy();
    expect(within(a).getByRole("img", { name: DATA.inUse })).toBeTruthy();
    const b = within(table).getByRole("row", { name: /Synthetic B/ });
    expect(within(b).getByText(DATA.noSource)).toBeTruthy();
    expect(within(b).getByText(DATA.notFetched)).toBeTruthy();
    expect(within(b).getByText("proposed")).toBeTruthy();
    expect(within(b).getByRole("img", { name: DATA.notInUse })).toBeTruthy();
    expect(within(b).getByRole("button", { name: /^Details: how it was collected/ })).toBeTruthy();
    const c = within(table).getByRole("row", { name: /Synthetic C/ });
    expect(within(c).getByText("invalid")).toBeTruthy();
    expect(within(c).getByText("a synthetic problem")).toBeTruthy();
    expect(within(c).getByRole("img", { name: DATA.notInUse })).toBeTruthy();
  });

  it("has no Create variant run or Add a layer button and says variant runs come from the CLI or the API", async () => {
    mount(fake());
    await screen.findByRole("table", { name: DATA.caption });
    expect(screen.queryByRole("button", { name: /variant/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /add a layer/i })).toBeNull();
    expect(screen.getByText(DATA.variantLater)).toBeTruthy();
    expect(screen.getByRole("heading", { name: DATA.licence })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: DATA.title })).toBeTruthy();
  });

  it("opens the Methods tab (by click and by arrow key), which lists the model equations", async () => {
    mount(fake());
    await screen.findByRole("table", { name: DATA.caption });
    const layers = screen.getByRole("tab", { name: DATA.layers });
    expect(layers.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(layers, { key: "ArrowRight" });
    expect((await screen.findByRole("tab", { name: DATA.methods })).getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByRole("heading", { name: "The model in 1 equations" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: DATA.layers }));
    expect(await screen.findByRole("table", { name: DATA.caption })).toBeTruthy();
  });

  it("Details open in a full-width row under the layer: how it was collected, source link, fetch command, join, refresh, licence, limits", async () => {
    const rich = [layer({ id: "syn-d", name: "Synthetic D", collection: "This script fetches a synthetic file.", fetch_command: "b2p data fetch syn-d", join_key: "co_no", refresh_cadence: "yearly", source_files: ["https://data.example.test/a.zip", "https://data.example.test/b.zip"], known_limits: ["a synthetic limit"] })];
    mount(fake(rich));
    const table = await screen.findByRole("table", { name: DATA.caption });
    const open = within(table).getByRole("button", { name: /^Details: how it was collected/ });
    expect(open.getAttribute("aria-expanded")).toBe("false");
    expect(table.querySelector(".wdl-drow")).toBeNull(); // no hidden boxes while closed (1.4.12, V31 a)
    fireEvent.click(open);
    const row = await waitFor(() => {
      const r = table.querySelector<HTMLElement>("#layer-syn-d");
      if (!r) throw new Error("no details row");
      return r;
    });
    expect(within(row).getByText("This script fetches a synthetic file.")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "https://data.example.test/a.zip" })).toBeTruthy();
    expect(within(row).getByRole("link", { name: "https://data.example.test/b.zip" })).toBeTruthy();
    expect(within(row).getByText("b2p data fetch syn-d")).toBeTruthy();
    expect(within(row).getByText("co_no")).toBeTruthy();
    expect(within(row).getByText("yearly")).toBeTruthy();
    expect(within(row).getByText("CC0-1.0")).toBeTruthy();
    expect(within(row).getByText("a synthetic limit")).toBeTruthy();
    fireEvent.click(within(table).getByRole("button", { name: "Hide details" }));
    await waitFor(() => expect(table.querySelector(".wdl-drow")).toBeNull());
  });

  it("the Methods tab lists the equations and every registered method with the default marked, its sources and tests", async () => {
    mount(fake(), "/workbench/projects/p1/data?tab=methods");
    const eq = await screen.findByRole("table", { name: /Model equations/ });
    expect(within(eq).getByText("g = a / b - 1")).toBeTruthy();
    expect(within(eq).getByText("Synthetic source 1")).toBeTruthy();
    const reg = screen.getByRole("table", { name: /Registered methods/ });
    const used = within(reg).getByRole("row", { name: /syn_rule@1\.0\.0/ });
    expect(within(used).getByText("used by default")).toBeTruthy();
    expect(within(used).getByText("Synthetic citation")).toBeTruthy();
    expect(within(used).getByText("tests/test_syn.py::test_a")).toBeTruthy();
    expect(within(within(reg).getByRole("row", { name: /none@1\.0\.0/ })).queryByText("used by default")).toBeNull();
  });

  it("deep-links ?tab=methods and says so on Layers when no layer is registered", async () => {
    mount(fake([]), "/workbench/projects/p1/data?tab=methods");
    expect(await screen.findByRole("heading", { name: "Registered methods" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: DATA.layers }));
    expect(await screen.findByText(DATA.none)).toBeTruthy();
  });
});
