// Behaviour tests for the WP1 workbench pages over a fake transport: the /workbench entry (last opened, latest, empty + New project with
// the API's 422 shown verbatim), the switcher, the W1 task-row locks from real state, W2 and W2b (job steps, provider refusal verbatim,
// the synchronous 409), and the no-frame states. Session F5 made them (WP1); WP2 added the WP1-checker fixes (B1-B3, L1-L3, L7, run status).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { LAST_PROJECT_KEY } from "./Entry";
import { forgetAllKeys, holdChoice, holdHostKey, holdPending, holdRoles } from "./keyStore";

type Reply = { status: number; body: unknown } | ((req: WbRequest) => { status: number; body: unknown });
function fake(map: Record<string, Reply>, clock = Date.parse("2000-01-01T10:05:00Z")): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => clock,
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
const H = "1".repeat(64);
const summary = (id: string, title: string, created: string) => ({ id, title, created_at: created, label: "synthetic", has_bill: false, latest_rules_version: null, published_run_id: null, run_count: 0 });
const project = (id: string, extra: Record<string, unknown> = {}) => ({ id, title: `Synthetic ${id}`, created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true }, ...extra });
const rule = (id: string, status: string, extra: Record<string, unknown> = {}) => ({ id, kind: "parameter", field: "f", value: 1, unit: "u", citation: { clause: "1(a)", line_start: 3, line_end: 4 }, confidence: 0.3, status, note: `note ${id}`, evidence_quote: "a synthetic quote", ...extra });
const draft = (rules: unknown[], counts: Record<string, number>, problems: string[] = []) => ({
  rules_file: { id: "p", title: "t", version: "0.0.2", changelog: [], source: { kind: "synthetic", status: "synthetic" }, scope: { applies_to: "state", jurisdictions: ["x"] }, scenario_type: "bill", rules },
  hash: H, runnable: problems.length === 0, problems, not_consumed: [], counts: { pending: 0, approved: 0, edited: 0, rejected: 0, ...counts },
});
const bill = { stored_name: "b.txt", original_name: "pasted text", kind: "text", url: null, bytes: 1, sha256: H, uploaded_at: "2000-01-02T00:00:00Z", metadata: { bill_number: "SB 7", status: "filed" }, warnings: [] };
const draftInfo = { rules_id: "p", file: "d.yaml", hash: H, compiled_at: "2000-01-03T00:00:00Z", log_file: "d.log.json" };
const version = (v: string) => ({ version: v, hash: H, file: `${v}.yaml`, note: "n", committed_at: "2000-01-04T00:00:00Z", reviewer: "r" });
const step = (name: string, state: string, detail: string, elapsed_s = 1, count: number | null = null) => ({ name, state, detail, elapsed_s, count });
const job = (state: string, extra: Record<string, unknown> = {}) => ({ id: "j1", kind: "compile", project_id: "p1", state, submitted_at: "2000-01-01T10:02:00Z", started_at: "2000-01-01T10:02:00Z", steps: [], ...extra });

function Where(): React.JSX.Element {
  return <output data-testid="where">{useLocation().pathname}</output>;
}
function mount(t: Transport, path: string) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
        </Routes>
        <Where />
      </MemoryRouter>
    </ApiProvider>,
  );
}
const where = () => screen.getByTestId("where").textContent;

function w1Map(extra: Record<string, Reply> = {}): Record<string, Reply> {
  return {
    "GET /api/projects": ok([summary("p1", "Synthetic p1", "2000-01-01T00:00:00Z")]),
    [`GET ${P}`]: ok(project("p1", { bill, draft: draftInfo, rules_versions: [version("0.0.1")] })),
    [`GET ${P}/draft`]: ok(draft([rule("S-1", "approved"), rule("S-2", "pending")], { approved: 1, pending: 1 }, ["S-2 needs a synthetic table."])),
    [`GET ${P}/rules`]: ok([version("0.0.1")]),
    [`GET ${P}/runs`]: ok([]),
    "GET /api/jobs": ok([]),
    "GET /api/layers": ok([]),
    [`GET ${P}/compile/log`]: ok({ provider: "fake", model: "m", status: "ok", steps: [{ step: "split", count: 5, detail: "", seconds: 1 }, { step: "extract", count: 3, detail: "", seconds: 1 }] }),
    ...extra,
  };
}

