// Tests for the bills dashboard at /workbench (V28 addition WD-1, Decisions "V28 bills dashboard" 2026-11-14): one row per project
// with its latest run and the five step states, Open, See results only with a passed run, New bill to the draft page, and the
// last-opened project highlighted without a redirect. Session V28 made them (BN-4).
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { COPY, DASH } from "./copy";
import { LAST_PROJECT_KEY } from "./Entry";

type Reply = { status: number; body: unknown };
function fake(map: Record<string, Reply | ((req: WbRequest) => Reply)>): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => Date.parse("2000-03-01T10:00:00Z"),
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
const summary = (id: string, extra: Record<string, unknown> = {}) => ({ id, title: `Synthetic ${id}`, created_at: "2000-01-0" + id.slice(1) + "T00:00:00Z", label: "synthetic", has_bill: false, latest_rules_version: null, published_run_id: null, run_count: 0, ...extra });
const run = (run_id: string, status: string, started_at: string, stale = false) => ({ run_id, status, started_at, stale, stale_reasons: [], counties: [11], scenarios: ["s"], duration_s: 1, footer: "synthetic" });
const layer = { name: "l", has_data: true, problem: null, known_limits: [] };

function Where(): React.JSX.Element {
  return <output data-testid="where">{useLocation().pathname}</output>;
}
function mount(t: Transport) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={["/workbench"]}>
        <Routes>
          {workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
        </Routes>
        <Where />
      </MemoryRouter>
    </ApiProvider>,
  );
}
const where = () => screen.getByTestId("where").textContent;

const three = () =>
  fake({
    "GET /api/projects": ok([
      summary("p1"),
      summary("p2", { has_bill: true, latest_rules_version: "1.0.0", run_count: 2, published_run_id: "r-b" }),
      summary("p3", { has_bill: true, latest_rules_version: "1.0.0", run_count: 1 }),
    ]),
    "GET /api/layers": ok([layer]),
    [`GET ${P}/runs`]: (req) =>
      req.path.includes("/p2/") ? ok([run("r-a", "unpublished", "2000-02-01T00:00:00Z"), run("r-b", "published", "2000-02-03T00:00:00Z")]) : ok([run("r-c", "archived", "2000-02-02T00:00:00Z", true)]),
  });

afterEach(() => {
  try {
    localStorage.clear();
  } catch {
    /* storage may be blocked */
  }
});

describe("bills dashboard (/workbench)", () => {
  it("lists every project, one row each, and stays on /workbench even with a last-opened project", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "p2");
    mount(three());
    const list = await screen.findByRole("list", { name: DASH.listLabel });
    expect(list.querySelectorAll(":scope > li")).toHaveLength(3);
    expect(screen.getByRole("heading", { level: 1, name: DASH.title })).toBeInTheDocument();
    expect(where()).toBe("/workbench");
    const p2 = screen.getByRole("listitem", { name: "Synthetic p2" });
    expect(p2).toHaveAttribute("aria-current", "true");
    expect(within(p2).getByText(DASH.lastOpened)).toBeInTheDocument();
  });
  it("shows the latest run's status, date and short id, and the five step states", async () => {
    mount(three());
    const p2 = await screen.findByRole("listitem", { name: "Synthetic p2" });
    expect(within(p2).getByText(COPY.runStatus.published)).toBeInTheDocument();
    expect(within(p2).getByText("3 Feb")).toBeInTheDocument();
    expect(within(p2).getByText("r-b")).toBeInTheDocument();
    const steps = within(p2).getByRole("list", { name: DASH.stepsLabel });
    expect(within(steps).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      `${COPY.addBill}: ${COPY.done}`,
      `${COPY.reviewRules}: ${COPY.done}`,
      `${COPY.chooseLayers}: ${COPY.done}`,
      `${COPY.checkAndRun}: ${COPY.done}`,
      `${COPY.previewPublish}: ${COPY.done}`,
    ]);
    const p1 = screen.getByRole("listitem", { name: "Synthetic p1" });
    expect(within(p1).getByText(DASH.noRuns)).toBeInTheDocument();
    expect(within(within(p1).getByRole("list", { name: DASH.stepsLabel })).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      `${COPY.addBill}: ${DASH.notStarted}`,
      `${COPY.reviewRules}: ${COPY.cannotStart}`,
      `${COPY.chooseLayers}: ${COPY.done}`,
      `${COPY.checkAndRun}: ${COPY.cannotStart}`,
      `${COPY.previewPublish}: ${COPY.cannotStart}`,
    ]);
  });
  it("asks for runs only for projects that have one", async () => {
    const t = three();
    mount(t);
    await screen.findByRole("listitem", { name: "Synthetic p2" });
    const runCalls = t.calls.filter((c) => c.template === `${P}/runs`).map((c) => c.path);
    expect(runCalls.sort()).toEqual(["/api/projects/p2/runs", "/api/projects/p3/runs"]);
  });
  it("Open goes to the project; See results shows only for a passed run and opens it", async () => {
    mount(three());
    const p2 = await screen.findByRole("listitem", { name: "Synthetic p2" });
    expect(within(screen.getByRole("listitem", { name: "Synthetic p1" })).queryByRole("link", { name: /See results/ })).toBeNull();
    // p3's only run is stale (archived): no passed run.
    expect(within(screen.getByRole("listitem", { name: "Synthetic p3" })).queryByRole("link", { name: /See results/ })).toBeNull();
    expect(within(p2).getByRole("link", { name: `${DASH.open} Synthetic p2` })).toHaveAttribute("href", "/workbench/projects/p2");
    fireEvent.click(within(p2).getByRole("link", { name: `${DASH.seeResults} Synthetic p2` }));
    await waitFor(() => expect(where()).toBe("/workbench/projects/p2/runs/r-b"));
  });
  it("New bill posts {title} and lands on the new project's draft page (W2)", async () => {
    const t = fake({ "GET /api/projects": ok([summary("p1")]), "GET /api/layers": ok([]), "POST /api/projects": { status: 201, body: { id: "new1" } } });
    mount(t);
    fireEvent.click(await screen.findByRole("button", { name: DASH.newBill }));
    fireEvent.change(screen.getByLabelText("Project title"), { target: { value: "My synthetic bill" } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(where()).toBe("/workbench/projects/new1/draft"));
    expect(t.calls.find((c) => c.method === "POST")?.body).toEqual({ title: "My synthetic bill" });
  });
  it("a failed layers call does not hide the list (that step shows not started)", async () => {
    mount(fake({ "GET /api/projects": ok([summary("p1")]), "GET /api/layers": { status: 500, body: { code: "internal", reason: "x", items: [] } } }));
    const p1 = await screen.findByRole("listitem", { name: "Synthetic p1" });
    expect(within(p1).getByText(`${COPY.chooseLayers}: ${DASH.notStarted}`)).toBeInTheDocument();
  });
});
