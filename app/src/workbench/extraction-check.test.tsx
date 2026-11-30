// Tests for the AI extraction check on the review page: the coverage counts of a pieces-mode compile, the questions the model did not
// answer, and conflict cards that a person must decide (keep one value, or keep both); never approved by default. Written first by
// the lead for step 4 of the extraction proof plan (2026-11-23).
import { fireEvent, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { CompileLog, DraftView } from "../api/workbench";
import { ExtractionCheck } from "./ExtractionCheck";

const rule = (id: string, value: number, clause: string, status = "pending") => ({
  id, kind: "parameter", field: "height_max_stories", value, unit: "stories", op: "at_least", citation: { clause }, confidence: 0.9, status, evidence_quote: `quote ${id}`,
});
const D1 = "Section 1, 125.01055(7)(d)1.";
const D3 = "Section 1, 125.01055(7)(d)3.";
function draft(resolved = false): DraftView {
  const rules = [rule("r001", 3, D1), rule("r002", 10, D3)];
  return {
    rules_file: { id: "p", title: "t", version: "0.1.0", changelog: [], source: { kind: "bill", status: "filed" }, scope: { applies_to: "state", jurisdictions: ["12"] }, scenario_type: "bill", rules },
    hash: "h", runnable: false, problems: [], not_consumed: [], counts: { pending: 2, approved: 0, edited: 0, rejected: 0 },
    conflicts: [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r001", "r002"], resolved }],
  } as unknown as DraftView;
}
const log = {
  status: "ok", provider: "navigator", model: "m", prompt_version: "pieces-v1", pieces: 88,
  coverage: { rules: 225, none: 3029, "not answered": 2 }, not_answered: ["Section 2, 166.04151(6): definitions", "Section 2, 166.04151(7)(a): income_limit"],
} as unknown as CompileLog;

describe("ExtractionCheck", () => {
  it("shows how many pieces and questions were read and lists every question not answered", () => {
    render(<ExtractionCheck draft={draft()} log={log} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    const box = screen.getByRole("region", { name: /AI extraction check/ });
    expect(box.textContent).toMatch(/88 pieces/);
    expect(box.textContent).toMatch(/37 questions/);
    expect(box.textContent).toMatch(/2 not answered/);
    fireEvent.click(within(box).getByText(/Show the 2 not answered/));
    expect(within(box).getByText("Section 2, 166.04151(7)(a): income_limit")).toBeTruthy();
  });

  it("a conflict card keeps one value: approve it, reject the others", () => {
    const onDecide = vi.fn();
    render(<ExtractionCheck draft={draft()} log={log} canAct busy={false} whyId="w" onDecide={onDecide} />);
    const card = screen.getByRole("group", { name: /height_max_stories/ });
    expect(card.textContent).toMatch(/needs your decision/);
    expect(card.textContent).toMatch(/quote r002/);
    fireEvent.click(within(card).getAllByRole("button", { name: /Keep this value/ })[1]);
    expect(onDecide).toHaveBeenCalledWith(["r002"], ["r001"]);
  });

  it("keep both approves every rule of the conflict", () => {
    const onDecide = vi.fn();
    render(<ExtractionCheck draft={draft()} log={log} canAct busy={false} whyId="w" onDecide={onDecide} />);
    fireEvent.click(screen.getByRole("button", { name: /Keep both/ }));
    expect(onDecide).toHaveBeenCalledWith(["r001", "r002"], []);
  });

  it("a conflict of three or more values offers Keep all N", () => {
    const d = draft();
    const three = { ...d, conflicts: [{ ...d.conflicts[0], rule_ids: ["r001", "r002", "r003"] }] } as unknown as DraftView;
    render(<ExtractionCheck draft={three} log={log} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Keep all 3/ })).toBeTruthy();
  });

  it("buttons wait for a reviewer name, and a resolved conflict shows no buttons", () => {
    const { rerender } = render(<ExtractionCheck draft={draft()} log={log} canAct={false} busy={false} whyId="w" onDecide={vi.fn()} />);
    expect((screen.getByRole("button", { name: /Keep both/ }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<ExtractionCheck draft={draft(true)} log={log} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /Keep both/ })).toBeNull();
    expect(screen.getByText(/decided by a reviewer/)).toBeTruthy();
  });

  it("draws nothing for a clause-mode draft with no log coverage and no conflicts", () => {
    const d = { ...draft(), conflicts: [] } as unknown as DraftView;
    const { container } = render(<ExtractionCheck draft={d} log={null} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    expect(container.textContent).toBe("");
  });
});

describe("ExtractionCheck: readers disagree (step 6)", () => {
  it("a rule only one AI reader found is kept or rejected by a person", () => {
    const d = draft();
    const one = {
      ...d,
      rules_file: { ...d.rules_file, rules: [{ ...d.rules_file.rules[0], note: "readers disagree: only gpt-oss-120b found it" }] },
      conflicts: [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r001"], resolved: false, kind: "readers" }],
    } as unknown as DraftView;
    const onDecide = vi.fn();
    render(<ExtractionCheck draft={one} log={log} canAct busy={false} whyId="w" onDecide={onDecide} />);
    const card = screen.getByRole("group", { name: /height_max_stories/ });
    expect(card.textContent).toMatch(/Only one AI reader found this rule/);
    expect(card.textContent).toMatch(/only gpt-oss-120b found it/);
    fireEvent.click(within(card).getByRole("button", { name: "Keep this rule (r001)" }));
    expect(onDecide).toHaveBeenLastCalledWith(["r001"], []);
    fireEvent.click(within(card).getByRole("button", { name: "Reject it (r001)" }));
    expect(onDecide).toHaveBeenLastCalledWith([], ["r001"]);
    expect(screen.queryByRole("button", { name: /Keep both/ })).toBeNull();
  });
});

describe("ExtractionCheck: coverage by question (step 7)", () => {
  it("lists each question's pieces with rules and the questions no piece answered with a rule", () => {
    const table = {
      ...log,
      questions: [
        { id: "height", dimension: "Height" },
        { id: "parking", dimension: "Parking" },
      ],
      coverage_table: {
        "Section 1, 125.01055(7)(d)1.": { height: "rules", parking: "none" },
        "Section 1, 125.01055(7)(f)1.": { height: "none", parking: "none" },
      },
    } as unknown as CompileLog;
    render(<ExtractionCheck draft={draft()} log={table} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    fireEvent.click(screen.getByText("Show coverage by question"));
    const grid = screen.getByRole("table", { name: "Coverage by question" });
    const rows = within(grid).getAllByRole("row");
    expect(rows[1].textContent).toMatch(/Height.*1/);
    expect(rows[2].textContent).toMatch(/Parking.*0.*no piece/);
    expect(screen.getByText(/1 piece has no rule for any question/)).toBeTruthy();
  });
});

describe("ExtractionCheck: status per question and the no-rule pieces (audit 2026-11-24)", () => {
  const table = {
    ...log,
    questions: [
      { id: "height", dimension: "Height" },
      { id: "parking", dimension: "Parking" },
      { id: "fees", dimension: "Fees" },
    ],
    coverage_table: {
      "Section 1, 125.01055(7)(d)1.": { height: "rules", parking: "none", fees: "not answered" },
      "Section 1, 125.01055(7)(f)1.": { height: "none", parking: "none", fees: "none" },
    },
    no_rule: [
      { piece: "Section 1, 125.01055(7)(f)1.", word_net: true, sample: false },
      { piece: "Section 1, 125.01055(7)(n)", word_net: false, sample: true },
      { piece: "Section 1, 125.01055(7)(o)", word_net: false, sample: false },
    ],
  } as unknown as CompileLog;

  it("gives each question found, not in this bill, or needs your decision", () => {
    render(<ExtractionCheck draft={draft()} log={table} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    fireEvent.click(screen.getByText("Show coverage by question"));
    const rows = within(screen.getByRole("table", { name: "Coverage by question" })).getAllByRole("row");
    expect(rows[1].textContent).toMatch(/Height.*Found/);
    expect(rows[2].textContent).toMatch(/Parking.*Not in this bill/);
    expect(rows[3].textContent).toMatch(/Fees.*Needs your decision/);
  });

  it("lists the no-rule pieces with rule words first, then the sample to glance at", () => {
    render(<ExtractionCheck draft={draft()} log={table} canAct busy={false} whyId="w" onDecide={vi.fn()} />);
    const box = screen.getByRole("region", { name: "Pieces with no rule" });
    expect(within(box).getByText(/1 piece holds rule words/)).toBeTruthy();
    const items = within(box).getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(["Section 1, 125.01055(7)(f)1.", "Section 1, 125.01055(7)(n)"]);
  });
});

describe("conflict cards: read each value in the bill, then decide it like any rule (team lead 2026-11-25)", () => {
  const ruleAt = (id: string, value: number, clause: string, line: number, quote: string) => ({
    id, kind: "parameter", field: "height_max_stories", value, unit: "stories", op: "at_least", status: "pending", confidence: 0.9,
    citation: { clause, line_start: line, line_end: line }, evidence_quote: quote,
  });
  const withLines = (): DraftView => {
    const d = draft();
    const rules = [ruleAt("r001", 3, D1, 11, "3 stories"), ruleAt("r002", 10, D3, 21, "the highest currently allowed")];
    return { ...d, rules_file: { ...d.rules_file, rules } } as unknown as DraftView;
  };
  const LINES = [
    { number: 10, text: "(d)1. A county may not restrict the height" },
    { number: 11, text: "below 3 stories within one mile of a transit stop." },
    { number: 12, text: "(d)2. Nothing in this paragraph applies to" },
    { number: 20, text: "(d)3. The county may restrict height to" },
    { number: 21, text: "the highest currently allowed for a building nearby." },
    { number: 22, text: "(e) Parking requirements are reduced." },
  ];

  it("shows each value's bill lines around its quote, with the quote marked", () => {
    render(<ExtractionCheck draft={withLines()} log={log} lines={LINES} canAct busy={false} whyId="w" onDecide={vi.fn()} onRule={vi.fn()} />);
    const card = screen.getByRole("group", { name: /height_max_stories/ });
    const ctx = within(card).getByRole("figure", { name: /r001 in the bill, lines 10 to 12/ });
    expect(ctx.textContent).toMatch(/A county may not restrict the height/);
    expect(ctx.textContent).toMatch(/Nothing in this paragraph/);
    expect(within(ctx).getByText("3 stories").tagName).toBe("MARK");
  });

  it("each value has Approve, Edit, Reject and Show in the bill, like any rule card", () => {
    const onRule = vi.fn();
    render(<ExtractionCheck draft={withLines()} log={log} lines={LINES} canAct busy={false} whyId="w" onDecide={vi.fn()} onRule={onRule} />);
    const card = screen.getByRole("group", { name: /height_max_stories/ });
    fireEvent.click(within(card).getByRole("button", { name: "Approve r002" }));
    expect(onRule).toHaveBeenLastCalledWith("r002", "approve");
    fireEvent.click(within(card).getByRole("button", { name: "Edit r001" }));
    expect(onRule).toHaveBeenLastCalledWith("r001", "edit");
    fireEvent.click(within(card).getByRole("button", { name: "Reject r001" }));
    expect(onRule).toHaveBeenLastCalledWith("r001", "reject");
    fireEvent.click(within(card).getByRole("button", { name: "Show r002 in the bill" }));
    expect(onRule).toHaveBeenLastCalledWith("r002", "show");
  });

  it("without the bill lines the quote alone is shown", () => {
    render(<ExtractionCheck draft={withLines()} log={log} canAct busy={false} whyId="w" onDecide={vi.fn()} onRule={vi.fn()} />);
    expect(screen.getByRole("group", { name: /height_max_stories/ }).textContent).toMatch(/3 stories/);
  });
});

// Fix round 1 (2026-11-30, BUG-20/24): a "review" hold is one rule the code keeps for a person; the card shows why in plain words and
// keeps or rejects it, never "approved by default". CSS checks for BUG-25 (3) and (6) sit here as they need no page.
describe("review holds and review styles", () => {
  it("a review hold card shows the reasons and keeps or rejects the rule", () => {
    const d = draft();
    const r = { ...d.rules_file.rules[0], note: "NEEDS REVIEW: yes/no rule: check the value against the bill words" };
    const one = { ...d, rules_file: { ...d.rules_file, rules: [r] }, conflicts: [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r001"], resolved: false, kind: "review" }] } as unknown as DraftView;
    const onDecide = vi.fn();
    render(<ExtractionCheck draft={one} log={log} canAct busy={false} whyId="w" onDecide={onDecide} />);
    const card = screen.getByRole("group", { name: /height_max_stories/ });
    expect(card.textContent).toMatch(/A yes or no rule: check the value against the bill words\./);
    expect(card.textContent).not.toMatch(/(?<!never )approved by default/);
    fireEvent.click(within(card).getByRole("button", { name: /Keep this rule/ }));
    expect(onDecide).toHaveBeenCalledWith(["r001"], []);
  });

  it("merged rows wrap their rule ids, and a rejected quote is not drawn like the bill's deleted text", () => {
    const css = readFileSync(join(__dirname, "workbench.css"), "utf8");
    // The last block of a selector wins in the cascade, so read every block of it.
    const rule = (sel: string): string => [...css.matchAll(new RegExp(`(?:^|[},])${sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\{([^}]*)\\}`, "gm"))].map((m) => m[1]).join(";");
    expect(rule(".wq-exl mark.rej")).not.toMatch(/line-through/);
    expect(rule(".wq-rowf code")).not.toMatch(/nowrap/);
    expect(rule(".wq-row")).not.toMatch(/minmax\(1[34]0px/);
  });
});
