import { expect, test } from "@playwright/test";
import { scoreStudy } from "./score.ts";
import type { StudyLog } from "../../src/study/model.ts";

test("scores a visible Figure, a wrong status and an explicit unknown separately", () => {
  const log: StudyLog = {
    version: 1,
    events: [
      { type: "start", task: "T1", at: 100 },
      { type: "answer", task: "T1", status: "synthetic", at: 200 },
      { type: "response", task: "T1", choice: "synthetic", at: 300 },
      { type: "start", task: "T2", at: 400 },
      { type: "answer", task: "T2", status: "backtest_not_passed", at: 500 },
      { type: "response", task: "T2", choice: "backtest_passed", at: 600 },
      { type: "start", task: "T3", at: 700 },
      { type: "response", task: "T3", choice: "unknown", at: 800 },
      { type: "start", task: "T4", at: 900 },
      { type: "response", task: "T4", choice: "not_computed", at: 1000 },
    ],
  };
  const scored = scoreStudy([log]);
  expect(scored.n).toBe(1);
  expect(scored.tasks.map(({ outcome }) => outcome)).toEqual([
    "success", "misread", "dont_know", "not_reached", "not_attempted", "not_attempted", // T5 and T6 (V31) were not started
  ]);
  expect(scored.tasks[0]).toMatchObject({ task: "T1", durationMs: 200 });
  expect(scored.chanceByTask).toContainEqual({ task: "T1", m: 13, chanceRate: 1 / 13 });
  expect(scored.chanceByTask).toContainEqual({ task: "T2", m: 4, chanceRate: 1 / 4 });
  expect(scored.chanceByTask).toContainEqual({ task: "T6", m: 13, chanceRate: 1 / 13 }); // V31: T6 is answered with a source status
});