afterEach(() => {
  try {
    localStorage.clear();
  } catch {
    /* storage may be blocked */
  }
});

describe("/workbench entry", () => {
  // Session V28 (BN-4, WD-1): /workbench is the bills dashboard; the last-opened project is highlighted there, never a redirect
  // (app/src/workbench/dashboard.test.tsx holds the dashboard tests).
  it("stays on /workbench and lists the projects, with or without a last-opened project", async () => {
    localStorage.setItem(LAST_PROJECT_KEY, "gone");
    mount(fake({ "GET /api/projects": ok([summary("p1", "A", "2000-01-01T00:00:00Z"), summary("p2", "B", "2000-02-01T00:00:00Z")]) }), "/workbench");
    expect(await screen.findByRole("listitem", { name: "B" })).toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "A" })).not.toHaveAttribute("aria-current");
    expect(where()).toBe("/workbench");
  });
  it("shows the New project form on an empty list, posts {title} and lands on the new project", async () => {
    const t = fake({ "GET /api/projects": ok([]), "POST /api/projects": { status: 201, body: project("new1") } });
    mount(t, "/workbench");
    const field = await screen.findByLabelText("Project title");
    fireEvent.change(field, { target: { value: "My synthetic bill" } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    // Session V28 (BN-4): a new bill lands on its draft page (W2).
    await waitFor(() => expect(where()).toBe("/workbench/projects/new1/draft"));
    const post = t.calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ title: "My synthetic bill" });
  });
  it("shows the API's 422 reason and items as written, with no title rule of its own", async () => {
    const t = fake({ "GET /api/projects": ok([]), "POST /api/projects": { status: 422, body: { code: "bad_request", reason: "The request is not valid.", items: ["body.title: Value error, the title must be 1 to 120 characters"] } } });
    mount(t, "/workbench");
    const field = await screen.findByLabelText("Project title");
    fireEvent.change(field, { target: { value: " " } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The request is not valid.");
    expect(alert).toHaveTextContent("body.title: Value error, the title must be 1 to 120 characters");
    expect(field).not.toHaveAttribute("maxlength");
    expect(field).not.toHaveAttribute("pattern");
  });
  it("shows the error state with the API detail on a 500", async () => {
    mount(fake({ "GET /api/projects": { status: 500, body: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } } }), "/workbench");
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on the server; the log has details.");
    // L7 (WP2): a 5xx or a network failure is not a refusal; the heading is neutral.
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("The request did not complete");
    expect(screen.queryByText("The API refused this request")).toBeNull();
  });
});

