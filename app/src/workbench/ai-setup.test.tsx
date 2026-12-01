// Tests for live Settings' AI setup (team lead 2026-11-29): step 1 connects each host with one key checked at once against its model
// list (only an accepted key is held), step 2 picks a connected host and one of its live models for each of the three readers, and the
// next compile carries each reader's own host key. Rewritten from the step 6 AI roles tests; every key here is a fake canary.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Providers, Transport, WbRequest } from "../api/workbench";
import { AiSetup, ReadersSummary } from "./AiSetup";
import { ApiProvider } from "./client";
import { compileAuth, forgetAllKeys, holdChoice, holdPending, holdRoles, keyState, removeLocal, setCheck, unreadyReason } from "./keyStore";

const GOOD = `canary-good-${crypto.randomUUID()}`;
const BAD = `canary-bad-${crypto.randomUUID()}`;
const providers = {
  hosts: [
    { id: "navigator", label: "UF NaviGator (default)", host: "api.ai.it.ufl.edu", base_url: "https://api.ai.it.ufl.edu/v1", adapter: "openai_chat" },
    { id: "anthropic", label: "Anthropic Claude", host: "api.anthropic.com", base_url: "https://api.anthropic.com/v1", adapter: "anthropic_messages" },
  ],
  local_mode: false,
  default: { kind: "navigator", host: "api.ai.it.ufl.edu", model: "gemma-4-31b-it", server_key: true },
  scores: [],
  roles: { second: "gpt-oss-120b", tiebreak: "llama-3.3-70b-instruct" },
} as unknown as Providers;

const NAV_MODELS = [
  { id: "gpt-oss-120b", score: { host: "api.ai.it.ufl.edu", model: "gpt-oss-120b", bills: ["SB 1730"], model_rules: 32, exact: 30, wrong: 4, measured_on: "2026-11-24", note: "both bills were seen while the format was built, not held-out accuracy" }, measured: true },
  { id: "gemma-4-31b-it", score: null, measured: false },
  { id: "llama-3.3-70b-instruct", score: null, measured: false },
];
const CLAUDE_MODELS = [{ id: "claude-test-a", score: null }, { id: "claude-test-b", score: null }];

function fake(): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      if (req.template === "/api/llm/models" && req.query?.host === "navigator") return { status: 200, body: { host: "api.ai.it.ufl.edu", models: NAV_MODELS } };
      if (req.template === "/api/llm/models" && req.query?.host === "anthropic") {
        return req.key === GOOD
          ? { status: 200, body: { host: "api.anthropic.com", models: CLAUDE_MODELS } }
          : { status: 502, body: { code: "model_list", reason: "Provider at api.anthropic.com returned HTTP 401.", items: [] } };
      }
      if (req.template === "/api/llm/models" && req.query?.base_url === "http://127.0.0.1:11434/v1") return { status: 200, body: { host: "127.0.0.1", models: [{ id: "llama3.2:3b", score: null }] } };
      if (req.template === "/api/llm/models" && req.query?.base_url) return { status: 502, body: { code: "model_list", reason: "Provider at 127.0.0.1 refused the connection.", items: [] } };
      return { status: 404, body: { code: "not_found", reason: "no", items: [] } };
    },
  };
}
const mount = (t: Transport) => render(<ApiProvider transport={t}><AiSetup providers={providers} /></ApiProvider>);
const card = (name: RegExp) => screen.getByRole("listitem", { name });
const reader = (name: string) => screen.getByRole("group", { name });

afterEach(() => {
  for (const n of [1, 2, 3] as const) holdPending(n, null);
  holdRoles({ second: null, tiebreak: null });
  holdChoice(null);
  forgetAllKeys();
  setCheck("api.ai.it.ufl.edu", null);
  setCheck("api.anthropic.com", null);
  setCheck("api.groq.com", null);
  removeLocal("http://127.0.0.1:11434/v1");
  removeLocal("http://127.0.0.1:1234/v1");
});

