// Tests that the phone and scroll review layout blocks Commit while decisions are open, like the desktop review page (BUG-23 leftover).
// The Commit button is disabled and points at a "Blocked" line, and it is enabled again once nothing is left to decide.
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import type { DraftView } from "../api/workbench";
import { ScrollReview } from "./ScrollReview";

const rule = (id: string, note: string | null) => ({ id, field: "f", status: "pending", note, citation: { line_start: 1, line_end: 1, clause: "Sec 1" }, value: 1, unit: "x" });
const draftOf = (rules: unknown[]) => ({ hash: "h", conflicts: [], rules_file: { rules }, not_consumed: [] }) as unknown as DraftView;

function mount(draft: DraftView) {
  return render(
    <MemoryRouter>
      <ScrollReview projectId="p1" bill="" draft={draft} canAct busy={false} whyId="why" reviewerField={<span />} commit={<button type="button">Commit rules v1.0.0</button>} notice={null} onAct={() => undefined} onRestore={() => undefined} onDecide={() => undefined} />
    </MemoryRouter>,
  );
}

describe("ScrollReview commit gate", () => {
  it("disables Commit and points at the Blocked line while a decision is open", () => {
    mount(draftOf([rule("r1", "flags: value_not_in_quote")]));
    const btn = screen.getByRole("button", { name: /Commit rules/ }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    const blocked = screen.getByText(/Blocked: 1 decision left/);
    expect(btn.getAttribute("aria-describedby")).toBe(blocked.id);
  });

  it("leaves Commit enabled when nothing is open", () => {
    mount(draftOf([rule("r1", null)]));
    expect((screen.getByRole("button", { name: /Commit rules/ }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText(/Blocked:/)).toBeNull();
  });
});
