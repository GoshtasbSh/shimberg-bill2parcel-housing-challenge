// Tests for the default run and bill alias (app/src/data/defaultRun.ts): in the judged static build both come from the published index
// that main.tsx reads at boot (lead fix after the 7c9c6ea merge), never from the fixture bill.json; other builds keep the fixture index.
// Session V27 made them before the code.
import { afterEach, describe, expect, it, vi } from "vitest";
import bill from "../fixtures/synthetic/public/bill.json";
import { defaultBill, defaultRunHash, setStaticLatest } from "./defaultRun";

const H = "a".repeat(64);
afterEach(() => {
  vi.unstubAllEnvs();
  setStaticLatest(null, null);
});

describe("default run and bill", () => {
  it("static mode: the published index's run and bill alias, and nothing (no fixture alias) before boot or when none is published", () => {
    vi.stubEnv("MODE", "static");
    expect(defaultBill()).toBeUndefined();
    expect(defaultRunHash()).toBe("");
    setStaticLatest(H, "a-bill");
    expect(defaultBill()).toBe("a-bill");
    expect(defaultRunHash()).toBe(H);
    setStaticLatest(H, null);
    expect(defaultBill()).toBeUndefined();
  });
  it("other modes: the fixture bill index", () => {
    setStaticLatest(H, "a-bill");
    expect(defaultBill()).toBe(bill.bill);
    expect(defaultRunHash()).toBe(bill.latest_run_of_bill);
  });
});
