// Tests for the edit panel's meaning controls (step 7 of the extraction proof plan, 2026-11-24): the field, the ops that field allows,
// the zoning limit from the engine's classes and the parcel distance column of a parking cut. Only what changed is reported. Written
// first by the lead.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Rule, RuleOptions } from "../api/workbench";
import { MeaningFields } from "./MeaningFields";

const options = {
  fields: [
    { name: "height_max_stories", value_type: "int", unit: "stories", description: "Most stories allowed.", ops: ["set", "at_least", "at_most", "reference", "scale_of_reference"], reference: "livelocal-max-height" },
    { name: "parking_cut_transit_m", value_type: "number", unit: "m", description: "Walking distance to a transit stop or hub.", ops: ["set"], reference: null },
    { name: "transit_distance_m", value_type: "number", unit: "m", description: "Distance from a qualifying transit stop.", ops: ["set"], reference: null },
  ],
  zoning_classes: ["single_family", "commercial", "industrial", "mixed", "residential"],
  distance_columns: [
    { column: "walk_dist_m", meaning: "walking distance to a transit stop" },
    { column: "hub_dist_m", meaning: "walking distance to a major transportation hub" },
  ],
} as unknown as RuleOptions;

const rule = { id: "r001", kind: "parameter", field: "transit_distance_m", value: 402.336, unit: "m", op: "set", narrowing: null, citation: { clause: "x" }, confidence: 0.9, status: "pending" } as unknown as Rule;

describe("MeaningFields", () => {
  it("changing the field offers its ops, its unit and, for the parking cut, the distance column", () => {
    const onChange = vi.fn();
    render(<MeaningFields rule={rule} options={options} onChange={onChange} />);
    expect(screen.queryByLabelText("Distance measured to")).toBeNull();
    fireEvent.change(screen.getByLabelText("Field"), { target: { value: "parking_cut_transit_m" } });
    expect(onChange).toHaveBeenLastCalledWith({ field: "parking_cut_transit_m" }, "m");
    fireEvent.change(screen.getByLabelText("Distance measured to"), { target: { value: "walk_dist_m" } });
    expect(onChange).toHaveBeenLastCalledWith({ field: "parking_cut_transit_m", distance_column: "walk_dist_m" }, "m");
  });

  it("a field with a local table offers the reference ops and names the table", () => {
    const onChange = vi.fn();
    render(<MeaningFields rule={{ ...rule, field: "height_max_stories", unit: "stories" } as Rule} options={options} onChange={onChange} />);
    const op = screen.getByLabelText("How it applies") as HTMLSelectElement;
    expect([...op.options].map((o) => o.value)).toContain("reference");
    fireEvent.change(op, { target: { value: "reference" } });
    expect(onChange).toHaveBeenLastCalledWith({ op: "reference" }, null);
    expect(screen.getByText(/livelocal-max-height/)).toBeTruthy();
  });

  it("the zoning limit is picked from the engine's classes", () => {
    const onChange = vi.fn();
    render(<MeaningFields rule={rule} options={options} onChange={onChange} />);
    fireEvent.click(screen.getByLabelText("commercial"));
    fireEvent.click(screen.getByLabelText("mixed"));
    expect(onChange).toHaveBeenLastCalledWith({ zoning_classes: ["commercial", "mixed"] }, null);
  });
});
