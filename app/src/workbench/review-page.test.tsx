// Behaviour tests for the review route (W3 desktop, W3c commit dialog, W3d reject dialog, W3e edit panel, M8 phone card) over a fake
// transport: one rule at a time (no bulk), the reviewer gate, the exact PATCH and commit bodies with base_hash from the last DraftView,
// the 409/422 paths, modal dialog keyboard rules and the states without a frame. Session F5 made them (WP2).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Transport, WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { useLoadedMachineTimeouts } from "../test-timeouts";

// Session V28 (flake branch): whole-page renders need more than the 1 s findBy default on a loaded Mac.
useLoadedMachineTimeouts();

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
const RULE = `${P}/draft/rules/{rule_id}`;
const H1 = "1".repeat(64);
const H2 = "2".repeat(64);
const project = { id: "p1", title: "Synthetic p1", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: { stored_name: "b.txt", original_name: "pasted text", kind: "text", url: null, bytes: 1, sha256: H1, uploaded_at: "2000-01-02T00:00:00Z", metadata: { bill_number: "SB 7", status: "filed" }, warnings: [] }, draft: { rules_id: "p", file: "d.yaml", hash: H1, compiled_at: "2000-01-03T00:00:00Z", log_file: "d.log.json" }, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const rule = (id: string, status: string, extra: Record<string, unknown> = {}) => ({ id, kind: "parameter", field: `field_${id.toLowerCase().replace("-", "_")}`, value: 6, unit: "stories", citation: { clause: "1(a)", line_start: 3, line_end: 4 }, confidence: 0.5, status, note: `Synthetic rule ${id}`, evidence_quote: "a synthetic quote", ...extra });
function draft(rules: Array<ReturnType<typeof rule>>, hash = H1) {
  const counts = { pending: 0, approved: 0, edited: 0, rejected: 0 } as Record<string, number>;
  for (const r of rules) counts[r.status] += 1;
  const pending = rules.filter((r) => r.status === "pending").map((r) => `rule ${r.id} is pending review`);
  return { rules_file: { id: "p", title: "t", version: "0.0.2", changelog: [], source: { kind: "synthetic", status: "synthetic" }, scope: { applies_to: "state", jurisdictions: ["x"] }, scenario_type: "bill", rules }, hash, runnable: pending.length === 0, problems: pending, not_consumed: [], counts };
}
const RULES = [rule("S-1", "approved"), rule("S-2", "pending", { confidence: 0.7 }), rule("S-3", "pending", { confidence: 0.2, evidence_quote: null }), rule("S-4", "edited")];
const version = (v: string) => ({ version: v, hash: H1, file: `${v}.yaml`, note: "n", committed_at: "2000-01-04T00:00:00Z", reviewer: "r" });

function base(extra: Record<string, Reply> = {}, rules = RULES): Record<string, Reply> {
  return {
    [`GET ${P}`]: ok(project),
    [`GET ${P}/draft`]: ok(draft(rules)),
    [`GET ${P}/rules`]: ok([]),
    [`GET ${P}/runs`]: ok([]),
    "GET /api/jobs": ok([]),
    ...extra,
  };
}

function Where(): React.JSX.Element {
  const l = useLocation();
  return <output data-testid="where">{`${l.pathname}${l.search}${l.hash}`}</output>;
}
function mount(t: Transport, path = "/workbench/projects/p1/review") {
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
const writes = (t: { calls: WbRequest[] }) => t.calls.filter((c) => c.method !== "GET");
const gets = (t: { calls: WbRequest[] }, template: string) => t.calls.filter((c) => c.method === "GET" && c.template === template).length;
async function signIn(name = "Ana Reviewer") {
  fireEvent.change(await screen.findByLabelText("Reviewer name"), { target: { value: name } });
}
const btn = (name: string | RegExp) => screen.getByRole("button", { name });

let consoleSpies: Array<ReturnType<typeof vi.spyOn>> = [];
beforeEach(() => {
  consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m));
});
afterEach(() => {
  consoleSpies.forEach((s) => s.mockRestore());
  vi.unstubAllGlobals();
});

