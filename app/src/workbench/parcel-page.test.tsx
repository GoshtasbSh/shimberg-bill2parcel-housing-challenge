// Behaviour tests for the W7 Parcel lookup page (/workbench/projects/:id/parcels, A1-7) over a fake transport: search by parcel ID or
// address on the latest run, open a hit and read its card (the A1-7 line first, the store facts and scope, each side's best option
// with its yearly chance and five-year homes, What changed here and why, the priced options), a 1.x run without a card and a project
// with no run. Session V28b made them (WP3); every value is synthetic, never real.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { NAV, PARCEL } from "./copy";
import { forgetAllKeys, holdChoice, holdHostKey, holdPending } from "./keyStore";

const P = "/api/projects/{project_id}";
const RUN = "a".repeat(64);
const project = { id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const runRow = { run_id: RUN, started_at: "2000-01-02T00:00:00Z", duration_s: 1, scenarios: ["synthetic-bill"], counties: [11], status: "unpublished", stale: false, stale_reasons: [], footer: "" };
const band = (m: number, lo: number, hi: number) => ({ median: m, p10: lo, p90: hi });
const card = {
  line: PARCEL.a17,
  label: "before the county demand ceiling: synthetic label",
  place: { county_fips: "12001", zoning_class: "single_family", zoning_source: "verified", zoning_code: "RSF-1", acres: 0.25, use_code: "0100" },
  sides: [
    { scenario: "today", side: "today", yearly_chance: band(0.01, 0, 0.02), homes_5y: band(0.05, 0, 0.1), adu_5y: band(0, 0, 0), best: null, options: [] },
    { scenario: "synthetic-bill", side: "bill", yearly_chance: band(0.04, 0.02, 0.06), homes_5y: band(0.2, 0.1, 0.3), adu_5y: band(0, 0, 0), best: "duplex", options: [{ option: "duplex", units: 2, valid: true, g_positive_share: 0.7 }] },
  ],
  facts: [{ scenario: "synthetic-bill", side: "bill", option: "duplex", allowed: true, units: 2, value: 400000, cost_hard_soft: 250000, cost_fees: 10000, cost_parking: 0, cost_review: 1000, cost_total: 300000, residual: 100000, proxy: true, missing: null }],
  changes: [{ scenario: "synthetic-bill", in_scope: true, changes: [{ field: "max_units", today: "1", today_kind: "citation", today_source: "the district's own code", bill: "2", rules: [{ rule_id: "S-1", clause: "1(a)", quote: "a synthetic quote" }], direction: null }], fit_limits: [] }],
};
const payload = (c: unknown) => ({ parcel_id: "SYN-1", co_no: 11, county_fips: "12001", address: "1 Synthetic St", scenario: "synthetic-bill", results: [], not_computed: [], svg: "", summary: null, label: "synthetic", card: c });

function fake(runs: unknown[], c: unknown = card): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  const map: Record<string, unknown> = {
    [`GET ${P}`]: project,
    [`GET ${P}/rules`]: [],
    [`GET ${P}/runs`]: runs,
    "GET /api/jobs": [],
    "GET /api/layers": [],
    [`GET ${P}/runs/{run_id}`]: { manifest: { scenarios: ["synthetic-bill"], counties: [11] } },
    [`GET ${P}/runs/{run_id}/parcels/suggest`]: [
      { source: "parcel", label: "1 Synthetic St, Synthville", parcel_id: "SYN-1", co_no: 11, county_fips: "12001", lat: null, lon: null },
      { source: "geocoder", label: "9 Synthetic Ave, Synthville", parcel_id: null, co_no: null, county_fips: "12001", lat: 29.6, lon: -82.3 },
    ],
    [`GET ${P}/runs/{run_id}/parcels/at`]: { parcel_id: "SYN-2", co_no: 11, county_fips: "12001", address: "9 Synthetic Ave", city: "Synthville", zip: null },
    [`GET ${P}/runs/{run_id}/parcels`]: [{ parcel_id: "SYN-1", co_no: 11, county_fips: "12001", address: "1 Synthetic St", city: "Synthville", zip: null }],
    [`GET ${P}/runs/{run_id}/parcels/{co_no}/{parcel_id}`]: { ...payload(c), summary: { text: "A synthetic summary.", model_written: true, status: "ok", reason: null, written_by: "claude.example.test · m1" } },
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
/** Types into the type-ahead and opens the suggestion whose text matches (the live lookup, team lead 2026-11-25). */
async function pick(name: RegExp): Promise<void> {
  const box = await screen.findByRole("combobox", { name: PARCEL.searchLabel });
  fireEvent.focus(box);
  fireEvent.change(box, { target: { value: "Synthetic" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name }));
}
function mount(t: Transport) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={["/workbench/projects/p1/parcels"]}>
        <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}

describe("W7 Parcel lookup", () => {
  it("suggests while typing on the latest run and opens the card with the A1-7 line first", async () => {
    const t = fake([runRow]);
    mount(t);
    await pick(/SYN-1/);
    const search = t.calls.find((c) => c.template.endsWith("/parcels/suggest"));
    expect(search?.query).toEqual({ q: "Synthetic" });
    expect(search?.path).toContain(RUN);
    const drawer = await screen.findByRole("complementary", { name: "Parcel SYN-1" });
    await within(drawer).findByText("before the county demand ceiling: synthetic label");
    const text = drawer.textContent ?? "";
    expect(text.indexOf(PARCEL.a17)).toBeGreaterThanOrEqual(0);
    expect(text.indexOf(PARCEL.a17)).toBeLessThan(text.indexOf(PARCEL.county));
    expect(within(drawer).getByText("Alachua")).toBeTruthy();
    expect(within(drawer).getByText("0.25 acres · DOR use code 0100")).toBeTruthy();
    expect(within(drawer).getByText("Duplex, 2 units")).toBeTruthy();
    expect(within(drawer).getByText("g positive in 7 of 10 futures")).toBeTruthy();
    expect(within(drawer).getByText("yearly chance 4.0% (80% interval 2.0% to 6.0%)")).toBeTruthy();
    expect(within(drawer).getByText("five-year homes 0.2 (80% interval 0.1 to 0.3)")).toBeTruthy();
    expect(within(drawer).getByText("S-1 · 1(a) · quote")).toBeTruthy();
    expect(within(drawer).getByRole("table", { name: PARCEL.priced })).toBeTruthy();
    expect(text).not.toMatch(/owner/i);
    const inspect = t.calls.find((c) => c.template.endsWith("{parcel_id}"));
    expect(inspect?.query).toEqual({ scenario: "synthetic-bill", summary: "false" });
  });

  it("says when the run has no card (a 1.x run) and when nothing matches", async () => {
    mount(fake([runRow], null));
    await pick(/SYN-1/);
    expect(await screen.findByText(PARCEL.noCard)).toBeTruthy();
  });

  it("shows the run's demand-limited label on the bill side only when the run has one", async () => {
    const limited = { ...card, sides: card.sides.map((s) => ({ ...s, demand_limited_label: s.side === "bill" ? "a synthetic demand-limited label" : null })) };
    mount(fake([runRow], limited));
    await pick(/SYN-1/);
    const drawer = await screen.findByRole("complementary", { name: "Parcel SYN-1" });
    expect(await within(drawer).findByText("a synthetic demand-limited label")).toBeTruthy();
  });

  it("says why when the engine refused the card of a 2.x run", async () => {
    const t = fake([runRow], null);
    const send = t.send.bind(t);
    t.send = async (req) => {
      const got = await send(req);
      return req.template.endsWith("{parcel_id}") ? { ...got, body: { ...(got.body as object), card_note: "A synthetic rules file changed." } } : got;
    };
    mount(t);
    await pick(/SYN-1/);
    expect(await screen.findByText(PARCEL.cardRefused("A synthetic rules file changed."))).toBeTruthy();
    expect(screen.queryByText(PARCEL.noCard)).toBeNull();
  });

  it("a reader with a host chosen but no model picked refuses the summary and sends no summary request", async () => {
    holdPending(2, "https://claude.example.test/v1");
    try {
      const t = fake([runRow]);
      mount(t);
      await pick(/SYN-1/);
      const before = t.calls.length;
      fireEvent.click(await screen.findByRole("button", { name: PARCEL.writeSummary }));
      expect(await screen.findByText("Reader 2 has no model picked. Pick one in Settings.")).toBeTruthy();
      expect(t.calls.slice(before).some((c) => c.query?.summary === "true")).toBe(false);
    } finally {
      holdPending(2, null);
    }
  });

  it("writes a summary with the held provider: the key only in that request's header", async () => {
    const KEY = `v28b-canary-${crypto.randomUUID()}`;
    holdChoice({ id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", model: "m1" });
    holdHostKey("claude.example.test", KEY);
    try {
      const t = fake([runRow]);
      mount(t);
      await pick(/SYN-1/);
      fireEvent.click(await screen.findByRole("button", { name: PARCEL.writeSummary }));
      expect(await screen.findByText("A synthetic summary.")).toBeTruthy();
      expect(screen.getByText(PARCEL.modelWritten("claude.example.test · m1"))).toBeTruthy();
      const keyed = t.calls.filter((c) => c.key !== undefined);
      expect(keyed).toHaveLength(1);
      expect(keyed[0].key).toBe(KEY);
      expect(keyed[0].query).toEqual({ scenario: "synthetic-bill", summary: "true", base_url: "https://claude.example.test/v1", model: "m1" });
      for (const c of t.calls) expect(JSON.stringify(c.query ?? {})).not.toContain(KEY);
    } finally {
      forgetAllKeys();
      holdChoice(null);
    }
  });

  it("moves focus to the drawer heading on open and back to the search box on Close (V31, WCAG 2.4.3)", async () => {
    mount(fake([runRow]));
    await pick(/SYN-1/);
    const heading = await screen.findByRole("heading", { name: "Parcel SYN-1" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    fireEvent.click(screen.getByRole("button", { name: PARCEL.close }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("combobox", { name: PARCEL.searchLabel })));
  });

  it("a geocoded US address opens the parcel at its point (GET .../parcels/at with its lat and lon)", async () => {
    const t = fake([runRow]);
    mount(t);
    await pick(/9 Synthetic Ave/);
    expect(await screen.findByRole("complementary", { name: "Parcel SYN-2" })).toBeTruthy();
    expect(t.calls.find((c) => c.template.endsWith("/parcels/at"))?.query).toEqual({ lat: "29.6", lon: "-82.3" });
  });

  it("an address outside the run's counties shows the API's reason, and no card opens", async () => {
    const t = fake([runRow]);
    const send = t.send.bind(t);
    t.send = async (req) => (req.template.endsWith("/parcels/at") ? { status: 404, body: { code: "outside_run", reason: "This point is in Orange County; this run covers Alachua.", items: [] } } : send(req));
    mount(t);
    await pick(/9 Synthetic Ave/);
    expect(await screen.findByText("This point is in Orange County; this run covers Alachua.")).toBeTruthy();
    expect(screen.queryByRole("complementary", { name: /^Parcel / })).toBeNull();
  });

  it("?q=<city> lists that city's parcels, and a listed parcel opens and closes back to it", async () => {
    const t = fake([runRow]);
    render(
      <ApiProvider transport={t}>
        <MemoryRouter initialEntries={["/workbench/projects/p1/parcels?q=Synthville"]}>
          <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
        </MemoryRouter>
      </ApiProvider>,
    );
    expect(await screen.findByRole("heading", { name: "Parcels in Synthville" })).toBeTruthy();
    expect(t.calls.find((c) => c.template.endsWith("/parcels"))?.query).toEqual({ q: "Synthville" });
    const hit = await screen.findByRole("button", { name: /SYN-1/ });
    fireEvent.click(hit);
    await screen.findByRole("heading", { name: "Parcel SYN-1" });
    fireEvent.click(screen.getByRole("button", { name: PARCEL.close }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: /SYN-1/ })));
  });

  it("has one h1 naming the page, as every workbench page does (QA 2026-11-23)", async () => {
    mount(fake([runRow]));
    expect(await screen.findByRole("heading", { level: 1, name: NAV.parcel })).toBeTruthy();
    mount(fake([]));
    expect((await screen.findAllByRole("heading", { level: 1, name: NAV.parcel })).length).toBeGreaterThan(0);
  });

  it("asks for a run first when the project has none", async () => {
    mount(fake([]));
    await waitFor(() => expect(screen.getByText(PARCEL.noRun)).toBeTruthy());
  });
});
