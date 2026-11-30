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
// Team lead 2026-11-29: the desktop page is the review by question; the one-scroll card list stays the phone layout, so the card,
// key and tab tests below run at phone width (asPhone), and "Review by question (desktop)" tests the new page.
const asPhone = (): void => void vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
const phoneBlock = (): void => {
  beforeEach(asPhone);
  afterEach(() => vi.unstubAllGlobals());
};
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
// Team lead 2026-11-23: no Approve button live; a rule is approved by default unless rejected or edited, so these tests decide by Reject.
async function rejectFocused(id = "S-3"): Promise<void> {
  fireEvent.click(btn(`Reject ${id}`));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("radio", { name: "Wrong value" }));
  fireEvent.click(within(dialog).getByRole("button", { name: /^Reject S-/ }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
}

let consoleSpies: Array<ReturnType<typeof vi.spyOn>> = [];
beforeEach(() => {
  consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m));
});
afterEach(() => {
  consoleSpies.forEach((s) => s.mockRestore());
  vi.unstubAllGlobals();
});

describe("W3 review rules (desktop)", () => {
  phoneBlock();
  it("keeps Edit, Reject and Commit disabled until a valid reviewer is entered, has no Read box or Approve button, and never stores the name", async () => {
    const t = fake(base());
    mount(t);
    await screen.findByRole("article", { name: /S-3/ });
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: /Read/ })).toBeNull();
    for (const n of ["Edit S-3", "Reject S-3"]) expect(btn(n)).toBeDisabled();
    expect(btn(/Commit rules v1\.0\.0/)).toBeDisabled();
    const why = screen.getAllByText("Enter your name as reviewer to decide rules.")[0];
    expect(btn("Reject S-3").getAttribute("aria-describedby") ?? "").toContain(why.id);
    await signIn("  Ana  ");
    expect(btn("Edit S-3")).toBeEnabled();
    expect(btn("Reject S-3")).toBeEnabled();
    expect(btn(/Commit rules/)).toBeEnabled(); // the 2 pending rules are approved by default at commit
    expect(screen.getByText("approved by default").textContent).toBe("2 approved by default");
    fireEvent.change(screen.getByLabelText("Reviewer name"), { target: { value: "x".repeat(81) } });
    expect(btn("Edit S-3")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reviewer name"), { target: { value: "Ana" } });
    const blob = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + document.cookie + screen.getByTestId("where").textContent;
    expect(blob).not.toContain("Ana");
    for (const s of consoleSpies) expect(s).not.toHaveBeenCalled();
  });

  it("rejects one rule with base_hash from GET /draft, then uses the hash of the DraftView the PATCH returned", async () => {
    const after = draft([rule("S-1", "approved"), rule("S-2", "pending", { confidence: 0.7 }), rule("S-3", "rejected", { confidence: 0.2, evidence_quote: null }), rule("S-4", "edited")], H2);
    const t = fake(base({ [`PATCH ${RULE}`]: ok(after) }));
    mount(t);
    await signIn("Ana");
    await rejectFocused();
    await screen.findByRole("article", { name: /S-2/ });
    await rejectFocused("S-2");
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    expect(writes(t).map((c) => [c.path, c.body])).toEqual([
      ["/api/projects/p1/draft/rules/S-3", { action: "reject", base_hash: H1, reviewer: "Ana", reason: "Wrong value" }],
      ["/api/projects/p1/draft/rules/S-2", { action: "reject", base_hash: H2, reviewer: "Ana", reason: "Wrong value" }],
    ]);
  });

  it("reloads GET /draft on a 409 draft_changed and shows the API message", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: { status: 409, body: { code: "draft_changed", reason: "Someone changed the draft since you loaded it; reload and try again.", items: [] } } }));
    mount(t);
    await signIn();
    const before = gets(t, `${P}/draft`);
    fireEvent.click(btn("Reject S-3"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "Wrong value" }));
    fireEvent.click(within(dialog).getByRole("button", { name: /^Reject S-/ }));
    expect(await screen.findByText("Someone changed the draft since you loaded it; reload and try again.")).toBeInTheDocument();
    await waitFor(() => expect(gets(t, `${P}/draft`)).toBe(before + 1));
  });

  it("W3d: a modal reject dialog; Reject stays disabled until a reason is chosen (and a note for Other); sends the label", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(RULES, H2)) }));
    mount(t);
    await signIn("Ana");
    const opener = btn("Reject S-3");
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
    const opener = btn("Reject S-3");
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

  it("W3e: shows the diff, the field is read-only; Save sends action, base_hash, reviewer, value, unit and the reason", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(RULES.map((r) => (r.id === "S-3" ? { ...r, status: "edited", value: 3 } : r)), H2)) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(btn("Edit S-3"));
    const dialog = await screen.findByRole("dialog", { name: "Edit S-3 · field_s_3" });
    const field = within(dialog).getByLabelText("Field");
    expect(field).toHaveAttribute("readonly");
    expect(field).toHaveValue("field_s_3");
    fireEvent.change(within(dialog).getByLabelText("Value"), { target: { value: "3" } });
    expect(within(dialog).getByText("− value: 6 stories")).toBeInTheDocument();
    expect(within(dialog).getByText("+ value: 3 stories")).toBeInTheDocument();
    // Fix round 1 (BUG-25 (5)): the reason is sent with the edit; the dialog no longer says it is not sent.
    expect(within(dialog).queryByText(/not sent/)).toBeNull();
    fireEvent.change(within(dialog).getByLabelText(/Why you changed it/), { target: { value: "The clause says 3." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save edit" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ action: "edit", base_hash: H1, reviewer: "Ana", value: 3, unit: "stories", reason: "The clause says 3." });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("shows a 422 from an edit inline in the dialog", async () => {
    mount(fake(base({ [`PATCH ${RULE}`]: { status: 422, body: { code: "wrong_type", reason: "Rule S-3 does not fit field field_s_3.", items: ["value: must be a number"] } } })));
    await signIn();
    fireEvent.click(btn("Edit S-3"));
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
    fireEvent.click(btn("Edit S-3"));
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
  phoneBlock();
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
    expect(within(totals).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["2approved", "1edited", "1rejected", "0approved by default (no action taken)"]);
    const commit = within(dialog).getByRole("button", { name: "Commit v1.0.0" });
    expect(commit).toBeDisabled(); // the note is required (1 to 500)
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "First reviewed version." } });
    fireEvent.click(commit);
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ version: "1.0.0", note: "First reviewed version.", reviewer: "Ana", base_hash: H1, approve_pending: false });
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
    expect(await screen.findByRole("article", { name: /S-2/ })).toBeInTheDocument();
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
  phoneBlock();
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
    await screen.findByRole("article", { name: /S-3/ });
  });
  it("empty draft: the vocab string when there is no draft yet", async () => {
    mount(fake(base({ [`GET ${P}/draft`]: { status: 404, body: { code: "no_draft", reason: "This project has no draft yet.", items: [] } } })));
    expect(await screen.findByText("No draft yet. Add the bill, then draft rules with AI.")).toBeInTheDocument();
  });
  it("every rule decided: the empty string in place of the focused card, Commit offered", async () => {
    mount(fake(base({}, [rule("S-1", "approved")])));
    expect(await screen.findByRole("article", { name: /S-1/ })).toBeInTheDocument();
    expect(screen.getByText("approved by default").textContent).toBe("0 approved by default");
    expect(screen.getByRole("button", { name: /Commit rules v1\.0\.0/ })).toBeInTheDocument();
  });
  it("500 on load: the error state with the API detail", async () => {
    mount(fake(base({ [`GET ${P}/draft`]: { status: 500, body: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } } })));
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on the server; the log has details.");
  });
});


