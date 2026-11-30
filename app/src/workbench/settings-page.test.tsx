// Behaviour tests for the W8 Settings page (/workbench/settings, A1-2) over a fake transport: the picker rows from GET /llm/providers,
// a typed key moving into keyStore (the input cleared, only the last four characters on the page), Forget key now, None, the server
// default, local mode off and the compile request that carries the held key. Session V28b made them (WP1); every key is a fake canary.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { compileAuth, forgetKey, holdChoice, keyState } from "./keyStore";

const CANARY = `v28b-canary-${crypto.randomUUID()}`; // a fresh fake key per run, never a real one
const PROVIDERS = {
  hosts: [
    { id: "navigator", label: "UF NaviGator (default)", host: "nav.example.test", base_url: "https://nav.example.test/v1", adapter: "openai_chat" },
    { id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", adapter: "anthropic_messages" },
    { id: "openai", label: "OpenAI", host: "oa.example.test", base_url: "https://oa.example.test/v1", adapter: "openai_chat" },
  ],
  local_mode: false,
  default: { kind: "navigator", host: "nav.example.test", model: "synthetic-model", server_key: true },
  scores: [{ host: "nav.example.test", model: "synthetic-model", precision: 0.5, recall: 0.25, matched: 1, gold: 4, inputs: 1 }],
};

function fake(providers: unknown = PROVIDERS): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      if (req.method === "GET" && req.template === "/api/llm/providers") return { status: 200, body: providers };
      if (req.method === "GET" && req.template === "/api/llm/models") return { status: 200, body: { host: req.query?.host, models: [{ id: "synthetic-model", score: null }, { id: "other-model", score: null }] } };
      return { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
    },
  };
}
function mount(t: Transport, path = "/workbench/settings") {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>{workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}</Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}
const keyBox = () => screen.getByLabelText(/^Your .* key$/) as HTMLInputElement;

