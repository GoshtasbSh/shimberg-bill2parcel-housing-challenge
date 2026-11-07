// Tests for the ?figma-state hook: the states the Vite mode figma accepts (focus-all, and scoped-bill of decision D7 for the F0b frames
// D11 and M17), and that no other mode reads the query. Session F1 made it (resume run).
import { afterEach, describe, expect, it, vi } from "vitest";
import { FIGMA_STATES, figmaState } from "./state";

afterEach(() => {
  vi.unstubAllEnvs();
  window.history.replaceState(null, "", "/");
});

describe("figma state hook", () => {
  it("accepts scoped-bill and focus-all in the figma mode", () => {
    vi.stubEnv("MODE", "figma");
    expect(FIGMA_STATES).toContain("scoped-bill");
    window.history.replaceState(null, "", "/fl/hb1/0001?figma-state=scoped-bill");
    expect(figmaState()).toBe("scoped-bill");
    window.history.replaceState(null, "", "/gallery?figma-state=focus-all");
    expect(figmaState()).toBe("focus-all");
  });
  it("ignores an unknown state in the figma mode", () => {
    vi.stubEnv("MODE", "figma");
    window.history.replaceState(null, "", "/?figma-state=made-up");
    expect(figmaState()).toBeNull();
  });
  it("is null outside the figma mode", () => {
    vi.stubEnv("MODE", "production");
    window.history.replaceState(null, "", "/?figma-state=scoped-bill");
    expect(figmaState()).toBeNull();
  });
});
