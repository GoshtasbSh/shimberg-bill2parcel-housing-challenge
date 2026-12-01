// Tests for the Draft rules page after the bill is added (live test 2026-11-30, fix round 1 job J11): the bill panel (BUG-9, BUG-11,
// BUG-21), the sidebar Bill link to it, the running draft's piece count, requests and Stop outcome (BUG-14), counts that say what
// they count (BUG-16), plain drafted rules (BUG-19) and the readers of the last draft (BUG-13, BUG-15). Written first, red, by J11.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";

type Reply = { status: number; body: unknown } | ((req: WbRequest) => { status: number; body: unknown });
function fake(map: Record<string, Reply>): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => Date.parse("2000-01-01T10:05:00Z"),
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
const URL_ = "https://www.flsenate.gov/Session/Bill/2026/399/BillText/er/PDF";
// The shape of evidence/S03/api/project.json, plus the per-section dates and sunset scope the API sends now.
const BILL = {
  stored_name: "bill-2afa42d4dab8f69f.pdf", original_name: URL_, kind: "url", url: URL_, bytes: 131722, sha256: H, uploaded_at: "2000-01-01T07:53:42Z",
  metadata: {
    title: "An act relating to land use and development regulations", bill_number: "CS/CS/CS/HB 399", session_year: 2026, status: "enrolled",
    effective_date: null, sunset_date: "2031-07-01", sunset_scope: "s. 163.31803", applies_to: "state",
    section_effective: { "1": "2027-01-01", "2": "2027-01-01", "3": "2027-01-01", "4": "upon becoming a law", "5": "upon becoming a law", "6": "2027-01-01", "7": "2027-01-01", "8": "2027-01-01", "9": "upon becoming a law" },
    amended_sections: ["125.022", "166.033", "553.382"], created_sections: ["163.31803", "163.31804", "553.385"], version: "er",
  },
  warnings: ["struck_text_undetectable"],
  check: { kind: "bill", marks: ["line-number column", "bill title", "enacting clause"], state: "Florida", reason: "a bill: line-number column", pack: "Florida" },
};
const project = (extra: Record<string, unknown> = {}) => ({ id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: BILL, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true }, ...extra });
const draftInfo = { rules_id: "p", file: "d.yaml", hash: H, compiled_at: "2000-01-03T00:00:00Z", log_file: "d.log.json" };
const rule = (id: string, extra: Record<string, unknown> = {}) => ({ id, kind: "parameter", field: "approval_by_right", value: true, unit: null, citation: { clause: "1(a)", line_start: 3, line_end: 4 }, confidence: 0.9, status: "pending", note: "REVIEW FIRST: scope rule; flags: not_consumed_by_engine", evidence_quote: "a synthetic quote", ...extra });
const draft = (rules: unknown[]) => ({
  rules_file: { id: "p", title: "t", version: "0.0.2", changelog: [], source: { kind: "synthetic", status: "synthetic" }, scope: { applies_to: "state", jurisdictions: ["x"] }, scenario_type: "bill", rules },
  hash: H, runnable: true, problems: [], not_consumed: ["approval_by_right"], counts: { pending: rules.length, approved: 0, edited: 0, rejected: 0 },
});
const LOG = {
  provider: "openai_compatible", model: "gemma-4-31b-it", status: "ok", pieces: 55,
  steps: [{ step: "split", count: 55, detail: "55 pieces", seconds: 1 }],
  roles: [
    // The engine's ReaderLog rows (assemble.py _tally_readers): role names the reader, label is the model id.
    { role: "reader 1", label: "gemma-4-31b-it", host: "api.ai.it.ufl.edu", model: "gemma-4-31b-it", calls: 110, retries: 2, errors: 0, timeouts: 1, tokens: 51234, prompt_tokens: 50000, completion_tokens: 1234 },
    { role: "reader 2", label: "gpt-oss-120b", host: "api.ai.it.ufl.edu", model: "gpt-oss-120b", calls: 108, retries: 0, errors: 1, timeouts: 0, tokens: null, prompt_tokens: null, completion_tokens: null },
    { role: "tie-breaker", label: "claude-opus-5-5", host: "api.anthropic.com", model: "claude-opus-5-5", calls: 4, retries: 0, errors: 0, timeouts: 0, tokens: null, prompt_tokens: null, completion_tokens: null },
  ],
};
const job = (state: string, extra: Record<string, unknown> = {}) => ({ id: "j1", kind: "compile", project_id: "p1", state, submitted_at: "2000-01-01T10:02:00Z", started_at: "2000-01-01T10:02:00Z", steps: [], pins: [], ...extra });
const ON_STOP = "Stop ends the draft before its next model request: nothing read in this draft is kept, and the last finished draft (if any) stays as it was.";

