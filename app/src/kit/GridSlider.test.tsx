// Tests for the grid slider (ARCH-21, 06-DESIGN D-3.2): a native range over the grid INDEX, aria-valuetext in units on an uneven grid,
// a number field that snaps to a grid point (never interpolates), and the re-run busy state. Session V30 (B2); the grid values are test data.
import { describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { GridSlider, nearestIndex } from "./GridSlider";

// Uneven on purpose: index steps are not value steps.
const grid = [0, 2000, 5000, 12000, 30000];
const usd = (v: number) => `$${v.toLocaleString("en-US")} per unit`;

function setup(over: Partial<React.ComponentProps<typeof GridSlider>> = {}) {
  const onChange = vi.fn();
  render(<GridSlider label="Impact fee change" grid={grid} index={3} format={usd} onChange={onChange} {...over} />);
  return { onChange, range: screen.getByRole("slider", { name: "Impact fee change" }), field: screen.getByRole("spinbutton", { name: /Impact fee change/ }) };
}

describe("GridSlider", () => {
  it("is a native range over the grid index, not over the values", () => {
    const { range } = setup();
    expect(range.tagName).toBe("INPUT");
    expect(range).toHaveAttribute("type", "range");
    expect(range).toHaveAttribute("min", "0");
    expect(range).toHaveAttribute("max", String(grid.length - 1));
    expect(range).toHaveAttribute("step", "1");
    expect(range).toHaveValue("3");
  });

  it("aria-valuetext gives the grid value in units at every index of the uneven grid", () => {
    grid.forEach((v, i) => {
      const { range } = setup({ index: i });
      expect(range).toHaveAttribute("aria-valuetext", usd(v));
      cleanup();
    });
  });

  it("moving the range reports the new index", () => {
    const { range, onChange } = setup();
    fireEvent.change(range, { target: { value: "1" } });
    expect(onChange).toHaveBeenCalledWith(1);
  });

  it("the number field snaps a typed value to the nearest grid point, never between", () => {
    const { field, onChange } = setup();
    expect(field).toHaveValue(12000);
    fireEvent.change(field, { target: { value: "4000" } });
    fireEvent.blur(field);
    expect(onChange).toHaveBeenLastCalledWith(2);
    fireEvent.change(field, { target: { value: "99999" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(onChange).toHaveBeenLastCalledWith(4);
  });

  it("a blank or non-number entry changes nothing", () => {
    const { field, onChange } = setup();
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.blur(field);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("nearestIndex ties go to the lower point and the ends clamp", () => {
    expect(nearestIndex(grid, 1000)).toBe(0);
    expect(nearestIndex(grid, 3500)).toBe(1);
    expect(nearestIndex(grid, -5)).toBe(0);
    expect(nearestIndex(grid, 1e9)).toBe(4);
  });

  it("while re-running: aria-busy and the visible D-3.2 text naming the previous run; focus stays", () => {
    const { range } = setup({ busy: true, runHash: "abc123" });
    range.focus();
    const group = screen.getByRole("group", { name: "Impact fee change" });
    expect(group).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("Re-running; values shown are from previous settings (run abc123)")).toBeVisible();
    expect(document.activeElement).toBe(range);
  });

  it("no busy text when settled", () => {
    setup({ busy: false, runHash: "abc123" });
    expect(screen.queryByText(/Re-running/)).toBeNull();
    expect(screen.getByRole("group", { name: "Impact fee change" })).toHaveAttribute("aria-busy", "false");
  });

  it("refuses an empty or unsorted grid", () => {
    expect(() => render(<GridSlider label="x" grid={[]} index={0} format={usd} onChange={() => {}} />)).toThrow(/grid/);
    expect(() => render(<GridSlider label="x" grid={[3, 1]} index={0} format={usd} onChange={() => {}} />)).toThrow(/grid/);
  });
});