describe("W3 review rules (desktop)", () => {
  it("focuses the pending rule the model rated lowest, lists every rule one at a time, and offers no bulk approval", async () => {
    mount(fake(base()));
    const card = await screen.findByRole("region", { name: /S-3/ });
    expect(within(card).getByText("Synthetic rule S-3")).toBeInTheDocument();
    expect(within(card).getByText(/AI's own rating: 0\.2 \(the model's own rating, not measured accuracy/)).toBeInTheDocument();
    expect(screen.getByText("2 of 4 decided")).toBeInTheDocument();
    const queue = screen.getByRole("list", { name: "Rule queue" });
    expect(within(queue).getAllByRole("listitem").map((li) => li.querySelector("[data-rule-id]")?.getAttribute("data-rule-id"))).toEqual(["S-3", "S-2", "S-1", "S-4"]);
    expect(screen.queryByRole("button", { name: /approve all|bulk/i })).toBeNull();
    expect(screen.queryByText(/\b(low|medium|high)\b/)).toBeNull();
  });

  it("ticks the queue box of an approved or edited rule only; a rejected rule keeps an empty box (W3c R-22, F5r)", async () => {
    mount(fake(base({}, [rule("S-1", "approved"), rule("S-2", "pending"), rule("S-3", "rejected"), rule("S-4", "edited")])));
    const queue = await screen.findByRole("list", { name: "Rule queue" });
    const box = (id: string) => queue.querySelector(`[data-rule-id="${id}"] .wb-qbox`);
    expect(box("S-1")?.querySelector("svg")).not.toBeNull();
    expect(box("S-4")?.querySelector("svg")).not.toBeNull();
    expect(box("S-3")?.querySelector("svg")).toBeNull();
  });
  it("keeps Approve, Edit, Reject and Commit disabled until a valid reviewer is entered, says why, and never stores, logs or links the name", async () => {
    const t = fake(base());
    mount(t);
    await screen.findByRole("region", { name: /S-3/ });
    for (const n of ["Approve", "Edit", "Reject"]) expect(btn(n)).toBeDisabled();
    expect(btn(/Commit rules v1\.0\.0/)).toBeDisabled();
    const why = screen.getAllByText("Enter your name as reviewer to decide rules.")[0];
    expect(btn("Approve").getAttribute("aria-describedby") ?? "").toContain(why.id);
    await signIn("  Ana  ");
    expect(btn("Edit")).toBeEnabled();
    expect(btn("Reject")).toBeEnabled();
    expect(btn("Approve")).toBeDisabled(); // the drawn Read check comes first
    fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
    expect(btn("Approve")).toBeEnabled();
    expect(btn(/Commit rules/)).toBeDisabled(); // 2 rules still pending
    expect(screen.getByText("2 rules undecided: S-3, S-2")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reviewer name"), { target: { value: "x".repeat(81) } });
    expect(btn("Edit")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reviewer name"), { target: { value: "Ana" } });
    const blob = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + document.cookie + screen.getByTestId("where").textContent;
    expect(blob).not.toContain("Ana");
    for (const s of consoleSpies) expect(s).not.toHaveBeenCalled();
  });

  it("approves one rule with base_hash from GET /draft, then uses the hash of the DraftView the PATCH returned", async () => {
    const after = draft([rule("S-1", "approved"), rule("S-2", "pending", { confidence: 0.7 }), rule("S-3", "approved", { confidence: 0.2, evidence_quote: null }), rule("S-4", "edited")], H2);
    const t = fake(base({ [`PATCH ${RULE}`]: ok(after) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
    fireEvent.click(btn("Approve"));
    await screen.findByRole("region", { name: /S-2/ });
    fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
    fireEvent.click(btn("Approve"));
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    expect(writes(t).map((c) => [c.path, c.body])).toEqual([
      ["/api/projects/p1/draft/rules/S-3", { action: "approve", base_hash: H1, reviewer: "Ana" }],
      ["/api/projects/p1/draft/rules/S-2", { action: "approve", base_hash: H2, reviewer: "Ana" }],
    ]);
  });

  it("reloads GET /draft on a 409 draft_changed and shows the API message", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: { status: 409, body: { code: "draft_changed", reason: "Someone changed the draft since you loaded it; reload and try again.", items: [] } } }));
    mount(t);
    await signIn();
    fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
    const before = gets(t, `${P}/draft`);
    fireEvent.click(btn("Approve"));
    expect(await screen.findByText("Someone changed the draft since you loaded it; reload and try again.")).toBeInTheDocument();
    await waitFor(() => expect(gets(t, `${P}/draft`)).toBe(before + 1));
  });

  it("W3d: a modal reject dialog; Reject stays disabled until a reason is chosen (and a note for Other); sends the label", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(RULES, H2)) }));
    mount(t);
    await signIn("Ana");
    const opener = btn("Reject");
    opener.focus();
    fireEvent.click(opener);
    const dialog = await screen.findByRole("dialog", { name: "Reject S-3?" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    const send = within(dialog).getByRole("button", { name: "Reject S-3" });
    expect(send).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Other (write a note)" }));
    expect(send).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox", { name: /note/i }), { target: { value: "Repealed in 2025." } });
    expect(send).toBeEnabled();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Wrong value" }));
    fireEvent.click(send);
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ action: "reject", base_hash: H1, reviewer: "Ana", reason: "Wrong value" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("dialogs trap focus, close on Escape and return focus to the opener", async () => {
    mount(fake(base()));
    await signIn();
    const opener = btn("Reject");
    opener.focus();
    fireEvent.click(opener);
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
    const focusables = [...dialog.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled]), textarea:not([disabled])")];
    focusables[focusables.length - 1].focus();
    fireEvent.keyDown(document.activeElement as Element, { key: "Tab" });
    expect(document.activeElement).toBe(focusables[0]);
    fireEvent.keyDown(document.activeElement as Element, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(focusables[focusables.length - 1]);
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(opener);
  });

  it("W3e: shows the diff, the field is read-only, the reason note is marked not sent; Save sends only action, base_hash, reviewer, value, unit", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(RULES.map((r) => (r.id === "S-3" ? { ...r, status: "edited", value: 3 } : r)), H2)) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(btn("Edit"));
    const dialog = await screen.findByRole("dialog", { name: "Edit S-3 · field_s_3" });
    const field = within(dialog).getByLabelText("Field");
    expect(field).toHaveAttribute("readonly");
    expect(field).toHaveValue("field_s_3");
    fireEvent.change(within(dialog).getByLabelText("Value"), { target: { value: "3" } });
    expect(within(dialog).getByText("− value: 6 stories")).toBeInTheDocument();
    expect(within(dialog).getByText("+ value: 3 stories")).toBeInTheDocument();
    expect(within(dialog).getByText(/not sent/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText(/Why you changed it/), { target: { value: "The clause says 3." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ action: "edit", base_hash: H1, reviewer: "Ana", value: 3, unit: "stories" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(JSON.stringify(writes(t)[0].body)).not.toContain("The clause says 3.");
  });

  it("shows a 422 from an edit inline in the dialog", async () => {
    mount(fake(base({ [`PATCH ${RULE}`]: { status: 422, body: { code: "wrong_type", reason: "Rule S-3 does not fit field field_s_3.", items: ["value: must be a number"] } } })));
    await signIn();
    fireEvent.click(btn("Edit"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Value"), { target: { value: "tall" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
    expect(await within(dialog).findByText("Rule S-3 does not fit field field_s_3.")).toBeInTheDocument();
    expect(within(dialog).getByText("value: must be a number")).toBeInTheDocument();
  });
});

describe("422 field errors inline", () => {
  it("shows a body.reviewer 422 under the reviewer field and a body.value 422 under the Value input", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: { status: 422, body: { code: "bad_request", reason: "The request is not valid.", items: ["body.reviewer: Value error, may not hold control characters", "body.value: Input should be a valid number"] } } }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(btn("Edit"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
    const valueErr = await within(dialog).findByText("Input should be a valid number");
    expect(within(dialog).getByLabelText("Value").getAttribute("aria-describedby")).toBe(valueErr.id);
    expect(within(dialog).queryAllByText(/body\.value/)).toHaveLength(0);
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" });
    const reviewerErr = await screen.findByText("Value error, may not hold control characters");
    expect(screen.getByLabelText("Reviewer name").getAttribute("aria-describedby")).toBe(reviewerErr.id);
  });
});

describe("W3c commit rules version", () => {
  const decided = [rule("S-1", "approved"), rule("S-2", "approved"), rule("S-3", "rejected"), rule("S-4", "edited")];
  async function openCommit(t: Transport, title: string) {
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("button", { name: `Commit rules v${title}` }));
    return screen.findByRole("dialog", { name: `Commit rules v${title}` });
  }

  it("proposes 1.0.0 when nothing is committed; totals come from the draft counts; posts the exact body", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 201, body: version("1.0.0") } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    const totals = within(dialog).getByRole("list", { name: "Decisions" });
    expect(within(totals).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["2approved", "1edited", "1rejected", "0undecided"]);
    const commit = within(dialog).getByRole("button", { name: "Commit v1.0.0" });
    expect(commit).toBeDisabled(); // the note is required (1 to 500)
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "First reviewed version." } });
    fireEvent.click(commit);
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ version: "1.0.0", note: "First reviewed version.", reviewer: "Ana", base_hash: H1 });
    expect(await screen.findByText("Committed rules v1.0.0.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("proposes the next minor of the highest committed version", async () => {
    await openCommit(fake(base({ [`GET ${P}/rules`]: ok([version("1.2.0"), version("1.10.1")]) }, decided)), "1.11.0");
  });

  it("keeps the dialog open with the API message on 409 version_exists", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 409, body: { code: "version_exists", reason: "Version 1.0.0 is already committed; pick a higher version.", items: [] } } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "n" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    expect(await within(dialog).findByText("Version 1.0.0 is already committed; pick a higher version.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows a 422 field error inline under the note", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 422, body: { code: "bad_request", reason: "The request is not valid.", items: ["body.note: Value error, must be 1 to 500 characters"] } } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    const note = within(dialog).getByLabelText("Changelog note");
    fireEvent.change(note, { target: { value: " " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    const err = await within(dialog).findByText("Value error, must be 1 to 500 characters");
    expect(note.getAttribute("aria-describedby") ?? "").toContain(err.id);
  });

  it("lists the pending rule ids of a 409 rules_pending as links that focus the rule", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 409, body: { code: "rules_pending", reason: "1 rules are still pending review.", items: ["rule S-2 is pending review"] } } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "n" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    expect(await screen.findByText("1 rules are still pending review.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "S-2" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByRole("region", { name: /S-2/ })).toBeInTheDocument();
  });

  it("reloads GET /draft and shows the API message on 409 draft_changed at commit", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 409, body: { code: "draft_changed", reason: "Someone changed the draft since you loaded it; reload and try again.", items: [] } } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    const before = gets(t, `${P}/draft`);
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "n" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    expect(await screen.findByText("Someone changed the draft since you loaded it; reload and try again.")).toBeInTheDocument();
    await waitFor(() => expect(gets(t, `${P}/draft`)).toBe(before + 1));
  });

  it("shows a 5xx on commit in the dialog (state without a frame)", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 500, body: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } } }, decided));
    const dialog = await openCommit(t, "1.0.0");
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "n" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Something went wrong on the server; the log has details.");
  });
});