// F5r WP-C (WCAG 1.4.10, decision "1.4.10 menus" 2026-11-08): the phone review keeps the Figma top bar, and its bill chip is the
// disclosure button of the workbench sidebar, so the project switcher and the section links the desktop sidebar offers stay reachable
// by keyboard at 320 px under the same role and name. Escape closes it and returns focus to the chip.
describe("M8 phone sidebar disclosure (1.4.10)", () => {
  const phoneMedia = (on: boolean) => vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("max-width"), media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
  // jsdom has no layout, so the parts of a name drawn as separate boxes join without a space (Chromium adds one): \s* between them.
  const SIDE: Array<[string, RegExp]> = [["button", /^Project\s*Synthetic p1$/], ["link", /^Project tasks$/], ["link", /^Bill$/], ["link", /^Draft rules \(AI\)$/], ["link", /^Review rules\s*2 not reviewed$/], ["link", /^Check and run$/], ["link", /^Results\s*1 runs$/]];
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

// Session F5 (WP3): the WP2 checker's test gaps A to D. Each test was proved red on its planted defect, then the plant was reverted.
describe("WP2 checker gaps (WP3)", () => {
  phoneBlock();
  const editedS3 = (hash = H2) => draft(RULES.map((r) => (r.id === "S-3" ? { ...r, status: "edited", value: 3 } : r)), hash);
  async function saveEdit(t: Transport & { calls: WbRequest[] }) {
    mount(t);
    await signIn("Ana");
    fireEvent.click(btn("Edit S-3"));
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
      const el = screen.getByRole("article", { name: /S-3/ });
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
      await rejectFocused();
      await screen.findByRole("article", { name: /S-2/ });
      await waitFor(() => expect(btn("Reject S-2")).toBeEnabled());
    }

    it("reject", async () => {
      const t = fake(base({ [`PATCH ${RULE}`]: (() => { let n = 0; return () => ok(n++ === 0 ? afterApprove : draft(RULES, H1)); })() }));
      await approveFirst(t);
      fireEvent.click(btn("Reject S-2"));
      const dialog = await screen.findByRole("dialog");
      fireEvent.click(within(dialog).getByRole("radio", { name: "Wrong value" }));
      fireEvent.click(within(dialog).getByRole("button", { name: /^Reject S-2/ }));
      await waitFor(() => expect(writes(t)).toHaveLength(2));
      expect(writes(t)[1].body).toMatchObject({ action: "reject", base_hash: H2 });
    });

    it("edit", async () => {
      const t = fake(base({ [`PATCH ${RULE}`]: (() => { let n = 0; return () => ok(n++ === 0 ? afterApprove : draft(RULES, H1)); })() }));
      await approveFirst(t);
      fireEvent.click(btn("Edit S-2"));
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
      await rejectFocused("S-2");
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


describe("team lead 2026-11-23: one scroll through the bill and every rule, approved by default", () => {
  phoneBlock();
  const LINES = { sha256: H1, lines: [{ number: 1, text: "Synthetic line one." }, { number: 3, text: "The rule says a synthetic" }, { number: 4, text: "quote here." }, { number: 9, text: "Synthetic line nine." }] };
  const ordered = [rule("S-9", "pending", { citation: { clause: "1(c)", line_start: 9, line_end: 9 }, evidence_quote: "Synthetic line nine" }), rule("S-1", "pending"), rule("S-2", "rejected", { note: "reviewer rejected: Wrong value" }), rule("S-3", "edited")];

  it("shows every rule as a card in bill order with its status, value and quote; no Approve and no Read box", async () => {
    mount(fake(base({ [`GET ${P}/bill/lines`]: ok(LINES) }, ordered)));
    const list = await screen.findByLabelText("Rules, in bill order");
    expect([...list.querySelectorAll("article")].map((a) => a.getAttribute("data-rule"))).toEqual(["S-1", "S-2", "S-3", "S-9"]);
    expect(within(screen.getByRole("article", { name: /S-1/ })).getByText("Approved by default")).toBeInTheDocument();
    expect(within(screen.getByRole("article", { name: /S-2/ })).getByText("Rejected: Wrong value")).toBeInTheDocument();
    expect(within(screen.getByRole("article", { name: /S-3/ })).getByText("Edited")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("four tabs: Rules found in the bill, Approved and Rejected keep their rules (no conflict: no question asked)", async () => {
    mount(fake(base({ [`GET ${P}/bill/lines`]: ok(LINES) }, ordered)));
    const list = await screen.findByLabelText("Rules, in bill order");
    const ids = () => [...list.querySelectorAll("article")].map((a) => a.getAttribute("data-rule"));
    expect(screen.getByRole("tab", { name: /^Rules found in the bill/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: /^Approved/ }));
    expect(ids()).toEqual(["S-1", "S-3", "S-9"]);
    fireEvent.click(screen.getByRole("tab", { name: /^Rejected/ }));
    expect(ids()).toEqual(["S-2"]);
    fireEvent.click(screen.getByRole("tab", { name: /^Rules found in the bill/ }));
    expect(ids()).toHaveLength(4);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Restore on a rejected rule sends an approve with the draft hash", async () => {
    const t = fake(base({ [`PATCH ${RULE}`]: ok(draft(ordered, H2)), [`GET ${P}/bill/lines`]: ok(LINES) }, ordered));
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("button", { name: "Restore S-2" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].path).toBe("/api/projects/p1/draft/rules/S-2");
    expect(writes(t)[0].body).toEqual({ action: "approve", base_hash: H1, reviewer: "Ana" });
  });

  it("keys: J moves to the next card and the bill marks its quote; R opens Reject for the current card", async () => {
    mount(fake(base({ [`GET ${P}/bill/lines`]: ok(LINES) }, ordered)));
    await signIn("Ana");
    const list = await screen.findByLabelText("Rules, in bill order");
    const reader = await screen.findByLabelText(/^Full text of /);
    await waitFor(() => expect([...reader.querySelectorAll("mark")].map((m) => m.textContent).join(" ")).toBe("a synthetic quote"));
    expect(screen.getByRole("article", { name: /S-1/ })).toHaveAttribute("aria-current", "true");
    fireEvent.keyDown(list, { key: "j" });
    expect(screen.getByRole("article", { name: /S-2/ })).toHaveAttribute("aria-current", "true");
    fireEvent.keyDown(list, { key: "j" });
    fireEvent.keyDown(list, { key: "r" });
    expect(await screen.findByRole("dialog", { name: "Reject S-3?" })).toBeInTheDocument();
  });

  it("a rule tag in the bill brings its card up and marks its lines", async () => {
    mount(fake(base({ [`GET ${P}/bill/lines`]: ok(LINES) }, ordered)));
    const reader = await screen.findByLabelText(/^Full text of /);
    fireEvent.click(await within(reader).findByRole("button", { name: "Review S-9" }));
    expect(screen.getByRole("article", { name: /S-9/ })).toHaveAttribute("aria-current", "true");
    await waitFor(() => expect(reader.querySelector('[data-line="9"]')?.className).toContain(" on"));
    expect([...reader.querySelectorAll("mark")].map((m) => m.textContent).join(" ")).toBe("Synthetic line nine");
  });

  it("the commit dialog counts the untouched rules as approved by default and sends approve_pending", async () => {
    const t = fake(base({ [`POST ${P}/rules/commit`]: { status: 201, body: version("1.0.0") } }, ordered));
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("button", { name: "Commit rules v1.0.0" }));
    const dialog = await screen.findByRole("dialog", { name: "Commit rules v1.0.0" });
    expect(within(dialog).getByText(/The other 2 rules were approved by default because you took no action on them/)).toBeInTheDocument();
    expect(within(within(dialog).getByRole("list", { name: "Decisions" })).getAllByRole("listitem").at(-1)?.textContent).toBe("2approved by default (no action taken)");
    fireEvent.change(within(dialog).getByLabelText("Changelog note"), { target: { value: "Reviewed." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Commit v1.0.0" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0].body).toEqual({ version: "1.0.0", note: "Reviewed.", reviewer: "Ana", base_hash: H1, approve_pending: true });
  });

  it("shows the quote alone when the bill lines cannot be read", async () => {
    mount(fake(base({}, ordered)));
    await screen.findByLabelText("Rules, in bill order");
    await waitFor(() => expect(screen.queryByLabelText(/^Full text of /)).toBeNull());
    expect(screen.getAllByText(/a synthetic quote/).length).toBeGreaterThan(0);
  });
});

// Lead, step 4 of the extraction proof plan (2026-11-23): the AI extraction check reads GET /compile/log and the draft's conflicts; a
// conflict card's "Keep this value" approves that rule and rejects the other, each PATCH on the hash the previous one returned.
describe("Conflicts tab (team lead 2026-11-29)", () => {
  phoneBlock();
  const rules = [rule("r001", "pending", { field: "height_max_stories", value: 3 }), rule("r002", "pending", { field: "height_max_stories", value: 10 }), rule("r003", "pending")];
  const conflicted = { ...draft(rules), conflicts: [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r001", "r002"], resolved: false }] };
  const log = { status: "ok", provider: "navigator", model: "m", prompt_version: "pieces-v1", pieces: 2, coverage: { rules: 2, none: 72, "not answered": 0 }, not_answered: [] };

  it("opens on Conflicts, shows the conflict as a group of cards, and keeps one value by approve then reject", async () => {
    let n = 0;
    const t = fake(base({ [`GET ${P}/draft`]: ok(conflicted), [`GET ${P}/compile/log`]: ok(log), [`PATCH ${RULE}`]: () => ok({ ...conflicted, hash: (++n === 1 ? H2 : "3".repeat(64)) }) }, rules));
    mount(t);
    const list = await screen.findByLabelText("Conflicts, in bill order");
    expect(screen.getByRole("tab", { name: /^Conflicts/ })).toHaveAttribute("aria-selected", "true");
    expect([...list.querySelectorAll("article")].map((a) => a.getAttribute("data-rule"))).toEqual(["r001", "r002"]);
    const group = within(list).getByRole("group", { name: /Height max stories in 125.01055: 2 different values/ });
    expect(within(group).getAllByText("Conflict: needs your decision")).toHaveLength(2);
    expect(screen.getByText(/2 pieces × 37 questions/)).toBeInTheDocument();
    await signIn();
    fireEvent.click(within(group).getByRole("button", { name: "Keep this value (r002)" }));
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    const [a, b] = writes(t);
    expect([a.path.split("/").pop(), (a.body as { action: string }).action, (a.body as { base_hash: string }).base_hash]).toEqual(["r002", "approve", H1]);
    expect([b.path.split("/").pop(), (b.body as { action: string }).action, (b.body as { base_hash: string }).base_hash]).toEqual(["r001", "reject", H2]);
  });

  // Fix round 1 (2026-11-30, BUG-24/25): a "review" hold on the phone is one rule held for a person, with the reasons in plain words.
  it("a review hold reads as one rule that needs a person, with its reasons; Approve keeps it", async () => {
    const note = "NEEDS REVIEW: polarity: fee_ban is False but the quote says may not or shall not wording";
    const rs = [rule("r033", "pending", { field: "fee_ban", value: false, unit: "", note }), rule("r003", "pending")];
    const d = { ...draft(rs), conflicts: [{ section: "125.01055", field: "fee_ban", narrowing: null, rule_ids: ["r033"], resolved: false, kind: "review" }] };
    const t = fake(base({ [`GET ${P}/draft`]: ok(d), [`PATCH ${RULE}`]: () => ok({ ...d, hash: H2 }) }, rs));
    mount(t);
    const list = await screen.findByLabelText("Conflicts, in bill order");
    const group = within(list).getByRole("group", { name: /Fee ban in 125.01055: needs a person/ });
    expect(group.textContent).toContain("The value may be backwards: fee ban is False (no) but the quote says may not or shall not.");
    expect(group.textContent).not.toMatch(/different values/);
    expect(within(group).queryByRole("button", { name: /Keep this value/ })).toBeNull();
    expect(within(group).getAllByRole("button", { name: /^Approve/ })).toHaveLength(1); // P1 6: one Approve on a held card, not two
    await signIn();
    fireEvent.click(within(group).getByRole("button", { name: "Approve this rule (r033)" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0]).toMatchObject({ path: "/api/projects/p1/draft/rules/r033", body: { action: "approve" } });
  });

  it("leaving Conflicts while one is open asks first with the reasons; Stay keeps the tab, anyway switches", async () => {
    mount(fake(base({ [`GET ${P}/draft`]: ok(conflicted) }, rules)));
    await screen.findByLabelText("Conflicts, in bill order");
    fireEvent.click(screen.getByRole("tab", { name: /^Approved/ }));
    const dialog = await screen.findByRole("dialog", { name: "Check the conflicts first" });
    expect(dialog.textContent).toMatch(/never approved by default/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Stay on Conflicts" }));
    expect(screen.getByRole("tab", { name: /^Conflicts/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: /^Approved/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Show Approved anyway" }));
    expect(screen.getByRole("tab", { name: /^Approved/ })).toHaveAttribute("aria-selected", "true");
    const list = screen.getByLabelText("Rules, in bill order");
    expect([...list.querySelectorAll("article")].map((a) => a.getAttribute("data-rule"))).toEqual(["r003"]);
  });
});

// Team lead 2026-11-29 (Figma "W3 · Review rules by question v3"): the desktop review groups the rules by question; the questions sit
// under Review rules in the sidebar; a conflict offers Combine when two values are halves of one clause; one excerpt per cited clause.
describe("Review by question (desktop)", () => {
  const QLIST = { version: "1", catch_all: "Any other rule?", custom_max: 10, topics: [{ id: "t", name: "T", questions: [
    { id: "height", dimension: "Height", ask: "Does the bill set a height limit?", fields: ["height_max_stories"], cites: [{ source: "s", title: "Synthetic source", url: "https://x.test", item: "item", locator: "p. 1" }], conditions: [] },
    { id: "parking", dimension: "Parking", ask: "Parking?", fields: ["parking_reduction_share"], cites: [], conditions: [] },
  ] }] };
  const LINES = { sha256: H1, lines: Array.from({ length: 20 }, (_, i) => ({ number: i + 1, text: i + 1 === 10 ? "below the highest currently allowed or 3 stories, whichever is higher." : `Synthetic line ${i + 1}.` })) };
  const at = (n: number) => ({ clause: "Section 1, 125.01055(7)(d)1.", line_start: n, line_end: n });
  const rules = [
    rule("r1", "pending", { field: "height_max_stories", op: "at_least", value: 3, citation: at(10), evidence_quote: "3 stories", question: "height" }),
    rule("r2", "pending", { field: "height_max_stories", op: "reference", value: null, reference: "local_max_stories", citation: at(10), evidence_quote: "the highest currently allowed", question: "height" }),
    rule("r3", "pending", { field: "parking_reduction_share", value: 0.15, unit: "ratio", citation: { clause: "Section 2, 166.04151(7)(f)", line_start: 15, line_end: 15 }, evidence_quote: "Synthetic line 15", question: "parking" }),
  ];
  const conflicted = { ...draft(rules), conflicts: [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r1", "r2"], resolved: false, kind: "values" }] };
  const routes = (extra: Record<string, Reply> = {}) => base({ [`GET ${P}/draft`]: ok(conflicted), "GET /api/questions": ok(QLIST), [`GET ${P}/bill/lines`]: ok(LINES), ...extra }, rules);

  it("nests the questions under Review rules, opens the first to decide, and Combine is suggested", async () => {
    mount(fake(routes()));
    const tree = await screen.findByRole("group", { name: "Questions, in the order to work" });
    expect(within(screen.getByRole("complementary", { name: "Workbench" })).getByRole("group", { name: "Questions, in the order to work" })).toBe(tree);
    // Team lead 2026-11-29: the words add up to the rule count (2 rules in conflict make 1 decision), like the squares.
    expect(within(tree).getByRole("button", { name: /^Height: 2 in conflict \(1 decision\)$/ })).toBeInTheDocument();
    expect(within(tree).getByRole("button", { name: /Decide\s*1 decision$/ })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "Height" })).toBeInTheDocument();
    const combine = screen.getByRole("radio", { name: /Combine r2 \+ r1: the highest the local code allows, or 3 stories, whichever is higher/ });
    expect(combine).toBeChecked();
    expect(screen.getByText("Blocked: 1 decision left (1 conflict, 0 checks)")).toBeInTheDocument();
    expect(within(screen.getByRole("complementary", { name: "Workbench" })).getByRole("link", { name: /^Review rules\s*1 decision left$/ })).toBeInTheDocument();
    // Live test 2026-11-30 BUG-16 (J11): the badge names what it counts, the same count as the Blocked line.
    expect(screen.getByTitle("1 decision left before commit (conflicts and checks), as on the Blocked line")).toBeInTheDocument();
    // Finalize stays locked while the question has an open conflict.
    expect(screen.getByRole("button", { name: /^Finalize Height/ })).toBeDisabled();
  });

  it("Use this choice on Combine edits the reference rule to a floor, then rejects the other on the returned hash", async () => {
    let n = 0;
    const t = fake(routes({ [`PATCH ${RULE}`]: () => ok({ ...conflicted, hash: ++n === 1 ? H2 : "3".repeat(64) }) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("button", { name: "Use this choice" }));
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    const [a, b] = writes(t);
    expect(a.path).toBe("/api/projects/p1/draft/rules/r2");
    expect(a.body).toMatchObject({ action: "edit", base_hash: H1, reviewer: "Ana", value: 3, unit: "stories" });
    expect(b.path).toBe("/api/projects/p1/draft/rules/r1");
    expect(b.body).toEqual({ action: "reject", base_hash: H2, reviewer: "Ana", reason: "combined into r2" });
  });

  it("a question picked in the sidebar is in the URL; finalize approves its not-reviewed rules one by one", async () => {
    const t = fake(routes({ [`PATCH ${RULE}`]: () => ok({ ...conflicted, hash: H2 }) }));
    mount(t);
    await signIn("Ana");
    const step2 = await screen.findByRole("button", { name: /Look over/ });
    expect(step2).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(step2);
    fireEvent.click(screen.getByRole("button", { name: /^Parking:/ }));
    expect(screen.getByTestId("where").textContent).toBe("/workbench/projects/p1/review?q=parking");
    fireEvent.click(await screen.findByRole("button", { name: "Finalize Parking (approves its 1 not-reviewed rule)" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0]).toMatchObject({ path: "/api/projects/p1/draft/rules/r3", body: { action: "approve", base_hash: H1, reviewer: "Ana" } });
  });

  it("hovering a finding brings its excerpt up in the bill pane and marks it", async () => {
    mount(fake(routes()));
    const step2 = await screen.findByRole("button", { name: /Look over/ });
    fireEvent.click(step2);
    fireEvent.click(screen.getByRole("button", { name: /^Parking:/ }));
    const pane = await screen.findByRole("complementary", { name: "Where SB 7 says it" });
    const box = await within(pane).findByRole("region", { name: /166\.04151\(7\)\(f\)/ });
    expect(box.className).not.toContain(" on");
    fireEvent.mouseEnter(screen.getByRole("button", { name: "Show in the bill: r3" }).closest(".wq-find")!);
    expect(box.className).toContain(" on");
  });

  it("shows one bill excerpt per cited clause with context lines, both quotes marked", async () => {
    mount(fake(routes()));
    const pane = await screen.findByRole("complementary", { name: "Where SB 7 says it" });
    const box = await within(pane).findByRole("region", { name: /125\.01055\(7\)\(d\)1\., lines 7 to 13/ });
    const marks = [...box.querySelectorAll("mark")].map((m) => m.textContent);
    expect(marks).toEqual(["the highest currently allowed", "3 stories"]);
  });
});

// Fix round 1 (2026-11-30): BUG-20/24 review holds shown as decisions with their reasons, BUG-23 rejected rules out of merged rows, stable
// question numbers, a blocked Commit that is disabled, the reviewer reason next to the buttons and a saved reviewer name; BUG-25 pointers
// to conflicts decided in another question and Keep one asking before it rejects.
describe("Review by question: fix round 1", () => {
  const QLIST = { version: "1", catch_all: "Any other rule?", custom_max: 10, topics: [{ id: "t", name: "T", questions: [
    { id: "height", dimension: "Height", ask: "Height?", fields: ["height_max_stories"], cites: [], conditions: [] },
    { id: "parking", dimension: "Parking", ask: "Parking?", fields: ["parking_reduction_share"], cites: [], conditions: [] },
  ] }] };
  const at = (n: number, clause = "Section 1, 125.01055(7)(d)1.") => ({ clause, line_start: n, line_end: n });
  const H = (id: string, extra: Record<string, unknown> = {}) => rule(id, "pending", { field: "height_max_stories", value: 3, citation: at(10), question: "height", ...extra });
  const PK = (id: string, extra: Record<string, unknown> = {}) => rule(id, "pending", { field: "parking_reduction_share", value: 0.15, unit: "ratio", citation: at(15, "Section 2, 166.04151(7)(f)"), question: "parking", ...extra });
  const vc = (ids: string[]) => ({ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ids, resolved: false, kind: "values" });
  const routes = (d: unknown, rules: Array<ReturnType<typeof rule>>, extra: Record<string, Reply> = {}) => base({ [`GET ${P}/draft`]: ok(d), "GET /api/questions": ok(QLIST), ...extra }, rules);
  const head = () => document.querySelector(".wq-over")?.textContent ?? "";

  it("Commit is disabled while decisions are left and points at the blocked line; the reason sits next to the decision buttons", async () => {
    const rules = [H("r1"), H("r2", { value: 10, citation: at(11) })];
    mount(fake(routes({ ...draft(rules), conflicts: [vc(["r1", "r2"])] }, rules)));
    const card = (await screen.findByRole("button", { name: "Use this choice" })).closest(".wq-conf") as HTMLElement;
    expect(within(card).getByText("Enter your name as reviewer to decide rules.")).toBeInTheDocument();
    await signIn("Ana");
    expect(within(card).queryByText("Enter your name as reviewer to decide rules.")).toBeNull();
    const commit = btn(/Commit rules v1\.0\.0/);
    expect(commit).toBeDisabled();
    const blocked = screen.getByText(/^Blocked: 1 decision left/);
    expect(commit.getAttribute("aria-describedby") ?? "").toContain(blocked.id);
    expect(screen.getByText(/Decisions are signed by Ana/)).toBeInTheDocument();
  });

  it("a review hold is a decision in its question with the reasons in plain words, never approved by default", async () => {
    const note = "NEEDS REVIEW: polarity: fee_ban is False but the quote says may not or shall not wording";
    const rules = [PK("r4", { field: "fee_ban", value: false, unit: "", note })];
    const d = { ...draft(rules), conflicts: [{ section: "166.04151", field: "fee_ban", narrowing: null, rule_ids: ["r4"], resolved: false, kind: "review" }] };
    const t = fake(routes(d, rules, { [`PATCH ${RULE}`]: () => ok({ ...d, hash: H2 }) }));
    mount(t);
    const card = (await screen.findByRole("button", { name: "Use this choice" })).closest(".wq-conf") as HTMLElement;
    expect(card.textContent).toContain("The value may be backwards: fee ban is False (no) but the quote says may not or shall not.");
    expect(document.body.textContent).not.toMatch(/1 approved by default/);
    expect(screen.getByText("Blocked: 1 decision left (1 conflict, 0 checks)")).toBeInTheDocument();
    await signIn("Ana");
    fireEvent.click(within(card).getByRole("radio", { name: /^Approve r4/ }));
    fireEvent.click(within(card).getByRole("button", { name: "Use this choice" }));
    await waitFor(() => expect(writes(t)).toHaveLength(1));
    expect(writes(t)[0]).toMatchObject({ path: "/api/projects/p1/draft/rules/r4", body: { action: "approve" } });
  });

  it("Keep one lists the rules it rejects and asks before it writes", async () => {
    const rules = [H("r1"), H("r2", { value: 10, citation: at(30, "Section 2, 166.04151(7)(d)1.") })];
    const d = { ...draft(rules), conflicts: [vc(["r1", "r2"])] };
    const t = fake(routes(d, rules, { [`PATCH ${RULE}`]: () => ok({ ...d, hash: H2 }) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("radio", { name: /^Keep r1 only/ }));
    fireEvent.click(btn("Use this choice"));
    expect(writes(t)).toHaveLength(0);
    expect(screen.getByText(/This rejects r2/)).toBeInTheDocument();
    fireEvent.click(btn("Reject r2 and keep r1"));
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    expect(writes(t).map((w) => [w.path.split("/").pop(), (w.body as { action: string }).action])).toEqual([["r1", "approve"], ["r2", "reject"]]);
  });

  it("the question number and order stay put after a decision", async () => {
    const rules = [H("r1"), H("r2", { value: 10, citation: at(11) }), PK("r3"), PK("r5", { value: 0.2 }), PK("r6", { value: 0.3 })];
    const d = { ...draft(rules), conflicts: [vc(["r1", "r2"])] };
    const after = { ...draft(rules.map((r) => (r.id === "r2" ? { ...r, status: "rejected" } : r.id === "r1" ? { ...r, status: "approved" } : r)), H2), conflicts: [] };
    const t = fake(routes(d, rules, { [`PATCH ${RULE}`]: () => ok(after) }));
    mount(t);
    await signIn("Ana");
    fireEvent.click(await screen.findByRole("radio", { name: /^Keep r1 only/ }));
    expect(head()).toMatch(/Question 1 of 2/);
    fireEvent.click(btn("Use this choice"));
    fireEvent.click(btn("Reject r2 and keep r1"));
    await waitFor(() => expect(writes(t)).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Use this choice" })).toBeNull());
    expect(screen.getByRole("heading", { level: 2, name: "Height" })).toBeInTheDocument();
    expect(head()).toMatch(/Question 1 of 2/);
  });

  it("a rule in a conflict decided in another question links there; a rejected rule is not in the merged approve row", async () => {
    const rules = [H("r1", { question: "parking" }), H("r2", { value: 10, citation: at(11) }), PK("r3"), PK("r7", { status: "rejected" })];
    mount(fake(routes({ ...draft(rules), conflicts: [vc(["r1", "r2"])] }, rules)), "/workbench/projects/p1/review?q=height");
    expect(await screen.findByRole("heading", { level: 2, name: "Height" })).toBeInTheDocument();
    const tree = screen.getByRole("group", { name: "Questions, in the order to work" });
    expect(within(tree).getByRole("button", { name: /^Height: 1 in conflict \(decided in Parking\)/ })).toBeInTheDocument();
    fireEvent.click(btn(/Decide it in Parking/));
    expect(screen.getByTestId("where").textContent).toBe("/workbench/projects/p1/review?q=parking");
    await screen.findByRole("heading", { level: 2, name: "Parking" });
    expect(screen.queryByRole("button", { name: /Approve r3, r7/ })).toBeNull();
    expect(btn("Approve r3")).toBeInTheDocument();
  });
});
