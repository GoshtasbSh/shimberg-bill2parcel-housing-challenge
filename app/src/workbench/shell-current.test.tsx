// A link to the page the user is on says so (aria-current="page", V31 findings e and f, QA 2026-11-23): the sidebar's Bill link on the
// project page (it shares the project URL with Project tasks) and the AI pill on Settings. Session V28b made them; every value is
// synthetic, never real.
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import type { Transport } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { holdPending } from "./keyStore";
import { NAV } from "./copy";

const P = "/api/projects/{project_id}";
const project = { id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const fake: Transport = {
  now: () => 0,
  timeZone: "UTC",
  async send(req) {
    const map: Record<string, unknown> = {
      "GET /api/projects": [{ id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", has_bill: false, latest_rules_version: null, published_run_id: null, run_count: 0 }],
      [`GET ${P}`]: project,
      [`GET ${P}/rules`]: [],
      [`GET ${P}/runs`]: [],
      "GET /api/jobs": [],
      "GET /api/layers": [],
      "GET /api/llm/providers": { hosts: [], local_mode: false, default: { kind: "replay", host: null, model: "replay", server_key: false }, scores: [] },
    };
    const key = `${req.method} ${req.template}`;
    return key in map ? { status: 200, body: map[key] } : { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
  },
};
function mount(at: string) {
  return render(
    <ApiProvider transport={fake}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}

describe("a link to the current page carries aria-current", () => {
  // Live test 2026-11-30 BUG-9 (J11): Bill now opens the bill panel on the Draft rules page, so on the project page only Project tasks is current.
  it("on the project page, Project tasks is the current page and Bill links to the bill panel", async () => {
    mount("/workbench/projects/p1");
    await screen.findByRole("heading", { level: 1, name: project.title }); // the project has loaded, so the links hold its URL
    const nav = screen.getByRole("navigation", { name: /Project sections/ });
    expect(within(nav).getByRole("link", { name: new RegExp(NAV.tasks) }).getAttribute("aria-current")).toBe("page");
    const bill = within(nav).getByRole("link", { name: new RegExp(`^${NAV.bill}`) });
    expect(bill.getAttribute("aria-current")).toBeNull();
    expect(bill).toHaveAttribute("href", "/workbench/projects/p1/draft#bill");
    expect(within(nav).getByRole("link", { name: new RegExp(NAV.check) }).getAttribute("aria-current")).toBeNull();
  });
  it("on Settings, the AI pill (a link to Settings) is the current page; elsewhere it is not", async () => {
    mount("/workbench/settings");
    const pill = (await screen.findAllByRole("link")).find((a) => a.classList.contains("wb-ai"));
    expect(pill?.getAttribute("aria-current")).toBe("page");
  });
  it("the AI pill names a reader that has a host but no model picked", async () => {
    holdPending(3, "https://api.anthropic.com/v1");
    try {
      mount("/workbench/settings");
      const pill = (await screen.findAllByRole("link")).find((a) => a.classList.contains("wb-ai"));
      expect(pill?.textContent).toContain("Reader 3 has no model picked");
    } finally {
      holdPending(3, null);
    }
  });
  it("on the project page the AI pill is not the current page", async () => {
    mount("/workbench/projects/p1");
    await screen.findByRole("heading", { level: 1, name: project.title });
    const pill = screen.getAllByRole("link").find((a) => a.classList.contains("wb-ai"));
    expect(pill?.getAttribute("aria-current")).toBeNull();
  });
});