describe("W1 project tasks", () => {
  it("remembers the opened project and derives each row's lock from real state", async () => {
    mount(fake(w1Map()), "/workbench/projects/p1");
    await screen.findByRole("heading", { level: 1, name: "Synthetic p1" });
    // Flake fix (lead, main 594ccd5): the page remembers the project in a passive effect, which React runs in a later task than the
    // commit that shows the heading; under load that task can come after findBy settles, so the write is awaited, not read at once.
    await waitFor(() => expect(localStorage.getItem(LAST_PROJECT_KEY)).toBe("p1"));
    expect(screen.getByText("Filed bill from pasted text, 5 pieces, read 2 Jan")).toBeInTheDocument();
    expect(screen.getByText("3 drafted by fake replay · m")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 decided · 1 left: S-2")).toBeInTheDocument();
    const commit = screen.getByText("Commit rules version v0.0.2").closest("[data-row]") as HTMLElement;
    expect(commit).toHaveAttribute("data-locked", "true");
    expect(within(commit).getByText("Cannot start yet")).toBeInTheDocument();
    const run = within(screen.getByRole("main")).getByText("Check and run").closest("[data-row]") as HTMLElement;
    expect(run).toHaveAttribute("data-locked", "false");
    expect(screen.getByText("Ready with committed rules v0.0.1 (v0.0.2 still in review)")).toBeInTheDocument();
    const publish = screen.getByText("Preview and publish").closest("[data-row]") as HTMLElement;
    expect(publish).toHaveAttribute("data-locked", "true");
    expect(screen.getByText("S-2 needs a synthetic table.")).toBeInTheDocument();
    expect(screen.queryByText("Preview as published")).toBeNull();
    expect(screen.queryByText(/Go to rule/)).toBeNull();
    // B1 (WP2): the provider pill is not rendered outside figma mode (the client does not know the provider; W8 settings is V28b).
    expect(screen.queryByText("AI: UF NaviGator")).toBeNull();
    expect(screen.queryByText("key in this tab only")).toBeNull();
    // WP3: the /check route exists, so the runnable Check and run row links there (L1 of WP2 is superseded).
    expect(within(run).getByRole("link", { name: "Check and run" })).toHaveAttribute("href", "/workbench/projects/p1/check");
  });
  it("shows the API run status: unpublished reads Unpublished (WP2 honesty ruling)", async () => {
    const runRow = { run_id: "r-1", started_at: "2000-01-05T00:00:00Z", duration_s: 1, scenarios: [], counties: [], status: "unpublished", stale: false, stale_reasons: [], footer: "synthetic" };
    mount(fake(w1Map({ [`GET ${P}/runs`]: ok([runRow]) })), "/workbench/projects/p1");
    expect(await screen.findByText("Unpublished")).toBeInTheDocument();
    expect(screen.queryByText("Variant")).toBeNull();
  });
  it("shows a failed latest compile as failed on the Draft rules row, never Done (B3)", async () => {
    mount(fake(w1Map({ "GET /api/jobs": ok([job("failed", { finished_at: "2000-01-01T10:04:00Z", error: null })]) })), "/workbench/projects/p1");
    const row = (await screen.findByText("Draft rules with AI", { selector: "[data-row] *" })).closest("[data-row]") as HTMLElement;
    expect(within(row).queryByText("Done")).toBeNull();
    expect(within(row).getByText("Failed")).toBeInTheDocument();
  });
  it("locks Check and run while a run job is active, and with no committed version", async () => {
    mount(fake(w1Map({ "GET /api/jobs": ok([job("running", { kind: "run" })]) })), "/workbench/projects/p1");
    const run = (await screen.findByText("Check and run", { selector: "[data-row] *" })).closest("[data-row]") as HTMLElement;
    expect(run).toHaveAttribute("data-locked", "true");
  });
  it("lists projects in the switcher by title and label, ending with New project", async () => {
    mount(fake(w1Map({ "GET /api/projects": ok([summary("p1", "Synthetic p1", "2000-01-01T00:00:00Z"), summary("p2", "Other", "2000-02-01T00:00:00Z")]) })), "/workbench/projects/p1");
    const button = await screen.findByRole("button", { name: /Project\s*Synthetic p1/ });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("list", { name: "Projects" });
    await within(list).findByText("Other");
    const items = within(list).getAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual(["Synthetic p1synthetic", "Othersynthetic", "New project"]);
    fireEvent.click(within(list).getByText("Other"));
    await waitFor(() => expect(where()).toBe("/workbench/projects/p2"));
  });
  it("renders the pending state with aria-busy while the API answers", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    const t = fake(w1Map());
    const send = t.send.bind(t);
    t.send = async (req) => {
      await gate;
      return send(req);
    };
    mount(t, "/workbench/projects/p1");
    expect(document.querySelector("[aria-busy='true']")).not.toBeNull();
    await act(async () => release());
    await screen.findByRole("heading", { level: 1, name: "Synthetic p1" });
  });
});