function base(extra: Record<string, Reply> = {}): Record<string, Reply> {
  return {
    "GET /api/projects": ok([]),
    [`GET ${P}`]: ok(project()),
    [`GET ${P}/runs`]: ok([]),
    "GET /api/jobs": ok([]),
    ...extra,
  };
}
function mount(t: Transport, path = "/workbench/projects/p1/draft") {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {workbenchRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
        </Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}

describe("bill panel after the bill is added (BUG-9, BUG-11, BUG-21)", () => {
  it("names the state, the marks, the bill, the dates per section, the scoped sunset, the sections, the warning and the text link", async () => {
    mount(fake(base()));
    const panel = await screen.findByRole("region", { name: "The bill" });
    const text = panel.textContent ?? "";
    expect(text).toMatch(/Florida bill/);
    expect(text).toMatch(/line-number column, bill title, enacting clause/);
    expect(text).toMatch(/CS\/CS\/CS\/HB 399/);
    expect(text).toMatch(/2026/);
    expect(text).toMatch(/Enrolled/);
    expect(text).toMatch(/Sections 1, 2, 3, 6, 7, 8: 1 January 2027/);
    expect(text).toMatch(/Sections 4, 5, 9: upon becoming a law/);
    expect(text).toMatch(/1 July 2031, section 163\.31803 only/);
    expect(text).toMatch(/125\.022, 166\.033, 553\.382/);
    expect(text).toMatch(/163\.31803, 163\.31804, 553\.385/);
    expect(text).toMatch(/struck-through/i);
    expect(text).not.toMatch(/struck_text_undetectable/);
    expect(within(panel).getByRole("link", { name: /Open the bill text/ })).toHaveAttribute("href", URL_);
    expect(text).toMatch(/Not split yet/);
    // The panel class must not collide with the dashboard's li.wb-bill card (Entry.tsx).
    expect(panel).toHaveClass("wb-billpanel");
    expect(panel).not.toHaveClass("wb-bill");
  });
  it("says the whole act when the sunset has no scope, and the pieces count after a draft", async () => {
    const bill = { ...BILL, metadata: { ...BILL.metadata, sunset_scope: null, section_effective: null, effective_date: "2027-01-01" } };
    mount(fake(base({ [`GET ${P}`]: ok(project({ bill, draft: draftInfo })), [`GET ${P}/draft`]: ok(draft([rule("r001")])), [`GET ${P}/compile/log`]: ok(LOG) })));
    const panel = await screen.findByRole("region", { name: "The bill" });
    expect(panel.textContent).toMatch(/1 July 2031, the whole act/);
    expect(panel.textContent).toMatch(/Effective 1 January 2027/);
    expect(panel.textContent).toMatch(/Split into 55 pieces/);
  });
  it("the sidebar Bill link opens the bill panel on the Draft rules page", async () => {
    mount(fake(base()));
    await screen.findByRole("region", { name: "The bill" });
    expect(screen.getAllByRole("link", { name: "Bill" })[0]).toHaveAttribute("href", "/workbench/projects/p1/draft#bill");
  });
  it("shows a non-Florida refusal in words", async () => {
    const t = fake(base({
      [`GET ${P}`]: ok(project({ bill: null })),
      [`POST ${P}/bill/text`]: { status: 422, body: { code: "state_not_supported", reason: "This is a Texas bill. Bill2Parcel reads and runs Florida bills only today.", items: [] } },
    }));
    mount(t);
    fireEvent.change(await screen.findByLabelText("Bill text"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Add the bill" }));
    expect(await screen.findByText(/This is a Texas bill/)).toBeInTheDocument();
  });
});

describe("running draft (BUG-14)", () => {
  const steps = [{ name: "split", state: "done", detail: "55 pieces", elapsed_s: 1, count: 55 }, { name: "extract", state: "running", detail: "", elapsed_s: 42, count: null }];
  it("shows piece N of M, the model requests and live seconds", async () => {
    const running = job("running", { steps, progress: { stage: "reading", unit: "pieces", done: 12, total: 55, requests: 30, on_stop: ON_STOP }, stopping: false });
    mount(fake(base({ "GET /api/jobs": ok([running]), "GET /api/jobs/{job_id}": ok(running) })));
    const status = await screen.findByRole("status", { name: "Draft progress" });
    expect(status.textContent).toMatch(/Piece 12 of 55/);
    expect(status.textContent).toMatch(/30 model requests/);
    expect(screen.getByText("42 s")).toBeInTheDocument();
  });
  it("says starting before the pieces are known", async () => {
    const running = job("running", { steps, progress: { stage: "starting", unit: "pieces", done: 0, total: null, requests: 0, on_stop: ON_STOP } });
    mount(fake(base({ "GET /api/jobs": ok([running]), "GET /api/jobs/{job_id}": ok(running) })));
    expect((await screen.findByRole("status", { name: "Draft progress" })).textContent).toMatch(/Starting/);
  });
  it("Stop says what stays before it stops, then shows stopping", async () => {
    const running = job("running", { steps, progress: { stage: "reading", unit: "pieces", done: 3, total: 55, requests: 6, on_stop: ON_STOP } });
    let release: (v: { status: number; body: unknown }) => void = () => undefined;
    const t = fake(base({ "GET /api/jobs": ok([running]), "GET /api/jobs/{job_id}": ok(running) }));
    const send = t.send.bind(t);
    t.send = (req) => (req.method === "POST" && req.template === "/api/jobs/{job_id}/cancel" ? (t.calls.push(req), new Promise((r) => (release = r))) : send(req));
    mount(t);
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(t.calls.some((c) => c.method === "POST")).toBe(false);
    const confirm = screen.getByRole("group", { name: "Stop the draft?" });
    expect(confirm.textContent).toContain(ON_STOP);
    fireEvent.click(within(confirm).getByRole("button", { name: "Stop the draft" }));
    expect(await screen.findByText(/Stopping/)).toBeInTheDocument();
    expect(t.calls.some((c) => c.method === "POST" && c.template === "/api/jobs/{job_id}/cancel")).toBe(true);
    release(ok(job("cancelled", { steps, finished_at: "2000-01-01T10:05:00Z" })));
    expect(await screen.findByText(/Draft stopped/)).toBeInTheDocument();
  });
  it("a job the API marks stopping shows stopping", async () => {
    const running = job("running", { steps, stopping: true, progress: { stage: "reading", unit: "pieces", done: 3, total: 55, requests: 6, on_stop: ON_STOP } });
    mount(fake(base({ "GET /api/jobs": ok([running]), "GET /api/jobs/{job_id}": ok(running) })));
    expect((await screen.findByRole("status", { name: "Draft progress" })).textContent).toMatch(/Stopping/);
  });
});

describe("after the draft (BUG-16, BUG-19, readers)", () => {
  const done = job("done", {
    finished_at: "2000-01-01T10:04:00Z",
    steps: [
      { name: "split", state: "done", detail: "55 pieces", elapsed_s: 1, count: 55 },
      { name: "attach_quotes", state: "done", detail: "0 quotes not found in their clause", elapsed_s: 0, count: 5 },
      { name: "score", state: "done", detail: "mean confidence 0.91", elapsed_s: 0, count: 4 },
    ],
  });
  const rules = ["r001", "r002", "r003", "r004", "r005"].map((id) => rule(id));
  const map = () => base({ [`GET ${P}`]: ok(project({ draft: draftInfo })), [`GET ${P}/draft`]: ok(draft(rules)), [`GET ${P}/compile/log`]: ok(LOG), "GET /api/jobs": ok([done]) });
  it("drafted so far in plain words, with the count of all drafted rules", async () => {
    mount(fake(map()));
    const card = await screen.findByRole("region", { name: "Drafted so far" });
    expect(card.textContent).not.toMatch(/REVIEW FIRST|not_consumed_by_engine|approval_by_right/);
    expect(card.textContent).toMatch(/approval by right: yes/);
    expect(card.textContent).toMatch(/4 of 5 drafted rules shown/);
    expect(card.textContent).toMatch(/Context only/);
    expect(within(card).getByRole("link", { name: /Review all 5 drafted rules \(5 quotes found word for word\)/ })).toBeInTheDocument();
  });
  it("the score step says what its count counts, and step names are plain", async () => {
    mount(fake(map()));
    expect(await screen.findByText(/4 rules passed the checks/)).toBeInTheDocument();
    expect(screen.getByText("Split the bill into pieces")).toBeInTheDocument();
  });
  it("lists the readers of the last draft with host, model, calls, retries and errors", async () => {
    mount(fake(map()));
    const card = await screen.findByRole("region", { name: "Readers of the last draft" });
    const rows = within(card).getAllByRole("listitem").map((li) => li.textContent);
    expect(rows[0]).toMatch(/^Reader 1 gemma-4-31b-it on api\.ai\.it\.ufl\.edu.*110 calls.*2 retries.*0 errors.*1 timeout.*51,234 tokens \(50,000 prompt, 1,234 answer\)/);
    expect(rows[0]).not.toMatch(/gemma-4-31b-it.*gemma-4-31b-it/);
    expect(rows[1]).toMatch(/^Reader 2 gpt-oss-120b on api\.ai\.it\.ufl\.edu.*1 error/);
    expect(rows[2]).toMatch(/^Tie-breaker claude-opus-5-5 on api\.anthropic\.com.*4 calls/);
    expect(rows[2]).not.toMatch(/tokens/);
  });
});

describe("project tasks bill row (BUG-12)", () => {
  it("says the bill in plain words and counts pieces", async () => {
    const t = fake(base({
      [`GET ${P}`]: ok(project({ draft: draftInfo })), [`GET ${P}/draft`]: ok(draft([rule("r001")])), [`GET ${P}/compile/log`]: ok(LOG),
      [`GET ${P}/rules`]: ok([]), "GET /api/layers": ok([]),
    }));
    mount(t, "/workbench/projects/p1");
    await waitFor(() => expect(screen.getByText("Enrolled bill from a web address, 55 pieces, read 1 Jan")).toBeInTheDocument());
  });
});