describe("review states without a frame", () => {
  it("pending: aria-busy while the API answers", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    const t = fake(base());
    const send = t.send.bind(t);
    t.send = async (req) => {
      await gate;
      return send(req);
    };
    mount(t);
    expect(document.querySelector("[aria-busy='true']")).not.toBeNull();
    await act(async () => release());
    await screen.findByRole("region", { name: /S-3/ });
  });
  it("empty draft: the vocab string when there is no draft yet", async () => {
    mount(fake(base({ [`GET ${P}/draft`]: { status: 404, body: { code: "no_draft", reason: "This project has no draft yet.", items: [] } } })));
    expect(await screen.findByText("No draft yet. Add the bill, then draft rules with AI.")).toBeInTheDocument();
  });
  it("every rule decided: the empty string in place of the focused card, Commit offered", async () => {
    mount(fake(base({}, [rule("S-1", "approved")])));
    expect(await screen.findByText("Every rule is decided.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Commit rules v1\.0\.0/ })).toBeInTheDocument();
  });
  it("500 on load: the error state with the API detail", async () => {
    mount(fake(base({ [`GET ${P}/draft`]: { status: 500, body: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } } })));
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on the server; the log has details.");
  });
});

describe("M8 review one rule (phone)", () => {
  it("offers Commit on the phone once every rule is decided (1.4.10: same action as the desktop bar)", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
    mount(fake(base({}, [rule("S-1", "approved")])));
    expect(await screen.findByText("Every rule is decided.")).toBeInTheDocument();
    expect(btn("Commit rules v1.0.0")).toBeDisabled();
    await signIn("Ana");
    fireEvent.click(btn("Commit rules v1.0.0"));
    expect(await screen.findByRole("dialog", { name: "Commit rules v1.0.0" })).toBeInTheDocument();
  });
  beforeEach(() => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
  });
  it("shows the clause, the rule, the numeric rating with its gloss, and approves one rule after the reviewer and Read", async () => {
    const two = [rule("S-1", "approved"), rule("S-2", "pending", { confidence: 0.2 })];
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(two, H2)) }, two));
    mount(t);
    expect(await screen.findByText("S-2 · field_s_2")).toBeInTheDocument();
    expect(screen.getByText("SB 7, lines 3 to 4")).toBeInTheDocument();
    expect(screen.getByText(/AI's own rating: 0\.2 \(the model's own rating, not measured accuracy/)).toBeInTheDocument();
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(btn("Approve")).toBeDisabled();
    await signIn("Ana");
    fireEvent.click(screen.getByRole("checkbox", { name: /I have read the clause/ }));
    fireEvent.click(btn("Approve"));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ action: "approve", base_hash: H1, reviewer: "Ana" });
  });
});