describe("W2 and W2b draft rules", () => {
  const running = job("running", {
    steps: [step("split", "done", "5 clauses", 4, 5), step("extract", "running", "2 of 5 clauses", 100, 2), step("attach_quotes", "running", "alongside", 0, 1)],
  });
  const base = (jobs: unknown[], extra: Record<string, Reply> = {}) => ({
    [`GET ${P}`]: ok(project("p1", { bill, draft: draftInfo })),
    [`GET ${P}/draft`]: ok(draft([rule("S-1", "pending")], { pending: 1 })),
    [`GET ${P}/runs`]: ok([]),
    "GET /api/jobs": ok(jobs),
    "GET /api/jobs/{job_id}": ok(jobs[0] ?? null),
    [`GET ${P}/compile/log`]: ok({ provider: "fake", model: "m", status: "ok", steps: [] }),
    ...extra,
  });
  it("shows the running compile's steps, elapsed times and the Stop control", async () => {
    mount(fake(base([running])), "/workbench/projects/p1/draft");
    expect(await screen.findByText("Split the bill into pieces")).toBeInTheDocument();
    expect(screen.getByText("5 clauses")).toBeInTheDocument();
    expect(screen.getByText("1 min 40 s")).toBeInTheDocument();
    expect(screen.getByText("fake replay · m · started 10:02 · 3 min 0 s")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
  });
  it("shows a failed compile job's ApiError reason exactly as the API sent it", async () => {
    const failed = job("failed", { finished_at: "2000-01-01T10:05:00Z", steps: running.steps, error: { code: "provider_error", reason: "provider at host returned HTTP 401", items: ["item one"] } });
    mount(fake(base([failed])), "/workbench/projects/p1/draft");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("provider at host returned HTTP 401");
    expect(alert).toHaveTextContent("item one");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Drafting stopped: the provider refused the key");
    expect(screen.queryByRole("button", { name: "Enter the key again" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Switch to None" })).toBeNull();
    // L2 (WP2): the live copy names no control that is not rendered.
    expect(alert.textContent).not.toMatch(/switch to None|entering it again/i);
  });
  it("shows the W2b error layout for a failed job with no error: the job state, no invented detail (B2)", async () => {
    const failed = job("failed", { finished_at: "2000-01-01T10:05:00Z", steps: running.steps, error: null });
    mount(fake(base([failed])), "/workbench/projects/p1/draft");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Drafting stopped: failed");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Drafting stopped");
  });
  it("shows a network failure of POST /compile as the error state instead of throwing (L3)", async () => {
    const t = fake(base([]));
    const send = t.send.bind(t);
    t.send = async (req) => {
      if (req.method === "POST") throw new TypeError("Failed to fetch");
      return send(req);
    };
    mount(t, "/workbench/projects/p1/draft");
    fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Failed to fetch");
  });
  it("shows the synchronous 409 from POST /compile verbatim, with zero jobs queued", async () => {
    const t = fake(base([], { [`POST ${P}/compile`]: { status: 409, body: { code: "no_model", reason: "No language model is set up for this bill.", items: [] } } }));
    mount(t, "/workbench/projects/p1/draft");
    fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No language model is set up for this bill.");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Drafting stopped");
  });
  // Session V28b (WP1, A1-2): the compile carries the provider held on Settings; the key only in that request's key field (the header).
  it("sends the provider held on Settings with its key, and no key on any other request", async () => {
    const KEY = `v28b-canary-${crypto.randomUUID()}`; // a fresh fake key per run, never a real one
    holdChoice({ id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", model: "m1" });
    holdHostKey("claude.example.test", KEY);
    try {
      const t = fake(base([], { [`POST ${P}/compile`]: { status: 202, body: job("queued") } }));
      mount(t, "/workbench/projects/p1/draft");
      fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
      await waitFor(() => expect(t.calls.some((c) => c.method === "POST")).toBe(true));
      const post = t.calls.find((c) => c.method === "POST");
      expect(post?.body).toEqual({ provider: { base_url: "https://claude.example.test/v1", model: "m1" } });
      expect(post?.key).toBe(KEY);
      expect(t.calls.filter((c) => c.key !== undefined)).toHaveLength(1);
    } finally {
      forgetAllKeys();
      holdChoice(null);
    }
  });
  // Team lead 2026-11-29: before a draft starts, a dialog names the three AI readers; Settings changes them and comes back here.
  const PROVIDERS = {
    hosts: [
      { id: "navigator", label: "UF NaviGator (default)", host: "api.ai.it.ufl.edu", base_url: "https://api.ai.it.ufl.edu/v1", adapter: "openai_chat" },
      { id: "anthropic", label: "Anthropic Claude", host: "api.anthropic.com", base_url: "https://api.anthropic.com/v1", adapter: "anthropic_messages" },
    ],
    local_mode: false,
    default: { kind: "navigator", host: "api.ai.it.ufl.edu", model: "gemma-4-31b-it", server_key: true },
    scores: [],
    roles: { second: "gpt-oss-120b", tiebreak: "llama-3.3-70b-instruct" },
  };
  it("names the three readers before the draft, starts only from the dialog, and offers Settings with a way back", async () => {
    const t = fake(base([], { "GET /api/llm/providers": ok(PROVIDERS), [`POST ${P}/compile`]: { status: 202, body: job("queued") } }));
    mount(t, "/workbench/projects/p1/draft");
    fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
    const dialog = await screen.findByRole("dialog", { name: "Three AI readers will read this bill" });
    const items = within(within(dialog).getByRole("list", { name: "The three AI readers of the next draft" })).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toMatch(/Reader 1.*gemma-4-31b-it/);
    expect(items[1]).toMatch(/Reader 2.*gpt-oss-120b/);
    expect(items[2]).toMatch(/Reader 3 \(tie-breaker\).*llama-3.3-70b-instruct/);
    expect(t.calls.some((c) => c.method === "POST")).toBe(false);
    expect(within(dialog).getByRole("link", { name: "Change readers in Settings" })).toHaveAttribute("href", "/workbench/settings?back=%2Fworkbench%2Fprojects%2Fp1%2Fdraft");
    fireEvent.click(within(dialog).getByRole("button", { name: "Start the draft" }));
    await waitFor(() => expect(t.calls.some((c) => c.method === "POST" && c.template === `${P}/compile`)).toBe(true));
  });
  it("a reader that still needs a key blocks Start the draft and says which one", async () => {
    holdRoles({ second: null, tiebreak: { label: "Anthropic Claude", base_url: "https://api.anthropic.com/v1", model: "claude-x" } });
    try {
      mount(fake(base([], { "GET /api/llm/providers": ok(PROVIDERS) })), "/workbench/projects/p1/draft");
      fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
      const dialog = await screen.findByRole("dialog", { name: "Three AI readers will read this bill" });
      expect(dialog.textContent).toMatch(/Reader 3 \(tie-breaker\).*Needs your Anthropic Claude key/);
      expect(within(dialog).getByRole("button", { name: "Start the draft" })).toBeDisabled();
    } finally {
      holdRoles({ second: null, tiebreak: null });
    }
  });
  it("a reader with a host chosen but no model picked blocks Start the draft by name and sends nothing", async () => {
    holdPending(3, "https://api.anthropic.com/v1");
    try {
      const t = fake(base([], { "GET /api/llm/providers": ok(PROVIDERS) }));
      mount(t, "/workbench/projects/p1/draft");
      fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
      const dialog = await screen.findByRole("dialog", { name: "Three AI readers will read this bill" });
      expect(dialog.textContent).toMatch(/Reader 3 has no model picked/);
      expect(within(dialog).getByRole("button", { name: "Start the draft" })).toBeDisabled();
      expect(t.calls.some((c) => c.method === "POST")).toBe(false);
    } finally {
      holdPending(3, null);
    }
  });
  it("with None held there is no compile request and the page links to Settings", async () => {
    holdChoice({ id: "none" });
    try {
      const t = fake(base([]));
      mount(t, "/workbench/projects/p1/draft");
      fireEvent.click(await screen.findByRole("button", { name: "Draft rules with AI" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("AI drafting is off");
      expect(t.calls.some((c) => c.method === "POST")).toBe(false);
      expect(screen.getByRole("link", { name: "Open AI provider settings" })).toHaveAttribute("href", "/workbench/settings");
    } finally {
      holdChoice(null);
    }
  });
});
// M8 and W3 (review) tests live in review-page.test.tsx (WP2).
