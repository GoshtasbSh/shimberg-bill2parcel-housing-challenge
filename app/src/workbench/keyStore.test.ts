// Tests for the A1-2 key holder (keyStore.ts) and the one request that carries the key: the holder keeps the user's model key in one
// page-memory variable (never storage, cookies or the URL) and shows only its last four characters; only POST /compile sends it, in the
// X-B2P-LLM-Key header, never in a URL or a body. Session V28b made them (WP1); every key here is a fake canary.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { liveTransport, workbenchApi } from "../api/workbench";
import { compileAuth, currentChoice, forgetAllKeys, forgetHostKey, holdChoice, holdHostKey, holdPending, holdRoles, keyState, subscribe, unreadyReason } from "./keyStore";
import { readerLines } from "./readers";

const CANARY = `v28b-canary-${crypto.randomUUID()}`; // a fresh fake key per run, never a real one
const CLAUDE = { id: "anthropic", label: "Anthropic Claude", host: "api.anthropic.com", base_url: "https://api.anthropic.com/v1", model: "claude-test-model" };

function recorder() {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetcher = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} });
    return new Response("{}", { status: 202, headers: { "content-type": "application/json" } });
  }) as unknown as typeof fetch;
  return { calls, api: workbenchApi(liveTransport(fetcher)) };
}
const headers = (init: RequestInit) => (init.headers ?? {}) as Record<string, string>;

describe("keyStore (A1-2: the key lives in page memory only)", () => {
  beforeEach(() => {
    forgetAllKeys();
    holdChoice(null);
  });
  afterEach(() => vi.restoreAllMocks());

  it("holds the key and shows only its last four characters", () => {
    holdChoice(CLAUDE);
    holdHostKey("api.anthropic.com", CANARY);
    expect(keyState()).toEqual({ choice: CLAUDE, hasKey: true, tail: CANARY.slice(-4), hosts: { "api.anthropic.com": CANARY.slice(-4) }, checks: {}, locals: [] });
    expect(JSON.stringify(keyState())).not.toContain(CANARY);
    expect(currentChoice()).toEqual(CLAUDE);
  });

  it("writes nothing to localStorage, sessionStorage, cookies or the URL", () => {
    const set = vi.spyOn(Storage.prototype, "setItem");
    const cookie = vi.spyOn(document, "cookie", "set");
    const push = vi.spyOn(window.history, "pushState");
    const replace = vi.spyOn(window.history, "replaceState");
    const href = window.location.href;
    holdChoice(CLAUDE);
    holdHostKey("api.anthropic.com", CANARY);
    forgetAllKeys();
    expect(set).not.toHaveBeenCalled();
    expect(cookie).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
    expect(window.location.href).toBe(href);
    expect(JSON.stringify({ ...localStorage })).not.toContain(CANARY);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(CANARY);
  });

  it("forgets the key at once and tells its listeners", () => {
    const seen = vi.fn();
    const off = subscribe(seen);
    holdChoice(CLAUDE);
    holdHostKey("api.anthropic.com", CANARY);
    forgetHostKey("api.anthropic.com");
    off();
    expect(keyState()).toEqual({ choice: CLAUDE, hasKey: false, tail: null, hosts: {}, checks: {}, locals: [] });
    expect(compileAuth()).toEqual({ provider: { base_url: CLAUDE.base_url, model: CLAUDE.model } });
    expect(seen).toHaveBeenCalledTimes(3);
  });

  it("refuses an empty or blank key and keeps none", () => {
    holdChoice(CLAUDE);
    holdHostKey("api.anthropic.com", "   ");
    expect(keyState().hasKey).toBe(false);
    expect(keyState().hosts).toEqual({});
  });

  it("with no choice the compile uses the server default and sends no key, even if one is held for a host", () => {
    holdHostKey("api.anthropic.com", CANARY);
    expect(compileAuth()).toEqual({});
  });

  // Team lead 2026-11-29: one key per host; a key for a host no reader uses is never sent.
  it("sends reader 1's own host key only, never a key held for another host", () => {
    holdChoice(CLAUDE);
    holdHostKey("api.openai.com", "unused-canary-1111");
    expect(compileAuth()).toEqual({ provider: { base_url: CLAUDE.base_url, model: CLAUDE.model } });
  });

  it("with None chosen there is nothing to compile with", () => {
    holdChoice({ id: "none" });
    expect(compileAuth()).toBeNull();
  });
});

