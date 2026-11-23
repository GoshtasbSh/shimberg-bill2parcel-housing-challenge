// Unit test for the click-study task list (Session V31, worklist row 39, AMENDMENT-A2.md A2-11 Y11): T6 is the parcel task in the
// amendment's own words, answered with a source status (PROXY or the cited "found"); the scorer reads every task from TASKS.
import { describe, expect, it } from "vitest";
import { isStatus, optionsFor, TASKS } from "./model";

describe("click-study tasks", () => {
  it("T6 is the A2-11 parcel task, answered with a source status", () => {
    expect(TASKS.T6).toBe("For Gainesville, find one lot Live Local changes, name the clause and its status (PROXY or cited).");
    const ids = optionsFor("T6").map((o) => o.id);
    expect(ids).toContain("proxy");
    expect(ids).toContain("found");
    expect(isStatus("T6", "proxy")).toBe(true);
  });
});
