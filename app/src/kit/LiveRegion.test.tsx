// Tests for the one polite live region of the live results (ARCH-21, AA-5): settled recompute debounced 500 ms, job states read at once.
// Session V30 (B1) made them; the strings here are test data, not product figures.
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { useLiveRegion, LIVE_DEBOUNCE_MS, jobText } from "./LiveRegion";

let api: ReturnType<typeof useLiveRegion>;
function Harness(): React.JSX.Element {
  api = useLiveRegion();
  return <div>{api.region}</div>;
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("useLiveRegion", () => {
  it("renders exactly one polite status region", () => {
    render(<Harness />);
    const regions = screen.getAllByRole("status");
    expect(regions).toHaveLength(1);
    expect(regions[0]).toHaveAttribute("aria-live", "polite");
    expect(regions[0]).toHaveAttribute("aria-atomic", "true");
  });

  it("waits 500 ms after the last recompute and announces only the settled result", () => {
    render(<Harness />);
    const region = screen.getByRole("status");
    expect(LIVE_DEBOUNCE_MS).toBe(500);
    act(() => api.result("median 120"));
    act(() => vi.advanceTimersByTime(300));
    act(() => api.result("median 140"));
    act(() => vi.advanceTimersByTime(499));
    expect(region).toHaveTextContent("");
    act(() => vi.advanceTimersByTime(1));
    expect(region).toHaveTextContent("median 140");
    expect(region.textContent).not.toContain("120");
  });

  it("one announcement per settled recompute: the same words twice are read twice", () => {
    render(<Harness />);
    const region = screen.getByRole("status");
    act(() => api.result("median 140"));
    act(() => vi.advanceTimersByTime(500));
    const first = region.textContent;
    act(() => api.result("median 140"));
    act(() => vi.advanceTimersByTime(500));
    expect(region.textContent).not.toBe(first);
    expect(region).toHaveTextContent("median 140");
  });

  it("announces job states at once and cancels a pending result", () => {
    render(<Harness />);
    const region = screen.getByRole("status");
    act(() => api.result("median 140"));
    act(() => api.job("queued"));
    expect(region).toHaveTextContent(jobText("queued"));
    act(() => vi.advanceTimersByTime(500));
    expect(region).toHaveTextContent(jobText("queued"));
    for (const s of ["running", "done", "failed", "cancelled"] as const) {
      act(() => api.job(s));
      expect(region).toHaveTextContent(jobText(s));
    }
  });

  it("job text names each state in plain words", () => {
    expect(jobText("queued")).toMatch(/queued/i);
    expect(jobText("running", 40)).toMatch(/40%/);
    expect(jobText("done")).toMatch(/done/i);
    expect(jobText("failed")).toMatch(/failed/i);
    expect(jobText("cancelled")).toMatch(/cancelled/i);
  });

  it("clears its timer on unmount", () => {
    const { unmount } = render(<Harness />);
    act(() => api.result("median 140"));
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
