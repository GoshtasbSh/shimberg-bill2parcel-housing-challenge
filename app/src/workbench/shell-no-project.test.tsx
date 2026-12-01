// Tests for the workbench shell with no project open (live test 2026-11-30, BUG-1, BUG-2, BUG-5, BUG-8): the home page draws the same
// shell as every page, project-bound sidebar items are disabled with a reason instead of dead links, the AI pill lists all three readers
// and the hosts whose keys this tab holds, and a remembered project that is gone is dropped without a 404. Every value is synthetic.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { NAV } from "./copy";
import { LAST_PROJECT_KEY } from "./Entry";
import { forgetAllKeys, holdChoice, holdHostKey, holdRoles } from "./keyStore";

const NF = { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
const PROVIDERS = {
  hosts: [
    { id: "navigator", label: "UF NaviGator (default)", host: "nav.example.test", base_url: "https://nav.example.test/v1", adapter: "openai_chat" },
    { id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", adapter: "anthropic_messages" },
  ],
  local_mode: false,
  default: { kind: "navigator", host: "nav.example.test", model: "m-uf", server_key: true },
  roles: { second: "m-s", tiebreak: "m-t" },
  scores: [],
};
const summary = (id: string) => ({ id, title: `Synthetic ${id}`, created_at: "2000-01-01T00:00:00Z", label: "synthetic", has_bill: false, latest_rules_version: null, published_run_id: null, run_count: 0 });
function fake(list: unknown[] = [], hang = false): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      if (hang && req.template === "/api/projects") return new Promise(() => undefined);
      if (req.method === "GET" && req.template === "/api/projects") return { status: 200, body: list };
      if (req.method === "GET" && req.template === "/api/layers") return { status: 200, body: [] };
      if (req.method === "GET" && req.template === "/api/jobs") return { status: 200, body: [] };
      if (req.method === "GET" && req.template === "/api/llm/providers") return { status: 200, body: PROVIDERS };
      return NF;
    },
  };
}
function mount(t: Transport, at: string) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}
const reset = () => {
  forgetAllKeys();
  holdChoice(null);
  holdRoles({ second: null, tiebreak: null });
  localStorage.clear();
};
beforeEach(reset);
afterEach(reset);

const CLAUDE = { id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", model: "m-claude" };
const UF = { label: "UF NaviGator (default)", base_url: "https://nav.example.test/v1", model: "m-uf" };
const pill = () => screen.getAllByRole("link").find((a) => a.classList.contains("wb-ai")) as HTMLElement;

describe("BUG-2 and BUG-8: /workbench with no project", () => {
  it("draws the shell while the list loads, so the loading text sits inside it", async () => {
    mount(fake([], true), "/workbench");
    const nav = await screen.findByRole("navigation", { name: /Project sections/ });
    expect(nav).toBeTruthy();
    expect(screen.getByRole("group", { name: "Theme" })).toBeTruthy();
    expect(pill()).toBeTruthy();
    expect(screen.getByText(/Loading from the API/)).toBeTruthy();
  });
  it("keeps the shell once loaded and Create project still works there", async () => {
    mount(fake([]), "/workbench");
    expect(await screen.findByRole("button", { name: "Create project" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: /Project sections/ })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Theme" })).toBeTruthy();
  });
  it("disables project-bound items with a reason and links no dead route; Settings stays a link", async () => {
    mount(fake([]), "/workbench");
    const nav = await screen.findByRole("navigation", { name: /Project sections/ });
    for (const n of [NAV.draft, NAV.review, NAV.check, NAV.data, NAV.parcel]) {
      const item = within(nav).getByText(n).closest("[aria-disabled]") as HTMLElement;
      expect(item.getAttribute("aria-disabled")).toBe("true");
      expect(item.getAttribute("href")).toBeNull();
      expect(item.textContent).toMatch(/Open a bill first/);
    }
    const hrefs = within(nav).queryAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("/workbench/settings");
    expect(hrefs.filter((h) => /^\/workbench\/(draft|review|check|data|parcels)/.test(h ?? ""))).toEqual([]);
  });
});

describe("BUG-5: a remembered project that is gone", () => {
  it("Settings drops an id that is not in GET /projects and never asks for it", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "stale-1");
    const t = fake([]);
    mount(t, "/workbench/settings");
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(localStorage.getItem(LAST_PROJECT_KEY)).toBeNull());
    expect(t.calls.filter((c) => c.path.startsWith("/api/projects/"))).toEqual([]);
  });
  it("Settings drops an id the API answers 404 for", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "ghost");
    mount(fake([summary("ghost")]), "/workbench/settings");
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(localStorage.getItem(LAST_PROJECT_KEY)).toBeNull());
  });
  it("the home list drops an id that is not in the list", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "stale-2");
    mount(fake([summary("p1")]), "/workbench");
    await screen.findByRole("listitem", { name: "Synthetic p1" });
    await waitFor(() => expect(localStorage.getItem(LAST_PROJECT_KEY)).toBeNull());
  });
});

