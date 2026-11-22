// lazyFixtureSource (app/src/data/context.tsx): a failed FixtureSource chunk load is not cached, so the next unit call imports again.
// Session F5r made it (lead gate LOW, 2026-11-09).
import { describe, expect, it, vi } from "vitest";
import { lazyFixtureSource } from "./context";
import type { DataSource } from "./source";

describe("lazyFixtureSource", () => {
  it("retries the import after a rejection, then loads once and reuses it", async () => {
    const shell = vi.fn(async () => ({ status: "unknown_run", unknown_run: true, latest_run_of_bill: null }) as const);
    const fake = { shell } as unknown as DataSource;
    const load = vi
      .fn<() => Promise<{ FixtureSource: () => DataSource }>>()
      .mockRejectedValueOnce(new Error("chunk load failed (planted)"))
      .mockResolvedValue({ FixtureSource: () => fake });
    const src = lazyFixtureSource(load);
    await expect(src.shell("a".repeat(64))).rejects.toThrow("chunk load failed");
    await expect(src.shell("a".repeat(64))).resolves.toMatchObject({ status: "unknown_run" });
    await src.shell("a".repeat(64));
    expect(load).toHaveBeenCalledTimes(2);
    expect(shell).toHaveBeenCalledTimes(2);
  });
  // Session FU1 (F5 follow-up 3): a throw inside the success callback (FixtureSource() itself throwing) is not cached either.
  it("plant: FixtureSource() throwing on the first load is not cached; the second unit call imports again and succeeds", async () => {
    const shell = vi.fn(async () => ({ status: "unknown_run", unknown_run: true, latest_run_of_bill: null }) as const);
    const fake = { shell } as unknown as DataSource;
    const load = vi
      .fn<() => Promise<{ FixtureSource: () => DataSource }>>()
      .mockResolvedValueOnce({
        FixtureSource: () => {
          throw new Error("FixtureSource failed (planted)");
        },
      })
      .mockResolvedValue({ FixtureSource: () => fake });
    const src = lazyFixtureSource(load);
    await expect(src.shell("a".repeat(64))).rejects.toThrow("FixtureSource failed");
    await expect(src.shell("a".repeat(64))).resolves.toMatchObject({ status: "unknown_run" });
    expect(load).toHaveBeenCalledTimes(2);
    expect(shell).toHaveBeenCalledTimes(1);
  });
});
