import { isStatus, optionsFor, TASKS, type AnswerStatus, type StudyEvent, type StudyLog, type Task } from "../../src/study/model.ts";

type Outcome = "success" | "misread" | "dont_know" | "not_reached" | "not_attempted" | "incomplete" | "timed_out";

function scoreTask(events: StudyEvent[], task: Task) {
  let start: number | null = null;
  let expected: AnswerStatus | null = null;
  for (const event of events) {
    if (!("task" in event) || event.task !== task) continue;
    if (event.type === "start") {
      start = event.at;
      expected = null;
    }
    if (start === null || event.at < start) continue;
    if (event.type === "answer" && isStatus(task, event.status)) expected = event.status;
    if (event.type !== "response") continue;

    const durationMs = event.at - start;
    let outcome: Outcome;
    if (event.choice === "unknown") outcome = "dont_know";
    else if (!isStatus(task, event.choice)) outcome = "incomplete";
    else if (expected === null) outcome = "not_reached";
    else if (expected !== event.choice) outcome = "misread";
    else if (task === "T1" && durationMs > 90_000) outcome = "timed_out";
    else outcome = "success";
    return { task, outcome, durationMs };
  }
  const outcome: Outcome = start === null ? "not_attempted" : "incomplete";
  return { task, outcome, durationMs: null };
}

export function scoreStudy(logs: readonly StudyLog[]) {
  const taskIds = Object.keys(TASKS) as Task[];
  return {
    n: logs.length,
    chanceByTask: taskIds.map((task) => {
      const m = optionsFor(task).length;
      return { task, m, chanceRate: 1 / m };
    }),
    tasks: logs.flatMap(({ events }, index) => taskIds.map((task) => ({ session: index + 1, ...scoreTask(events, task) }))),
  };
}
