// Tests for the 2.x headline's demand-limited lines (team lead decision 2026-11-22): the label from the Figure's labels when
// ceiling_binding is true, and the uncapped supply potential from its cannot_say, both taken from the Figure, never written here.
// Session V30 made them; the Figure text is planted test data in the engine's wording.
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { DemandNote, demandLines } from "./demand";

const LABEL = "demand-limited: the BEBR household ceiling binds in 72.0% of draws; the headline is the ceiling minus today, not the parcels' supply";
const UNCAPPED = "uncapped supply potential (before the demand ceiling): bill minus today 3,100 (80% interval 1,900 to 4,400) five-year homes; bill 9,000 (80% interval 8,100 to 9,900), today 5,900 (80% interval 5,500 to 6,300)";
const fig = { ceiling_binding: true, labels: [LABEL], cannot_say: ["other line", UNCAPPED] };

describe("demand-limited headline lines", () => {
  it("reads the label and the uncapped line from the Figure", () => {
    expect(demandLines(fig)).toEqual({ label: LABEL, uncapped: UNCAPPED });
  });

  it("keeps the uncapped supply potential on every 2.x headline, also when the ceiling does not bind (team lead 2026-11-22)", () => {
    const loose = { ...fig, ceiling_binding: false };
    expect(demandLines(loose)).toEqual({ label: null, uncapped: UNCAPPED });
    const { container } = render(<DemandNote figure={loose} />);
    expect(container.textContent).toContain(UNCAPPED);
    expect(container.textContent).not.toContain(LABEL);
  });

  it("shows no label unless the ceiling binds, and no uncapped line off the 2.x path", () => {
    expect(demandLines({ ...fig, ceiling_binding: false }).label).toBeNull();
    expect(demandLines({ ceiling_binding: null, labels: [], cannot_say: ["x"] })).toEqual({ label: null, uncapped: null });
  });

  it("DemandNote renders both lines, and nothing when there is neither", () => {
    const { container, rerender } = render(<DemandNote figure={fig} />);
    expect(container.textContent).toContain(LABEL);
    expect(container.textContent).toContain(UNCAPPED);
    rerender(<DemandNote figure={{ labels: [], cannot_say: [] }} />);
    expect(container.textContent).toBe("");
  });
});