// F5r WP-C (WCAG 1.4.10, decision "1.4.10 menus" 2026-11-08): the phone review keeps the Figma top bar, and its bill chip is the
// disclosure button of the workbench sidebar, so the project switcher and the section links the desktop sidebar offers stay reachable
// by keyboard at 320 px under the same role and name. Escape closes it and returns focus to the chip.
describe("M8 phone sidebar disclosure (1.4.10)", () => {
  const phoneMedia = (on: boolean) => vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
  // jsdom has no layout, so the parts of a name drawn as separate boxes join without a space (Chromium adds one): \s* between them.
  const SIDE: Array<[string, RegExp]> = [["button", /^Project\s*Synthetic p1$/], ["link", /^Project tasks$/], ["link", /^Bill$/], ["link", /^Draft rules \(AI\)$/], ["link", /^Review rules\s*2 left$/], ["link", /^Check and run$/], ["link", /^Results\s*1 runs$/]];
  const sideNames = (root: HTMLElement) => SIDE.filter(([role, name]) => within(root).queryAllByRole(role, { name }).length === 1).map(([role, name]) => `${role} ${name.source}`);
  const runs = [{ run_id: "0418", started_at: "2000-01-05T00:00:00Z" }];

  it("opens with Enter on the chip, names every sidebar control as the desktop does, and closes on Escape back to the chip", async () => {
    phoneMedia(false);
    const desk = mount(fake(base({ [`GET ${P}/runs`]: ok(runs) })));
    const aside = await screen.findByRole("complementary");
    await within(aside).findByRole("link", { name: /Review rules/ });
    const want = sideNames(aside);
    expect(want).toEqual(SIDE.map(([r, n]) => `${r} ${n.source}`));
    desk.unmount();

    phoneMedia(true);
    mount(fake(base({ [`GET ${P}/runs`]: ok(runs) })));
    const chip = await screen.findByRole("button", { name: "SB 7" });
    expect(chip).toHaveAttribute("aria-expanded", "false");
    const panelId = chip.getAttribute("aria-controls");
    expect(panelId).toBeTruthy();
    expect(document.getElementById(panelId!)).toBeNull();
    chip.focus();
    fireEvent.keyDown(chip, { key: "Enter" });
    fireEvent.click(chip); // a native button turns Enter into a click
    expect(chip).toHaveAttribute("aria-expanded", "true");
    const panel = document.getElementById(panelId!)!;
    expect(panel).toBeInTheDocument();
    expect(sideNames(panel)).toEqual(want);

    within(panel).getByRole("link", { name: "Bill" }).focus();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(chip).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById(panelId!)).toBeNull();
    expect(chip).toHaveFocus();
  });
});

