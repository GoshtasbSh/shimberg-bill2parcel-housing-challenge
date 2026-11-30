// Behaviour tests for the W8 Settings page (/workbench/settings, A1-2) over a fake transport: the page frame (heading, "Where your key
// goes"), a checked key moving into keyStore (the input cleared, only the last four characters on the page), the sidebar pill, None
// and the Draft rules back link. Session V28b made them (WP1); team lead 2026-11-29 redesign (one checked key per host, three readers).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { compileAuth, forgetAllKeys, holdChoice, holdRoles, keyState, setCheck } from "./keyStore";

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
      if (req.method === "GET" && req.template === "/api/llm/models") {
        if (req.query?.host !== "navigator" && req.key !== CANARY) return { status: 502, body: { code: "model_list", reason: "Provider returned HTTP 401.", items: [] } };
        return { status: 200, body: { host: req.query?.host, models: [{ id: "synthetic-model", score: null }, { id: "other-model", score: null }] } };
      }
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

describe("W8 Settings: AI provider", () => {
  const reset = () => {
    forgetAllKeys();
    holdChoice(null);
    holdRoles({ second: null, tiebreak: null });
    for (const h of ["nav.example.test", "claude.example.test", "oa.example.test"]) setCheck(h, null);
    localStorage.clear();
  };
  beforeEach(reset);
  afterEach(reset);

  it("shows the heading, the two steps, one card per allowed host and where the key goes", async () => {
    mount(fake());
    expect(await screen.findByRole("heading", { level: 1, name: "AI provider" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Connect your AI hosts/ })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Choose a model for each reader/ })).toBeTruthy();
    expect(screen.getAllByRole("listitem", { name: /: (Not connected|Connected|Checking)/ }).map((li) => li.querySelector("strong")?.textContent)).toEqual(["UF NaviGator", "Anthropic Claude", "OpenAI"]);
    await waitFor(() => expect(screen.getByRole("listitem", { name: "UF NaviGator: Connected · 2 models" })).toBeTruthy());
    expect(screen.getByText("Sent only to nav.example.test through the local Bill2Parcel API, for drafting rules.")).toBeTruthy();
  });

  it("a checked key moves into page memory, the input clears, only its last four show, and reader 1 on that host carries it", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    const box = screen.getByLabelText("Your Anthropic Claude API key") as HTMLInputElement;
    expect(box.type).toBe("password");
    expect(box.autocomplete).toBe("off");
    fireEvent.change(box, { target: { value: CANARY } });
    act(() => fireEvent.click(within(screen.getByRole("listitem", { name: /^Anthropic Claude/ })).getByRole("button", { name: "Check key" })));
    await waitFor(() => expect(screen.getByRole("listitem", { name: "Anthropic Claude: Connected · 2 models" })).toBeTruthy());
    expect(box.value).toBe("");
    expect(document.body.innerHTML).not.toContain(CANARY);
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain(CANARY);
    fireEvent.change(within(screen.getByRole("group", { name: "Reader 1" })).getByLabelText("AI host"), { target: { value: "anthropic" } });
    fireEvent.change(within(screen.getByRole("group", { name: "Reader 1" })).getByLabelText("Model"), { target: { value: "synthetic-model" } });
    expect(compileAuth()).toEqual({ provider: { base_url: "https://claude.example.test/v1", model: "synthetic-model" }, key: CANARY });
    expect(keyState()).toMatchObject({ hasKey: true, tail: CANARY.slice(-4) });
    expect(screen.getByText(/Each key is sent only to its own host \(claude.example.test\)/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /AI: Anthropic Claude\s*key in this tab only/ })).toBeTruthy();
  });

  it("None for reader 1 turns drafting off", async () => {
    mount(fake());
    await screen.findByRole("heading", { level: 1 });
    fireEvent.change(within(screen.getByRole("group", { name: "Reader 1" })).getByLabelText("AI host"), { target: { value: "none" } });
    expect(compileAuth()).toBeNull();
    await waitFor(() => expect(screen.getByRole("link", { name: /AI: off/ })).toBeTruthy());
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
});