describe("the key leaves the page only in the compile header", () => {
  beforeEach(() => {
    forgetAllKeys();
    holdChoice(CLAUDE);
    holdHostKey("api.anthropic.com", CANARY);
  });

  it("POST /compile sends the provider in the body and the key in X-B2P-LLM-Key", async () => {
    const { calls, api } = recorder();
    await api.compile("p1", compileAuth() ?? undefined);
    expect(calls).toHaveLength(1);
    const [c] = calls;
    expect(`${c.init.method} ${c.url}`).toBe("POST /api/projects/p1/compile");
    expect(headers(c.init)["X-B2P-LLM-Key"]).toBe(CANARY);
    expect(c.init.body).toBe(JSON.stringify({ provider: { base_url: CLAUDE.base_url, model: CLAUDE.model } }));
    expect(c.url).not.toContain(CANARY);
    expect(String(c.init.body)).not.toContain(CANARY);
  });

  it("no other call carries the key, before or after a compile", async () => {
    const { calls, api } = recorder();
    await api.listProjects();
    await api.compile("p1", compileAuth() ?? undefined);
    await api.getProject("p1");
    await api.billText("p1", "text");
    await api.startRun("p1", {});
    await api.listProviders();
    await api.compile("p1");
    const carried = calls.filter((c) => Object.values(headers(c.init)).includes(CANARY));
    expect(carried.map((c) => `${c.init.method} ${c.url}`)).toEqual(["POST /api/projects/p1/compile"]);
    for (const c of calls) {
      expect(c.url).not.toContain(CANARY);
      expect(String(c.init.body ?? "")).not.toContain(CANARY);
    }
  });

  it("lists the providers with GET /llm/providers", async () => {
    const { calls, api } = recorder();
    await api.listProviders();
    expect(`${calls[0].init.method} ${calls[0].url}`).toBe("GET /api/llm/providers");
  });
});

// Live test 2026-11-30 BUG-13: reader 2 left at the server default, reader 3 set to Claude.
describe("a tie-breaker set with the default second reader", () => {
  beforeEach(() => {
    forgetAllKeys();
    holdChoice(null);
    holdRoles({ second: null, tiebreak: { label: CLAUDE.label, base_url: CLAUDE.base_url, model: CLAUDE.model } });
  });
  afterEach(() => holdRoles({ second: null, tiebreak: null }));

  it("sends reader 3 with only its own host key", () => {
    holdHostKey("api.ai.it.ufl.edu", "uf-canary-key-0000");
    holdHostKey("api.anthropic.com", CANARY);
    expect(compileAuth()).toEqual({ roles: { tiebreak: { base_url: CLAUDE.base_url, model: CLAUDE.model } }, roleKeys: { tiebreak: CANARY } });
  });

  it("sends reader 3 with no key when its host holds none", () => {
    holdHostKey("api.ai.it.ufl.edu", "uf-canary-key-0000");
    expect(compileAuth()).toEqual({ roles: { tiebreak: { base_url: CLAUDE.base_url, model: CLAUDE.model } } });
  });
});

describe("a reader whose host is chosen but model is not (live test 2026-11-30 BUG-6)", () => {
  const providers = { hosts: [], default: { kind: "navigator", host: "api.ai.it.ufl.edu", model: "m", server_key: true }, roles: { second: "s", tiebreak: "t" } } as never;
  afterEach(() => {
    holdPending(3, null);
    holdRoles({ second: null, tiebreak: null });
    holdChoice(null);
  });

  it("is a not-ready state with a plain reason naming the reader, and clears when a model is held", () => {
    expect(unreadyReason()).toBeNull();
    holdPending(3, CLAUDE.base_url);
    expect(unreadyReason()).toBe("Reader 3 has no model picked.");
    expect(readerLines(providers, keyState(), { second: null, tiebreak: null })[2].problem).toBe("Reader 3 has no model picked.");
    holdRoles({ second: null, tiebreak: { label: CLAUDE.label, base_url: CLAUDE.base_url, model: CLAUDE.model } });
    expect(unreadyReason()).toBeNull();
  });

  it("reader 1 pending clears on holdChoice; the snapshot has no pending key when none is waiting", () => {
    holdPending(1, CLAUDE.base_url);
    expect(unreadyReason()).toBe("Reader 1 has no model picked.");
    holdChoice(CLAUDE);
    expect(unreadyReason()).toBeNull();
    expect("pending" in keyState()).toBe(false);
  });
});