// F5r WP-C run 3 (WCAG 1.4.10, ruling "F5 w3 on phone" option (a), 2026-11-08): the M8 page heading "Review rules" is the disclosure
// button of the desktop review controls (review bar commit, the rule queue with the focused rule's Read, Approve, Edit, Reject), so at
// 320 px every W3 control stays reachable by keyboard under the same role and name. Closed it draws nothing new; Escape returns focus.
describe("M8 phone review disclosure (1.4.10)", () => {
  const phoneMedia = (on: boolean) => vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
  const norm = (s: string | null | undefined) => (s ?? "").replace(/\s+/g, " ").trim();
  const nameOf = (el: HTMLElement): string => {
    const role = el instanceof HTMLInputElement ? (el.type === "checkbox" ? "checkbox" : "textbox") : "button";
    const label = el.getAttribute("aria-label") ?? (el instanceof HTMLInputElement ? el.labels?.[0]?.textContent : el.textContent);
    return `${role} ${norm(label)}`;
  };
  const controls = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>("button, input")].map(nameOf).sort();

  it("opens with Enter on the heading button, offers the desktop review controls under the same names, and closes on Escape", async () => {
    phoneMedia(false);
    const desk = mount(fake(base()));
    const queue = await screen.findByRole("list", { name: "Rule queue" });
    const bar = screen.getByRole("region", { name: "Review rules" });
    const want = [...controls(queue), ...controls(bar).filter((n) => n.startsWith("button Commit"))].sort();
    expect(want).toContain("button Commit rules v1.0.0");
    // jsdom joins the label's two boxes without a space (Chromium: "Read · clears ..."): \s* between them.
    expect(want.some((n) => /^checkbox Read\s*· clears if the bill text or this rule changes$/.test(n))).toBe(true);
    desk.unmount();

    phoneMedia(true);
    mount(fake(base()));
    const head = await screen.findByRole("button", { name: "Review rules" });
    expect(head.closest("h1")).not.toBeNull();
    expect(head).toHaveAttribute("aria-expanded", "false");
    const panelId = head.getAttribute("aria-controls");
    expect(panelId).toBeTruthy();
    expect(document.getElementById(panelId!)).toBeNull();
    head.focus();
    fireEvent.keyDown(head, { key: "Enter" });
    fireEvent.click(head); // a native button turns Enter into a click
    expect(head).toHaveAttribute("aria-expanded", "true");
    const panel = document.getElementById(panelId!)!;
    expect(controls(panel)).toEqual(want);
    // No id twice while both the phone card and the panel's focused rule show the same rule.
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.filter((x, i) => ids.indexOf(x) !== i)).toEqual([]);

    within(panel).getByRole("button", { name: /^Commit rules/ }).focus();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(head).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById(panelId!)).toBeNull();
    expect(head).toHaveFocus();
  });

  it("acts on the same state: a queue row in the panel focuses that rule on the phone card", async () => {
    phoneMedia(true);
    mount(fake(base()));
    expect(await screen.findByText("S-3 · field_s_3")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review rules" }));
    const panel = document.getElementById(screen.getByRole("button", { name: "Review rules" }).getAttribute("aria-controls")!)!;
    fireEvent.click(within(panel).getByRole("button", { name: /^S-2\s*Synthetic rule S-2/ }));
    expect(await screen.findByText("S-2 · field_s_2")).toBeInTheDocument();
  });
});

