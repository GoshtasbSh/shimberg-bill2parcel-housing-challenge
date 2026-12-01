// Behaviour tests for the W4 Data and methods page, Layers tab (/workbench/projects/:id/data) over a fake transport: each layer's source
// is its source_url host, its version the snapshot date or "not fetched", its status the registry word with its problem and known
// limits, the switch shows state only, live mode has no Create variant run or Add a layer button, and the Methods tab says variant runs
// come from the CLI or the API. Session V28b made them (WP2a, lead W4-1 to W4-4); every value is synthetic, never real.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
    expect(within(a).getByText("2000-01-03")).toBeTruthy();
    expect(within(a).getByText("Feasibility, Map")).toBeTruthy();
    expect(within(a).getByText("connected")).toBeTruthy();
    expect(within(a).getByText(DATA.inUse)).toBeTruthy();
    const b = within(table).getByRole("row", { name: /Synthetic B/ });
    expect(within(b).getByText(DATA.noSource)).toBeTruthy();
    expect(within(b).getByText(DATA.notFetched)).toBeTruthy();
    expect(within(b).getByText("proposed")).toBeTruthy();
    expect(within(b).getByText(DATA.notInUse)).toBeTruthy();
    expect(within(b).getByRole("button", { name: /^Details: how it was collected/ })).toBeTruthy();
    const c = within(table).getByRole("row", { name: /Synthetic C/ });
    expect(within(c).getByText("invalid")).toBeTruthy();
    expect(within(c).getByText("a synthetic problem")).toBeTruthy();
    expect(within(c).getByText(DATA.notInUse)).toBeTruthy();
  });

  it("has no Create variant run or Add a layer button and says variant runs come from the CLI or the API", async () => {
    mount(fake());
    await screen.findByRole("table", { name: DATA.caption });
    expect(screen.queryByRole("button", { name: /variant/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /add a layer/i })).toBeNull();
    expect(screen.getAllByText(DATA.variantLater).length).toBe(1);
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
    const open = within(table).getByRole("button", { name: /^Details: how it was collected.*Synthetic D/ });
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
    fireEvent.click(within(table).getByRole("button", { name: /^Hide details.*Synthetic D/ }));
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

describe("BUG-27 Data page honesty", () => {
  it("has no fake switch and no lede promising a toggle; the note sits above the table", async () => {
    mount(fake());
    const table = await screen.findByRole("table", { name: DATA.caption });
    expect(table.querySelector(".wdl-switch")).toBeNull();
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByText(/Turning a layer off or swapping it creates a new run/)).toBeNull();
    const note = screen.getByText(DATA.variantLater);
    expect(note.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows a legend for every status word and for In use", async () => {
    mount(fake());
    await screen.findByRole("table", { name: DATA.caption });
    const legend = screen.getByRole("group", { name: DATA.legendTitle });
    for (const w of ["connected", "partial", "stale", "proposed", "missing", "invalid"]) expect(within(legend).getByText(w)).toBeTruthy();
    expect(within(legend).getByText(DATA.inUse)).toBeTruthy();
    expect(within(legend).getByText(DATA.inUseMeans)).toBeTruthy();
  });

  it("renames Version to Source date and gives an empty Used by cell its words", async () => {
    mount(fake([layer({ id: "syn-e", name: "Synthetic E", steps: [] })]));
    const table = await screen.findByRole("table", { name: DATA.caption });
    expect(within(table).queryByRole("columnheader", { name: "Version" })).toBeNull();
    expect(within(table).getByRole("columnheader", { name: DATA.sourceDate })).toBeTruthy();
    expect(within(table).getByText(DATA.notUsed)).toBeTruthy();
  });

  it("gives each Details button the layer name", async () => {
    mount(fake());
    const table = await screen.findByRole("table", { name: DATA.caption });
    const names = within(table).getAllByRole("button", { name: /^Details/ }).map((b) => b.getAttribute("aria-label"));
    expect(new Set(names).size).toBe(3);
    expect(names[0]).toContain("Synthetic A");
  });
});

describe("BUG-28 Methods tab for a judge", () => {
  const RICH = {
    equations: [
      { title: "Margin", formula: "g = RLV / acquisition - 1", body: "m", source: "AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and fn 24 (team lead, 2026-11-11)" },
      { title: "Chance", formula: "P = logistic(alpha + shock + beta x g)", body: "c", source: "D-1.1 option rule (max_g): design choice, no published source" },
    ],
    methods: [
      { slot: "option_rule", id: "smooth_max", version: "2.0.0", default: true, formula: "softmax", gloss: "g", sources: ["Train (2009) Discrete Choice Methods with Simulation, eq. 3.6 p.36; Waddell (2003) UrbanSim technical report, p.28 (see https://example.test/w.pdf)"], tests: ["tests/a.py"] },
      { slot: "demand_ceiling", id: "bebr_identity", version: "1.0.0", default: true, formula: "ceiling", gloss: "g", sources: ["BEBR Estimates of Population 2025 p.6 (P = H x PPH + GQ)"], tests: [] },
    ],
  };
  const open = async () => {
    const t = fake();
    const orig = t.send.bind(t);
    t.send = async (req) => (req.template === "/api/methods" ? { status: 200, body: RICH } : orig(req));
    mount(t, "/workbench/projects/p1/data?tab=methods");
    await screen.findByRole("heading", { name: "Registered methods" });
  };

  it("defines every term in a key of terms", async () => {
    await open();
    const key = screen.getByRole("region", { name: DATA.termsTitle });
    for (const w of ["RLV", "alpha", "beta", "hazard", "shock", "logistic", "softmax", "BEBR"]) expect(within(key).getByText(w)).toBeTruthy();
  });

  it("names the ceiling a team estimate and marks a Terner line NOT VERIFIED only when it has no link", async () => {
    await open();
    expect(screen.getByText(DATA.ceilingEstimate)).toBeTruthy();
    expect(screen.getAllByText("NOT VERIFIED").length).toBe(1); // the RICH "Margin" line has no URL
    const linked = { ...RICH, equations: [{ ...RICH.equations[0], source: "x", source_lines: ["Casey et al. (2022) Terner Center, https://example.test/brief.pdf"] }] };
    const t = fake();
    const orig = t.send.bind(t);
    t.send = async (req) => (req.template === "/api/methods" ? { status: 200, body: linked } : orig(req));
    cleanup();
    mount(t, "/workbench/projects/p1/data?tab=methods");
    await screen.findByRole("heading", { name: "Registered methods" });
    expect(screen.queryByText("NOT VERIFIED")).toBeNull();
    expect(screen.getByRole("link", { name: "https://example.test/brief.pdf" })).toBeTruthy();
  });

  it("states beta only as the payload says it, and points to a run's Sensitivity tab for the sweep and the ceiling flag", async () => {
    await open();
    expect(screen.queryByText(/Beta is registered at 0/)).toBeNull();
    expect(screen.queryByText(/beta is 0 at the default/)).toBeNull();
    expect(screen.getByText(DATA.sensitivityNote)).toBeTruthy();
    expect(DATA.sensitivityNote).toMatch(/Results page/); // P1 BUG-28: the ceiling line is on Results (Baseline), not the Sensitivity tab
    expect(DATA.sensitivityNote).not.toMatch(/how often the demand ceiling binds are per run: see a run's Sensitivity tab/);
    cleanup();
    const withNote = { ...RICH, equations: [{ ...RICH.equations[1], notes: ["beta is 0 at the default (registered point): synthetic words."] }] };
    const t = fake();
    const orig = t.send.bind(t);
    t.send = async (req) => (req.template === "/api/methods" ? { status: 200, body: withNote } : orig(req));
    mount(t, "/workbench/projects/p1/data?tab=methods");
    await screen.findByRole("heading", { name: "Registered methods" });
    const key = screen.getByRole("region", { name: DATA.termsTitle });
    expect(within(key).getByText("beta is 0 at the default (registered point): synthetic words.")).toBeTruthy();
  });

  it("shows the tests as a count in plain words, the file paths only inside a details for experts", async () => {
    await open();
    const reg = screen.getByRole("table", { name: /Registered methods/ });
    const row = within(reg).getByRole("row", { name: /smooth_max@2\.0\.0/ });
    const sum = within(row).getByText(DATA.testsCount(1));
    expect(sum.tagName).toBe("SUMMARY");
    expect(sum.closest("details")?.textContent).toContain("tests/a.py");
    expect(within(within(reg).getByRole("row", { name: /bebr_identity/ })).getByText("none listed")).toBeTruthy();
  });

  it("shows a plain name beside each method id and one source per line with a link", async () => {
    await open();
    const reg = screen.getByRole("table", { name: /Registered methods/ });
    const row = within(reg).getByRole("row", { name: /smooth_max@2\.0\.0/ });
    expect(within(row).getByText(/Smooth best-margin/)).toBeTruthy();
    expect(within(row).getByText(/Train \(2009\)/).tagName).toBe("LI");
    expect(within(row).getByRole("link", { name: "https://example.test/w.pdf" })).toBeTruthy();
    expect(within(reg).getByText(DATA.teamEstimate)).toBeTruthy();
  });

  it("cites Train 2009 eq 3.6 and the IIA caveat on a logit step labelled design choice", async () => {
    await open();
    expect(screen.getByText(DATA.logitNote)).toBeTruthy();
  });
});

describe("BUG-27/28 follow-up: fetched on and the payload's own source lines and notes", () => {
  it("adds a Fetched on column: the date only, or not recorded", async () => {
    mount(fake([layer({ fetched_at: "2000-01-04T12:30:00Z" }), layer({ id: "syn-n", name: "Synthetic N", fetched_at: null })]));
    const table = await screen.findByRole("table", { name: DATA.caption });
    expect(within(table).getByRole("columnheader", { name: DATA.fetchedOn })).toBeTruthy();
    expect(within(within(table).getByRole("row", { name: /Synthetic A/ })).getByText("2000-01-04")).toBeTruthy();
    expect(within(within(table).getByRole("row", { name: /Synthetic N/ })).getByText(DATA.notRecorded)).toBeTruthy();
  });

  it("shows source_lines one per line, notes as caveats, and never refs", async () => {
    const t = fake();
    const eq = { title: "Synthetic step one", formula: "g = a / b - 1", body: "Meaning.", source: "Old one; old two", source_lines: ["First (a; b)", "Second line"], notes: ["A synthetic caveat."], refs: "SECRET-REF" };
    const row = { slot: "option_rule", id: "syn_rule", version: "1.0.0", default: true, formula: "p", gloss: "G.", sources: ["x; y"], source_lines: undefined, tests: [], notes: ["A method caveat."], refs: ["SECRET-REF-2"] };
    const send = t.send.bind(t);
    t.send = async (req) => (req.template === "/api/methods" ? { status: 200, body: { equations: [eq], methods: [row] } } : send(req));
    mount(t, "/workbench/projects/p1/data?tab=methods");
    fireEvent.click(await screen.findByRole("tab", { name: /Methods/ }));
    const items = await screen.findAllByText(/First \(a; b\)|Second line/);
    expect(items).toHaveLength(2);
    expect(screen.queryByText(/old one/)).toBeNull();
    expect(screen.getByText("A synthetic caveat.")).toBeTruthy();
    expect(screen.getByText("A method caveat.")).toBeTruthy();
    expect(screen.getByText("x")).toBeTruthy();
    expect(screen.queryByText(/SECRET-REF/)).toBeNull();
  });
});