describe("BUG-1: the AI pill lists readers and held keys (from readerLines)", () => {
  const text = () => pill().textContent ?? "";
  const ready = async () => {
    mount(fake([]), "/workbench");
    await screen.findByRole("navigation", { name: /Project sections/ });
    await waitFor(() => expect(screen.getAllByRole("link").some((a) => a.classList.contains("wb-ai"))).toBe(true));
  };
  it("counts only readers that would run, and names the host whose key is held", async () => {
    await ready();
    act(() => {
      holdChoice(null);
      holdRoles({ second: null, tiebreak: { label: "Anthropic Claude", base_url: CLAUDE.base_url, model: "m2" } });
      holdHostKey("claude.example.test", "k-claude-1234");
    });
    await waitFor(() => expect(text()).toMatch(/AI: 3 readers/));
    expect(text()).toMatch(/UF NaviGator, Anthropic Claude; keys held in this tab/);
    expect(text()).not.toMatch(/no key/);
  });
  it("P1 BUG-1: one running reader lacks a key: the pill names that reader's host, not 'keys held'", async () => {
    await ready();
    act(() => {
      holdChoice(null);
      holdRoles({ second: { label: "Anthropic Claude", base_url: CLAUDE.base_url, model: "m2" }, tiebreak: { label: "Other", base_url: "https://other.example.test/v1", model: "m3" } });
      holdHostKey("other.example.test", "k-other-1234");
    });
    await waitFor(() => expect(text()).toMatch(/AI: 3 readers/));
    expect(text()).not.toMatch(/keys held/);
    expect(text()).toMatch(/Needs your Anthropic Claude key/);
  });
  it("reader 1 None and reader 2 set: AI is off, not 2 readers", async () => {
    await ready();
    act(() => {
      holdChoice({ id: "none" });
      holdRoles({ second: UF, tiebreak: null });
    });
    await waitFor(() => expect(text()).toMatch(/AI: off/));
    expect(text()).not.toMatch(/readers/);
  });
  it("reader 1 on Claude with reader 2 default: reader 3 cannot run (readers.ts), so one reader, not 3", async () => {
    await ready();
    act(() => {
      holdChoice(CLAUDE);
      holdRoles({ second: null, tiebreak: { label: "Anthropic Claude", base_url: CLAUDE.base_url, model: "m3" } });
      holdHostKey("claude.example.test", "k-claude-1234");
    });
    await waitFor(() => expect(text()).toMatch(/AI: Anthropic Claude/));
    expect(text()).not.toMatch(/readers/);
    expect(text()).not.toMatch(/UF NaviGator/);
  });
  it("does not claim keys for a host no reader uses", async () => {
    await ready();
    act(() => {
      holdChoice(null);
      holdRoles({ second: "none", tiebreak: null });
      holdHostKey("claude.example.test", "k-claude-1234");
    });
    await waitFor(() => expect(text()).toMatch(/AI: server default/));
    expect(text()).not.toMatch(/Anthropic/);
  });
  it("Forget all keys drops back to the server default", async () => {
    await ready();
    act(() => {
      holdChoice(CLAUDE);
      holdRoles({ second: UF, tiebreak: UF });
      holdHostKey("claude.example.test", "k-claude-1234");
    });
    act(() => forgetAllKeys());
    await waitFor(() => expect(text()).toMatch(/AI: server default/));
    expect(text()).not.toMatch(/readers/);
  });
});

describe("round 2: Bill and Draft rules, Settings load order", () => {
  it("on /draft#bill exactly one sidebar item is the current page", async () => {
    const P = "/api/projects/{project_id}";
    const project = { id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
    const base = fake([summary("p1")]);
    const t: Transport = { ...base, async send(req) {
      if (req.template === P) return { status: 200, body: project };
      if (req.template === `${P}/rules` || req.template === `${P}/runs`) return { status: 200, body: [] };
      return base.send(req);
    } };
    mount(t, "/workbench/projects/p1/draft#bill");
    await screen.findByRole("heading", { level: 1 });
    const nav = screen.getByRole("navigation", { name: /Project sections/ });
    await waitFor(() => expect(within(nav).getByRole("link", { name: new RegExp(`^${NAV.bill}`) }).getAttribute("aria-current")).toBe("page"));
    expect(nav.querySelectorAll('[aria-current="page"]')).toHaveLength(1);
  });
  it("Settings asks for providers at the same time as the project list, not after it", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "p1");
    const order: string[] = [];
    const base = fake([summary("p1")]);
    const t: Transport = { ...base, async send(req) {
      order.push(req.template);
      return base.send(req);
    } };
    mount(t, "/workbench/settings");
    await screen.findByRole("heading", { level: 1 });
    expect(order.indexOf("/api/llm/providers")).toBeLessThan(order.indexOf("/api/projects/{project_id}") === -1 ? 99 : order.indexOf("/api/projects/{project_id}"));
    expect(order.slice(0, 3)).toContain("/api/llm/providers");
  });
  it("P1 S4: Settings reuses the Shell's one GET /llm/providers", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "p1");
    const order: string[] = [];
    const base = fake([summary("p1")]);
    const t: Transport = { ...base, async send(req) { order.push(req.template); return base.send(req); } };
    mount(t, "/workbench/settings");
    await screen.findByRole("heading", { level: 1 });
    await new Promise((r) => setTimeout(r, 50));
    expect(order.filter((x) => x === "/api/llm/providers")).toHaveLength(1);
  });
});