// Session F5 (WP3): the WP2 checker's test gaps A to D. Each test was proved red on its planted defect, then the plant was reverted.
describe("WP2 checker gaps (WP3)", () => {
  const editedS3 = (hash = H2) => draft(RULES.map((r) => (r.id === "S-3" ? { ...r, status: "edited", value: 3 } : r)), hash);
  async function saveEdit(t: Transport & { calls: WbRequest[] }) {
    mount(t);
    await signIn("Ana");
    fireEvent.click(btn("Edit"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Value"), { target: { value: "3" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }

  it("A: Save edit sends exactly one write, and no automatic approve follows it", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(editedS3()) }));
    await saveEdit(t);
    await act(() => new Promise((r) => setTimeout(r, 200)));
    expect(writes(t)).toHaveLength(1);
    expect((writes(t)[0].body as { action: string }).action).toBe("edit");
  });

  it("B: after an edit the rule shows the Edited chip, never Approved", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(editedS3()) }));
    await saveEdit(t);
    const row = await waitFor(() => {
      const el = screen.getByRole("list", { name: "Rule queue" }).querySelector<HTMLElement>('[data-rule-id="S-3"]');
      if (!el) throw new Error("no S-3 row");
      return el;
    });
    expect(within(row).getByText("Edited")).toBeInTheDocument();
    expect(within(row).queryByText(/^Approved/)).toBeNull();
  });

  it("C: desktop, every rule decided and no reviewer name: Commit stays disabled", async () => {
    mount(fake(base({}, [rule("S-1", "approved"), rule("S-2", "rejected")])));
    const commit = await screen.findByRole("button", { name: "Commit rules v1.0.0" });
    expect(commit).toBeDisabled();
    await signIn("Ana");
    expect(commit).toBeEnabled();
  });

  describe("D: writes after a PATCH carry the base_hash the PATCH returned", () => {
    const afterApprove = draft([rule("S-1", "approved"), rule("S-2", "pending", { confidence: 0.7 }), rule("S-3", "approved", { confidence: 0.2, evidence_quote: null }), rule("S-4", "edited")], H2);
    async function approveFirst(t: Transport & { calls: WbRequest[] }) {
      mount(t);
      await signIn("Ana");
      fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
      fireEvent.click(btn("Approve"));
      await screen.findByRole("region", { name: /S-2/ });
      await waitFor(() => expect(btn("Reject")).toBeEnabled());
    }

    it("reject", async () => {
      const t = fake(base({ [`PATCH ${RULE}`]: (req) => ok((req.body as { action: string }).action === "approve" ? afterApprove : draft(RULES, H1)) }));
      await approveFirst(t);
      fireEvent.click(btn("Reject"));
      const dialog = await screen.findByRole("dialog");
      fireEvent.click(within(dialog).getByRole("radio", { name: "Wrong value" }));
      fireEvent.click(within(dialog).getByRole("button", { name: /^Reject S-2/ }));
      await waitFor(() => expect(writes(t)).toHaveLength(2));
      expect(writes(t)[1].body).toMatchObject({ action: "reject", base_hash: H2 });
    });

    it("edit", async () => {
      const t = fake(base({ [`PATCH ${RULE}`]: (req) => ok((req.body as { action: string }).action === "approve" ? afterApprove : draft(RULES, H1)) }));
      await approveFirst(t);
      fireEvent.click(btn("Edit"));
      const dialog = await screen.findByRole("dialog");
      fireEvent.change(within(dialog).getByLabelText("Value"), { target: { value: "4" } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
      await waitFor(() => expect(writes(t)).toHaveLength(2));
      expect(writes(t)[1].body).toMatchObject({ action: "edit", base_hash: H2 });
    });

    it("commit", async () => {
      const one = [rule("S-1", "approved"), rule("S-2", "pending")];
      const done = draft([rule("S-1", "approved"), rule("S-2", "approved")], H2);
      const t = fake(base({ [`PATCH ${RULE}`]: ok(done), [`POST ${P}/rules/commit`]: { status: 201, body: version("1.0.0") } }, one));
      mount(t);
      await signIn("Ana");
      fireEvent.click(screen.getByRole("checkbox", { name: /Read/ }));
      fireEvent.click(btn("Approve"));
      const open = await screen.findByRole("button", { name: "Commit rules v1.0.0" });
      await waitFor(() => expect(open).toBeEnabled());
      fireEvent.click(open);
      const dialog = await screen.findByRole("dialog", { name: "Commit rules v1.0.0" });
      fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "Synthetic note." } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
      await waitFor(() => expect(writes(t)).toHaveLength(2));
      expect(writes(t)[1].body).toMatchObject({ base_hash: H2 });
    });
  });
});

