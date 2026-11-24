// Tests for the AI roles on Settings (step 6 of the extraction proof plan, 2026-11-24): the second reader and tie-breaker show the
// server's default, list a host's live models (measured ones with their score), and the choice is held in page memory and sent with
// the next compile. Written first by the lead.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Providers, Transport, WbRequest } from "../api/workbench";
import { AiRoles } from "./AiRoles";
import { ApiProvider } from "./client";
import { compileAuth, forgetKey, holdChoice, holdRoles } from "./keyStore";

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

const models = {
  host: "api.ai.it.ufl.edu",
  models: [
    { id: "gpt-oss-120b", score: { host: "api.ai.it.ufl.edu", model: "gpt-oss-120b", bills: ["SB 1730", "HB 1389"], model_rules: 32, exact: 30, wrong: 4, measured_on: "2026-11-24" } },
    { id: "llama-3.3-70b-instruct", score: null },
  ],
};

function fake(): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      if (req.template === "/api/llm/models") return { status: 200, body: models };
      return { status: 404, body: { code: "not_found", reason: "no", items: [] } };
    },
  };
}

afterEach(() => {
  holdRoles({ second: null, tiebreak: null });
  holdChoice(null);
  forgetKey();
});

describe("AI roles", () => {
  it("shows the server's default roles and sends nothing extra by default", () => {
    render(<ApiProvider transport={fake()}><AiRoles providers={providers} /></ApiProvider>);
    const box = screen.getByRole("region", { name: "AI roles" });
    expect(box.textContent).toMatch(/gpt-oss-120b/);
    expect(box.textContent).toMatch(/llama-3.3-70b-instruct/);
    expect(compileAuth()).toEqual({});
  });

  it("lists a host's live models with the measured score and holds the pick", async () => {
    const t = fake();
    render(<ApiProvider transport={t}><AiRoles providers={providers} /></ApiProvider>);
    const second = screen.getByRole("group", { name: "Second reader" });
    fireEvent.change(within(second).getByLabelText("Host"), { target: { value: "navigator" } });
    await waitFor(() => expect(t.calls.some((c) => c.template === "/api/llm/models" && c.query?.host === "navigator")).toBe(true));
    const pick = await within(second).findByLabelText("Model");
    expect(pick.textContent).toMatch(/30 of 32 exact, 4 wrong/);
    expect(pick.textContent).toMatch(/not measured/);
    fireEvent.change(pick, { target: { value: "llama-3.3-70b-instruct" } });
    expect(compileAuth()).toEqual({ roles: { second: { base_url: "https://api.ai.it.ufl.edu/v1", model: "llama-3.3-70b-instruct" } } });
  });

  it("one reader only sends one_reader", () => {
    render(<ApiProvider transport={fake()}><AiRoles providers={providers} /></ApiProvider>);
    const second = screen.getByRole("group", { name: "Second reader" });
    fireEvent.change(within(second).getByLabelText("Host"), { target: { value: "none" } });
    expect(compileAuth()).toEqual({ roles: { one_reader: true } });
  });

  it("Claude as tie-breaker waits for a key", () => {
    render(<ApiProvider transport={fake()}><AiRoles providers={providers} /></ApiProvider>);
    const tie = screen.getByRole("group", { name: "Tie-breaker" });
    fireEvent.change(within(tie).getByLabelText("Host"), { target: { value: "anthropic" } });
    expect(tie.textContent).toMatch(/Hold your Anthropic Claude key above first/);
  });
});