describe("W8 Settings: AI provider", () => {
  beforeEach(() => {
    forgetKey();
    holdChoice(null);
    localStorage.clear();
  });
  afterEach(() => {
    forgetKey();
    holdChoice(null);
  });

  it("lists the allowlisted hosts in frame order with the measured score on the default only", async () => {
    mount(fake());
    expect(await screen.findByRole("heading", { level: 1, name: "AI provider" })).toBeTruthy();
    const radios = screen.getAllByRole("radio") as HTMLInputElement[];
    expect(radios.map((r) => r.closest("label")?.querySelector(".wbs-name")?.textContent)).toEqual([
      "UF NaviGator (default)", "Anthropic Claude", "OpenAI-compatible host", "Local model on this computer", "None",
    ]);
    expect(radios[0].checked).toBe(true);
    expect(screen.getByText("nav.example.test · synthetic-model")).toBeTruthy();
    expect(screen.getByText("Compiler score: precision 0.50, recall 0.25 (n = 4)")).toBeTruthy();
    expect(screen.getAllByText("Compiler score: not measured for this model")).toHaveLength(1);
    // local mode is off: the local row says so and cannot be picked
    expect(radios[3].disabled).toBe(true);
    expect(screen.getByText(/needs local mode/)).toBeTruthy();
    expect(screen.getByText("Sent only to nav.example.test through the local Bill2Parcel API, for drafting rules.")).toBeTruthy();
  });

  it("moves a typed key into page memory, clears the input and shows only its last four characters", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getAllByRole("radio")[1]);
    expect(keyBox().type).toBe("password");
    expect(keyBox().autocomplete).toBe("off");
    fireEvent.change(keyBox(), { target: { value: CANARY } });
    fireEvent.change(screen.getByLabelText("Model id"), { target: { value: "claude-test-model" } });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(keyBox().value).toBe("");
    expect(keyState()).toMatchObject({ hasKey: true, tail: CANARY.slice(-4) });
    expect(compileAuth()).toEqual({ provider: { base_url: "https://claude.example.test/v1", model: "claude-test-model" }, key: CANARY });
    expect(document.body.innerHTML).not.toContain(CANARY);
    expect(screen.getByText(`Key ending …${CANARY.slice(-4)}, held in this tab's memory.`)).toBeTruthy();
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain(CANARY);
    // the sidebar pill names the provider and says the key is in this tab
    expect(screen.getByRole("link", { name: /AI: Anthropic Claude\s*key in this tab only/ })).toBeTruthy();
  });

  it("refuses Claude without a key or a model and holds nothing", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getAllByRole("radio")[1]);
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(screen.getByRole("alert").textContent).toBe("Enter the model id first.");
    fireEvent.change(screen.getByLabelText("Model id"), { target: { value: "m" } });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(screen.getByRole("alert").textContent).toBe("Enter your key first.");
    expect(keyState()).toEqual({ choice: null, hasKey: false, tail: null, roleTails: { second: null, tiebreak: null } });
  });

  it("Forget key now drops the key at once", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getAllByRole("radio")[1]);
    fireEvent.change(keyBox(), { target: { value: CANARY } });
    fireEvent.change(screen.getByLabelText("Model id"), { target: { value: "m" } });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    act(() => fireEvent.click(screen.getByRole("button", { name: "Forget key now" })));
    expect(keyState().hasKey).toBe(false);
    expect(compileAuth()).toEqual({ provider: { base_url: "https://claude.example.test/v1", model: "m" } });
    expect(screen.getByText("The key is forgotten.").getAttribute("role")).toBe("status");
  });

  it("the default row with no key of the user's keeps the server's own settings", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(keyState().choice).toBeNull();
    expect(compileAuth()).toEqual({});
  });

  // Team lead 2026-11-29: reader 1 picks from the host's live model list; another model on the server's NaviGator needs no key.
  it("reader 1 picks another NaviGator model from the live list and holds it with no key of the user's", async () => {
    const t = fake();
    mount(t);
    await screen.findByRole("heading", { level: 1 });
    const pick = await screen.findByRole("combobox", { name: "Model id" });
    expect(t.calls.some((c) => c.template === "/api/llm/models" && c.query?.host === "navigator" && c.key === undefined)).toBe(true);
    fireEvent.change(pick, { target: { value: "other-model" } });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(keyState().choice).toEqual({ id: "navigator", label: "UF NaviGator (default)", host: "nav.example.test", base_url: "https://nav.example.test/v1", model: "other-model" });
    expect(compileAuth()).toEqual({ provider: { base_url: "https://nav.example.test/v1", model: "other-model" } });
  });

  it("coming from Draft rules, the page says so and links back to that draft only", async () => {
    mount(fake(), "/workbench/settings?back=%2Fworkbench%2Fprojects%2Fp1%2Fdraft");
    await screen.findByRole("heading", { level: 1 });
    expect(screen.getByRole("note").textContent).toMatch(/You came from Draft rules/);
    expect(screen.getByRole("link", { name: "Back to Draft rules with these readers" })).toHaveAttribute("href", "/workbench/projects/p1/draft");
  });

  it("an outside back address is ignored", async () => {
    mount(fake(), "/workbench/settings?back=https%3A%2F%2Fevil.example%2F");
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("link", { name: /Back to Draft rules/ })).toBeNull();
  });

  it("None turns drafting off and forgets any key", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getAllByRole("radio")[4]);
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(compileAuth()).toBeNull();
    expect(screen.getByText("Nothing is sent: with None no model is called.")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("link", { name: /AI: off/ })).toBeTruthy());
  });

  it("an OpenAI-compatible choice sends that host's base url", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getAllByRole("radio")[2]);
    fireEvent.change(keyBox(), { target: { value: CANARY } });
    fireEvent.change(screen.getByLabelText("Model id"), { target: { value: "oa-model" } });
    act(() => fireEvent.click(screen.getByRole("button", { name: "Use this provider" })));
    expect(compileAuth()).toEqual({ provider: { base_url: "https://oa.example.test/v1", model: "oa-model" }, key: CANARY });
  });
});