describe("lead walk 2026-11-23: the whole bill beside the queue", () => {
  const LINES = { sha256: H1, lines: [{ number: 1, text: "Synthetic line one." }, { number: 2, text: "Synthetic line two." }, { number: 3, text: "The rule says a synthetic" }, { number: 4, text: "quote here." }, { number: 5, text: "Synthetic line five." }] };

  it("shows every bill line, marks the focused rule's lines and its exact quote, and a rule tag focuses that rule", async () => {
    mount(fake(base({ [`GET ${P}/bill/lines`]: ok(LINES) })));
    const reader = await screen.findByLabelText(/^Full text of /);
    expect(await within(reader).findByText("Synthetic line one.")).toBeInTheDocument();
    expect(within(reader).getByText("Synthetic line five.")).toBeInTheDocument();
    // A tag at the cited lines focuses that rule (S-2 carries a quote; the queue may open on another rule).
    fireEvent.click(within(reader).getByRole("button", { name: "Review S-2" }));
    await waitFor(() => expect(within(reader).getByRole("button", { name: "Review S-2" }).className).toContain("cur"));
    await waitFor(() => expect([...reader.querySelectorAll("mark")].map((m) => m.textContent).join(" ")).toBe("a synthetic quote"));
    expect(reader.querySelector('[data-line="3"]')?.className).toContain(" on");
    expect(reader.querySelector('[data-line="1"]')?.className).not.toContain(" on");
  });

  it("falls back to the quote alone when the bill lines cannot be read", async () => {
    mount(fake(base()));
    expect(await screen.findByLabelText("§ 1(a)")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByLabelText(/^Full text of /)).toBeNull());
    expect(screen.getByLabelText("§ 1(a)")).toBeInTheDocument();
  });
});
