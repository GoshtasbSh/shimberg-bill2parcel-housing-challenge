// Tests for the shared vitest setup: Testing Library's async queries wait 5 s, not the default 1 s, yet a findBy for an element that
// never appears still fails, so the longer wait hides no real failure. Session V30 made it (lead decision 2026-11-16).
import { describe, expect, it } from "vitest";
import { getConfig } from "@testing-library/dom";
import { render, screen } from "@testing-library/react";

describe("test setup", () => {
  it("async queries wait 5000 ms", () => {
    expect(getConfig().asyncUtilTimeout).toBe(5000);
  });

  it("a findBy for an element that never appears still fails, after about 5 s", async () => {
    render(<p>present</p>);
    const start = performance.now();
    await expect(screen.findByRole("region", { name: "never rendered" })).rejects.toThrow(/Unable to find role="region"/);
    expect(performance.now() - start).toBeGreaterThanOrEqual(4900);
  }, 15000);
});