describe("AI setup on Settings", () => {
  it("checks the server's NaviGator access on open with no key of the user's, and sends nothing extra by default", async () => {
    const t = fake();
    mount(t);
    await waitFor(() => expect(card(/^UF NaviGator: Connected · 3 models$/)).toBeTruthy());
    expect(t.calls.filter((c) => c.template === "/api/llm/models").map((c) => [c.query?.host, c.key])).toEqual([["navigator", undefined]]);
    expect(card(/^Anthropic Claude: Not connected$/)).toBeTruthy();
    expect(within(reader("Reader 2")).getByLabelText("Model")).toHaveValue("gpt-oss-120b");
    expect(compileAuth()).toEqual({});
  });

  it("a refused key shows why in plain words and is never held", async () => {
    mount(fake());
    const c = card(/^Anthropic Claude/);
    fireEvent.change(within(c).getByLabelText("Your Anthropic Claude API key"), { target: { value: BAD } });
    fireEvent.click(within(c).getByRole("button", { name: "Check key" }));
    expect(await within(c).findByRole("alert")).toHaveTextContent("Anthropic Claude did not accept this key (HTTP 401). Check that you copied the whole key and that it is active.");
    expect(keyState().hosts).toEqual({});
    expect(within(c).getByLabelText("Your Anthropic Claude API key")).toHaveValue("");
    expect(document.body.innerHTML).not.toContain(BAD);
  });

  it("an accepted key is held (last four only), lists the host's models, and the host becomes pickable for every reader", async () => {
    const t = fake();
    mount(t);
    const c = card(/^Anthropic Claude/);
    fireEvent.change(within(c).getByLabelText("Your Anthropic Claude API key"), { target: { value: GOOD } });
    fireEvent.click(within(c).getByRole("button", { name: "Check key" }));
    await waitFor(() => expect(card(/^Anthropic Claude: Connected · 2 models$/)).toBeTruthy());
    expect(keyState().hosts).toEqual({ "api.anthropic.com": GOOD.slice(-4) });
    expect(within(c).getByText(`Your key ending …${GOOD.slice(-4)}, held in this tab only.`)).toBeTruthy();
    expect(document.body.innerHTML).not.toContain(GOOD);
    // Reader 1 on Claude (no measured model there): no silent pick, badge Not ready, then the user picks and the compile carries the key.
    fireEvent.change(within(reader("Reader 1")).getByLabelText("AI host"), { target: { value: "anthropic" } });
    expect(within(reader("Reader 1")).getByLabelText("Model")).toHaveValue("");
    expect(screen.getAllByText("Not ready").length).toBeGreaterThan(0);
    expect(unreadyReason()).toBe("Reader 1 has no model picked.");
    fireEvent.change(within(reader("Reader 1")).getByLabelText("Model"), { target: { value: "claude-test-a" } });
    expect(unreadyReason()).toBeNull();
    expect(within(reader("Reader 1")).getByLabelText("Model")).toHaveValue("claude-test-a");
    fireEvent.change(within(reader("Reader 1")).getByLabelText("Model"), { target: { value: "claude-test-b" } });
    expect(compileAuth()).toEqual({ provider: { base_url: "https://api.anthropic.com/v1", model: "claude-test-b" }, key: GOOD });
  });

  it("non-chat ids never show, unmeasured models say so, and the measured line defines exact and wrong and carries the API note", async () => {
    const t = fake();
    const send = t.send.bind(t);
    t.send = async (req) => {
      const r = await send(req);
      if (req.template === "/api/llm/models" && req.query?.host === "navigator") {
        return { status: 200, body: { host: "api.ai.it.ufl.edu", models: [...NAV_MODELS, { id: "flux.1-dev", score: null }, { id: "whisper-large-v3", score: null }, { id: "sfr-embedding-mistral", score: null }] } };
      }
      return r;
    };
    mount(t);
    await waitFor(() => expect(card(/^UF NaviGator: Connected/)).toBeTruthy());
    const model = within(reader("Reader 2")).getByLabelText("Model");
    const names = within(model).getAllByRole("option").map((o) => o.textContent);
    expect(names.some((n) => /flux|whisper|embedding/.test(n ?? ""))).toBe(false);
    expect(names).toContain("gemma-4-31b-it (not measured)");
    expect(names.some((n) => n?.startsWith("gpt-oss-120b (measured: 30 of 32 exact, 4 wrong)"))).toBe(true);
    expect(screen.getAllByText(/both bills were seen while the format was built, not held-out accuracy/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/exact = /).length).toBeGreaterThan(0);
  });

  it("a host with a measured model preselects it and says why; one without waits for the user", async () => {
    mount(fake());
    await waitFor(() => expect(card(/^UF NaviGator: Connected/)).toBeTruthy());
    fireEvent.change(within(reader("Reader 1")).getByLabelText("AI host"), { target: { value: "navigator" } });
    expect(within(reader("Reader 1")).getByLabelText("Model")).toHaveValue("gpt-oss-120b");
    expect(screen.getByText(/first measured model/)).toBeTruthy();
  });

  it("a host that is not connected cannot be picked for a reader", () => {
    mount(fake());
    const opt = within(within(reader("Reader 3 (tie-breaker)")).getByLabelText("AI host")).getByRole("option", { name: /Anthropic Claude \(connect it in step 1\)/ }) as HTMLOptionElement;
    expect(opt.disabled).toBe(true);
  });

  it("each reader carries its own host's key: reader 3 on Claude, reader 2 on another NaviGator model", async () => {
    mount(fake());
    await waitFor(() => expect(card(/^UF NaviGator: Connected/)).toBeTruthy());
    const c = card(/^Anthropic Claude/);
    fireEvent.change(within(c).getByLabelText("Your Anthropic Claude API key"), { target: { value: GOOD } });
    fireEvent.click(within(c).getByRole("button", { name: "Check key" }));
    await waitFor(() => expect(card(/^Anthropic Claude: Connected/)).toBeTruthy());
    fireEvent.change(within(reader("Reader 2")).getByLabelText("Model"), { target: { value: "llama-3.3-70b-instruct" } });
    fireEvent.change(within(reader("Reader 3 (tie-breaker)")).getByLabelText("AI host"), { target: { value: "anthropic" } });
    fireEvent.change(within(reader("Reader 3 (tie-breaker)")).getByLabelText("Model"), { target: { value: "claude-test-a" } });
    expect(compileAuth()).toEqual({
      roles: { second: { base_url: "https://api.ai.it.ufl.edu/v1", model: "llama-3.3-70b-instruct" }, tiebreak: { base_url: "https://api.anthropic.com/v1", model: "claude-test-a" } },
      roleKeys: { tiebreak: GOOD },
    });
  });

  it("Forget key drops the key and the host goes back to not connected", async () => {
    mount(fake());
    const c = card(/^Anthropic Claude/);
    fireEvent.change(within(c).getByLabelText("Your Anthropic Claude API key"), { target: { value: GOOD } });
    fireEvent.click(within(c).getByRole("button", { name: "Check key" }));
    await waitFor(() => expect(card(/^Anthropic Claude: Connected/)).toBeTruthy());
    fireEvent.click(within(card(/^Anthropic Claude/)).getByRole("button", { name: "Forget key" }));
    expect(keyState().hosts).toEqual({});
    expect(card(/^Anthropic Claude: Not connected$/)).toBeTruthy();
  });

  it("None for reader 2 sends one_reader; None for the tie-breaker sends no_tiebreak", () => {
    mount(fake());
    fireEvent.change(within(reader("Reader 3 (tie-breaker)")).getByLabelText("AI host"), { target: { value: "none" } });
    expect(compileAuth()).toEqual({ roles: { no_tiebreak: true } });
    fireEvent.change(within(reader("Reader 2")).getByLabelText("AI host"), { target: { value: "none" } });
    expect(compileAuth()).toEqual({ roles: { one_reader: true } });
  });

  it("the summary lists the three readers as the next draft uses them", () => {
    render(<ApiProvider transport={fake()}><ReadersSummary providers={providers} /></ApiProvider>);
    const items = within(screen.getByRole("list", { name: "The three AI readers of the next draft" })).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toMatch(/Reader 1.*UF NaviGator · gemma-4-31b-it \(server default\)/);
    expect(items[1]).toMatch(/Reader 2.*gpt-oss-120b/);
    expect(items[2]).toMatch(/Reader 3 \(tie-breaker\).*llama-3.3-70b-instruct/);
  });

  // Team lead 2026-11-29: any local model server (Ollama, LM Studio, llama.cpp, ...) in local mode.
  it("without local mode the local card says how to turn it on", () => {
    mount(fake());
    expect(screen.getByRole("listitem", { name: "Local models: local mode is off" }).textContent).toMatch(/B2P_LOCAL_MODE=1/);
  });

  it("in local mode a local server is checked by base url, added, and can be any reader with no key", async () => {
    const t = fake();
    render(<ApiProvider transport={t}><AiSetup providers={{ ...providers, local_mode: true }} /></ApiProvider>);
    const add = screen.getByRole("listitem", { name: "Add a local model" });
    expect(within(add).getByLabelText("Base url")).toHaveValue("http://127.0.0.1:11434/v1");
    fireEvent.click(within(add).getByRole("button", { name: "Check and add" }));
    await waitFor(() => expect(screen.getByRole("listitem", { name: "Ollama: Connected · 1 models" })).toBeTruthy());
    expect(t.calls.some((c) => c.query?.base_url === "http://127.0.0.1:11434/v1" && c.key === undefined)).toBe(true);
    fireEvent.change(within(reader("Reader 3 (tie-breaker)")).getByLabelText("AI host"), { target: { value: "local:http://127.0.0.1:11434/v1" } });
    fireEvent.change(within(reader("Reader 3 (tie-breaker)")).getByLabelText("Model"), { target: { value: "llama3.2:3b" } });
    expect(compileAuth()).toEqual({ roles: { tiebreak: { base_url: "http://127.0.0.1:11434/v1", model: "llama3.2:3b" } } });
  });

  it("a local server that is not running is not added and the message asks if it runs", async () => {
    render(<ApiProvider transport={fake()}><AiSetup providers={{ ...providers, local_mode: true }} /></ApiProvider>);
    const add = screen.getByRole("listitem", { name: "Add a local model" });
    fireEvent.click(within(add).getByRole("button", { name: "LM Studio" }));
    fireEvent.click(within(add).getByRole("button", { name: "Check and add" }));
    expect(await within(add).findByRole("alert")).toHaveTextContent("Is LM Studio running on this computer?");
    expect(keyState().locals).toEqual([]);
  });

  it("a base url that is not on this computer is refused before any request", () => {
    const t = fake();
    render(<ApiProvider transport={t}><AiSetup providers={{ ...providers, local_mode: true }} /></ApiProvider>);
    const add = screen.getByRole("listitem", { name: "Add a local model" });
    fireEvent.change(within(add).getByLabelText("Base url"), { target: { value: "https://api.example.com/v1" } });
    fireEvent.click(within(add).getByRole("button", { name: "Check and add" }));
    expect(within(add).getByRole("alert")).toHaveTextContent(/starts with http:\/\/127.0.0.1 or http:\/\/localhost/);
    expect(t.calls.some((c) => c.query?.base_url)).toBe(false);
  });

  // Team lead 2026-11-29: more allowlisted hosts (Groq, OpenRouter, ...) fold under "More AI hosts" and work like the others.
  it("extra allowlisted hosts sit under More AI hosts, keep their documented base url, and can be any reader once connected", async () => {
    const groq = { id: "groq", label: "Groq", host: "api.groq.com", base_url: "https://api.groq.com/openai/v1", adapter: "openai_chat" };
    const t = fake();
    const send = t.send.bind(t);
    t.send = async (req) => (req.query?.host === "groq" && req.key === GOOD ? { status: 200, body: { host: "api.groq.com", models: [{ id: "groq-test-model", score: null }] } } : send(req));
    render(<ApiProvider transport={t}><AiSetup providers={{ ...providers, hosts: [...providers.hosts, groq] } as unknown as Providers} /></ApiProvider>);
    const fold = screen.getByText(/^More AI hosts \(1\): Groq$/).closest("details") as HTMLDetailsElement;
    expect(fold.open).toBe(false);
    const c = within(fold).getByRole("listitem", { name: /^Groq/ });
    fireEvent.change(within(c).getByLabelText("Your Groq API key"), { target: { value: GOOD } });
    fireEvent.click(within(c).getByRole("button", { name: "Check key" }));
    await waitFor(() => expect(screen.getByRole("listitem", { name: "Groq: Connected · 1 models" })).toBeTruthy());
    fireEvent.change(within(reader("Reader 2")).getByLabelText("AI host"), { target: { value: "groq" } });
    fireEvent.change(within(reader("Reader 2")).getByLabelText("Model"), { target: { value: "groq-test-model" } });
    expect(compileAuth()).toEqual({ roles: { second: { base_url: "https://api.groq.com/openai/v1", model: "groq-test-model" } }, roleKeys: { second: GOOD } });
  });
});
